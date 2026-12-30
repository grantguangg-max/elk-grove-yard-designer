"""Everything behind /api: sign-in, uploads, the AI design pipeline, quotes.

  CloudFront /api/* -> HTTP API (throttled) -> API Lambda -> DynamoDB, S3, SES, SQS
  Photo check (in the API, before any image is made): strip metadata ->
      Rekognition moderation -> Claude Haiku 4.5 (is it a yard, quality, size
      estimate, privacy flags, pre-filled choices)
  SQS (+ dead-letter queue) -> worker Lambda (max 2 at once)
      -> Claude Haiku (designer's brief) -> Nano Banana 3 (edits the yard)
      -> Pillow layer lines the design up with the photo, pixel for pixel
      -> Claude Haiku (second look; one automatic retry) -> S3

See ADR-0005 (sign-up and email), ADR-0006 (design pipeline), ADR-0007
(sign-in links and sessions), ADR-0008 (photo check and preferences) and
ADR-0009 (Gemini for the image step) and ADR-0010 (before/after alignment).

The construct keeps the id "LeadCapture" and the inner ids "DomainIdentity" and
"LeadsTable" from the first release, so CloudFormation keeps those resources
instead of replacing them (a second SES identity for the same domain would fail).
"""
from pathlib import Path

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as apigwv2
from aws_cdk import aws_apigatewayv2_authorizers as authorizers
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cognito as cognito
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_lambda_event_sources as event_sources
from aws_cdk import aws_logs as logs
from aws_cdk import aws_route53 as route53
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_ses as ses
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subs
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_ssm as ssm
from constructs import Construct

APP_CODE = Path(__file__).resolve().parents[2] / "services" / "app"
SAMPLES_DIR = Path(__file__).resolve().parents[2] / "samples"
PILLOW_LAYER = Path(__file__).resolve().parents[2] / "build" / "layers" / "pillow"
SWITCH_PARAM = "/yardviz/designs-enabled"
# The Stripe Payment Link for the Project Pass (ADR-0012). Not created here: set it
# yourself, so test mode, live mode or "off" can change without a deploy.
PASS_LINK_PARAM = "/yardviz/pass-payment-link"
# A restricted Stripe key (Checkout Sessions: read) as a SecureString, so the API
# can confirm a payment when the buyer comes back from checkout. Optional.
STRIPE_KEY_PARAM = "/yardviz/stripe-secret-key"
# Design emails (ADR-0017): "off", "ready" (ready emails only) or "all" (plus the
# day 2 / day 6 follow-ups, which also need the postal address). Change without a deploy.
EMAILS_MODE_PARAM = "/yardviz/design-emails"
MAILING_ADDRESS_PARAM = "/yardviz/mailing-address"


class Backend(Construct):
    def __init__(self, scope: Construct, construct_id: str, *, zone: route53.IHostedZone,
                 domain_name: str, config: dict) -> None:
        super().__init__(scope, construct_id)
        stack = Stack.of(self)
        sender_email = config["senderEmail"]
        site_origins = [f"https://{domain_name}", f"https://www.{domain_name}"]

        # ---------- email (SES) ----------
        # Given the hosted zone, CDK writes the Easy DKIM CNAMEs and the MX/SPF
        # records for mail.<domain>. The Zoho records at the apex are untouched.
        ses.EmailIdentity(
            self, "DomainIdentity",
            identity=ses.Identity.public_hosted_zone(zone),
            mail_from_domain=f"mail.{domain_name}",
            mail_from_behavior_on_mx_failure=ses.MailFromBehaviorOnMxFailure.USE_DEFAULT_VALUE,
        )

        # ---------- data ----------
        # One on-demand table for users, sessions, designs and quota counters.
        # TTL cleans up sessions, counters, unconfirmed users and old designs.
        # RETAIN: deleting the stack must never delete real homeowner data.
        table = dynamodb.TableV2(
            self, "LeadsTable",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            billing=dynamodb.Billing.on_demand(),
            time_to_live_attribute="expires_at",
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(
                point_in_time_recovery_enabled=True
            ),
            removal_policy=RemovalPolicy.RETAIN,
        )

        # Private photo bucket. The browser uploads straight to it with a
        # presigned POST (size and type enforced by S3); pages show images
        # through short-lived presigned GET links. Lifecycle rules enforce the
        # privacy policy's retention promises.
        media = s3.Bucket(
            self, "MediaBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
            cors=[s3.CorsRule(
                # GET: the design page reads a saved marked area back into its paint tool (ADR-0018).
                allowed_methods=[s3.HttpMethods.POST, s3.HttpMethods.GET],
                allowed_origins=site_origins,
                allowed_headers=["*"],
                max_age=3000,
            )],
            lifecycle_rules=[
                s3.LifecycleRule(id="unprocessed-uploads", prefix="uploads/", expiration=Duration.days(1)),
                s3.LifecycleRule(id="yard-photos", prefix="clean/", expiration=Duration.days(30)),
                s3.LifecycleRule(id="designs", prefix="designs/", expiration=Duration.days(90)),
                s3.LifecycleRule(id="abort-multipart", abort_incomplete_multipart_upload_after=Duration.days(1)),
            ],
        )

        # ---------- queue ----------
        dlq = sqs.Queue(self, "DesignDlq", retention_period=Duration.days(14),
                        enforce_ssl=True)
        queue = sqs.Queue(
            self, "DesignQueue",
            visibility_timeout=Duration.minutes(10),  # longer than the worker timeout
            retention_period=Duration.days(1),
            enforce_ssl=True,
            dead_letter_queue=sqs.DeadLetterQueue(queue=dlq, max_receive_count=2),
        )

        # ---------- kill switch ----------
        # Set to "false" to pause new designs without a deploy:
        #   aws ssm put-parameter --name /yardviz/designs-enabled --value false --overwrite
        switch = ssm.StringParameter(
            self, "DesignsSwitch", parameter_name=SWITCH_PARAM, string_value="true",
            description="YardViz kill switch: 'true' allows new designs, anything else pauses them",
        )

        # CDK only creates these; your later `aws ssm put-parameter --overwrite` values
        # stay, because CloudFormation doesn't touch a value it didn't change.
        emails_mode = ssm.StringParameter(
            self, "DesignEmailsMode", parameter_name=EMAILS_MODE_PARAM, string_value="off",
            description="YardViz design emails: off | ready | all",
        )
        mailing_address = ssm.StringParameter(
            self, "MailingAddress", parameter_name=MAILING_ADDRESS_PARAM, string_value="none",
            description="Postal address shown in YardViz marketing emails (CAN-SPAM); 'none' until set",
        )

        common_env = {
            "TABLE_NAME": table.table_name,
            "MEDIA_BUCKET": media.bucket_name,
            "SENDER_EMAIL": sender_email,
            "SITE_URL": f"https://{domain_name}",
            "EMAILS_MODE_PARAM": EMAILS_MODE_PARAM,
            "MAILING_ADDRESS_PARAM": MAILING_ADDRESS_PARAM,
            "DAILY_DESIGNS_PER_USER": str(config["dailyDesignsPerUser"]),
        }

        # Pillow: the worker lines up before/after images; the API draws share previews.
        if not (PILLOW_LAYER / "python" / "PIL").is_dir():
            raise SystemExit("Pillow layer not built. From the repo root run: ./scripts/build_layer.sh")
        pillow = lambda_.LayerVersion(
            self, "PillowLayer",
            code=lambda_.Code.from_asset(str(PILLOW_LAYER)),
            compatible_runtimes=[lambda_.Runtime.PYTHON_3_12],
            compatible_architectures=[lambda_.Architecture.ARM_64],
            description="Pillow 12 for lining up before/after images (scripts/build_layer.sh)",
        )

        # ---------- API function ----------
        api_fn = lambda_.Function(
            self, "ApiFn",
            description="YardViz API: sign-in, uploads, designs, quotes",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="api.handler",
            code=lambda_.Code.from_asset(str(APP_CODE), exclude=["__pycache__", "*.pyc"]),
            layers=[pillow],  # share preview images (share_images.py)
            memory_size=1024,
            # The photo check calls Claude synchronously (~3-6 s); stay under
            # API Gateway's 30-second limit.
            timeout=Duration.seconds(28),
            log_group=logs.LogGroup(self, "ApiFnLogs", retention=logs.RetentionDays.ONE_MONTH,
                                    removal_policy=RemovalPolicy.DESTROY),
            environment={
                **common_env,
                "QUEUE_URL": queue.queue_url,
                "NOTIFY_EMAIL": config["notifyEmail"],
                "DAILY_DESIGNS_TOTAL": str(config["dailyDesignsTotal"]),
                "DAILY_DESIGNS_KEPT_FOR_PASS": str(config["dailyDesignsKeptForPass"]),
                "DAILY_DESIGNS_PER_GUEST": str(config["dailyDesignsPerGuest"]),
                "DAILY_GUEST_DESIGNS_TOTAL": str(config["dailyGuestDesignsTotal"]),
                "DESIGNS_SWITCH_PARAM": SWITCH_PARAM,
                "DAILY_PHOTO_CHECKS_PER_USER": str(config["dailyPhotoChecksPerUser"]),
                "DAILY_PHOTO_CHECKS_TOTAL": str(config["dailyPhotoChecksTotal"]),
                "TEXT_MODEL_ID": config["textModelId"],
                "TEXT_MODEL_REGION": config["textModelRegion"],
                "PASS_LINK_PARAM": PASS_LINK_PARAM,
                "STRIPE_KEY_PARAM": STRIPE_KEY_PARAM,
                "CHAT_DAILY_TOTAL": str(config["chatDailyTotal"]),
                "CHAT_PER_IP": str(config["chatPerIp"]),
                "PASS_DAYS": str(config["passDays"]),
                "PASS_DESIGNS_PER_DAY": str(config["passDesignsPerDay"]),
                "PASS_PRICE_LABEL": config["passPriceLabel"],
            },
        )
        table.grant(api_fn, "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
                    "dynamodb:DeleteItem", "dynamodb:BatchGetItem")
        media.grant_put(api_fn, "uploads/*")         # signs the presigned POST
        media.grant_read(api_fn, "uploads/*")        # photo check reads the upload...
        media.grant_delete(api_fn, "uploads/*")      # ...and deletes it after cleaning
        media.grant_read_write(api_fn, "clean/*")    # cleaned photo; presigned GET; quote attachments
        media.grant_read(api_fn, "designs/*")
        media.grant_delete(api_fn, "designs/*")      # a homeowner deletes a design (v21.2)
        media.grant_read(api_fn, "samples/*")        # the sample yard, copied to clean/ per visitor
        queue.grant_send_messages(api_fn)
        switch.grant_read(api_fn)
        emails_mode.grant_read(api_fn)
        mailing_address.grant_read(api_fn)
        api_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter"],
            resources=[
                f"arn:aws:ssm:{stack.region}:{stack.account}:parameter{PASS_LINK_PARAM}",
                f"arn:aws:ssm:{stack.region}:{stack.account}:parameter{STRIPE_KEY_PARAM}",
            ],
        ))
        api_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["kms:Decrypt"], resources=["*"],
            conditions={"StringEquals": {"kms:ViaService": f"ssm.{stack.region}.amazonaws.com"}},
        ))
        self._allow_send_email(api_fn, stack, sender_email)
        api_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["rekognition:DetectModerationLabels"], resources=["*"],
        ))
        api_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5*",
                f"arn:aws:bedrock:*:{stack.account}:inference-profile/us.anthropic.claude-haiku-4-5*",
            ],
        ))

        # ---------- worker function ----------
        worker_fn = lambda_.Function(
            self, "WorkerFn",
            description="YardViz design worker: Claude plan and review, Gemini image edit",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="worker.handler",
            code=lambda_.Code.from_asset(str(APP_CODE), exclude=["__pycache__", "*.pyc"]),
            layers=[pillow],
            memory_size=1024,  # more memory = more CPU for the image alignment (about 1 s)
            timeout=Duration.minutes(5),  # up to 3 image edits plus 5 Claude calls (worker.LAST_START); the page waits 6
            log_group=logs.LogGroup(self, "WorkerFnLogs", retention=logs.RetentionDays.ONE_MONTH,
                                    removal_policy=RemovalPolicy.DESTROY),
            environment={
                **common_env,
                "TEXT_MODEL_ID": config["textModelId"],
                "TEXT_MODEL_REGION": config["textModelRegion"],
                "GEMINI_MODEL": config["geminiModel"],
                "GEMINI_KEY_PARAM": config["geminiKeyParameter"],
                "SEGMENT_MODEL": config["segmentModel"],  # the yard's outlines, when the page didn't ask (ADR-0031)
            },
        )
        worker_fn.add_event_source(event_sources.SqsEventSource(
            queue, batch_size=1, max_concurrency=2, report_batch_item_failures=True,
        ))
        table.grant(worker_fn, "dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:PutItem")
        media.grant_read(worker_fn, "clean/*")
        media.grant_put(worker_fn, "designs/*")
        media.grant_read(worker_fn, "designs/*")  # changing plants edits the finished design (ADR-0019)
        # The "your design is ready" email and the start of the follow-ups (ADR-0017).
        emails_mode.grant_read(worker_fn)
        mailing_address.grant_read(worker_fn)
        self._allow_send_email(worker_fn, stack, sender_email)
        # Ten minutes after a design, the worker checks whether to send its email (ADR-0039).
        queue.grant_send_messages(worker_fn)
        worker_fn.add_environment("QUEUE_URL", queue.queue_url)
        # Gemini API key: a SecureString you create once with the AWS CLI (CDK
        # can't create SecureStrings). Only this one parameter, decrypted only
        # through SSM with the AWS-managed key.
        key_param = config["geminiKeyParameter"]
        worker_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter"],
            resources=[f"arn:aws:ssm:{stack.region}:{stack.account}:parameter{key_param}"],
        ))
        worker_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["kms:Decrypt"], resources=["*"],
            conditions={"StringEquals": {"kms:ViaService": f"ssm.{stack.region}.amazonaws.com"}},
        ))
        # The API's "mark the lawn and beds for me" asks Gemini too (ADR-0018). It
        # already decrypts the Stripe key through SSM; this adds the Gemini key.
        api_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ssm:GetParameter"],
            resources=[f"arn:aws:ssm:{stack.region}:{stack.account}:parameter{key_param}"],
        ))
        api_fn.add_environment("GEMINI_KEY_PARAM", key_param)
        api_fn.add_environment("SEGMENT_MODEL", config["segmentModel"])
        # Cross-region inference profiles ("us." ids) route to several US
        # regions, so the foundation-model ARNs use a region wildcard.
        worker_fn.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock:InvokeModel"],
            resources=[
                "arn:aws:bedrock:*::foundation-model/anthropic.claude-haiku-4-5*",
                f"arn:aws:bedrock:*:{stack.account}:inference-profile/us.anthropic.claude-haiku-4-5*",
            ],
        ))

        # ---------- HTTP API ----------
        api = apigwv2.HttpApi(self, "LeadsApi", description="YardViz API", create_default_stage=False)
        apigwv2.HttpStage(
            self, "DefaultStage", http_api=api, stage_name="$default", auto_deploy=True,
            # Whole-API limit. Enough for page polling by a handful of people at
            # once; caps what a bot can cost.
            throttle=apigwv2.ThrottleSettings(rate_limit=10, burst_limit=20),
        )
        integration = integrations.HttpLambdaIntegration("ApiIntegration", api_fn)
        routes = [
            ("/api/auth/start", apigwv2.HttpMethod.POST),
            ("/api/auth/verify", apigwv2.HttpMethod.GET),
            ("/api/verify", apigwv2.HttpMethod.GET),
            ("/api/auth/logout", apigwv2.HttpMethod.POST),
            ("/api/me", apigwv2.HttpMethod.GET),
            ("/api/partners", apigwv2.HttpMethod.GET),
            ("/api/uploads", apigwv2.HttpMethod.POST),
            ("/api/photos/check", apigwv2.HttpMethod.POST),
            ("/api/photos/{id}", apigwv2.HttpMethod.GET),
            ("/api/designs", apigwv2.HttpMethod.POST),
            ("/api/designs/{id}", apigwv2.HttpMethod.GET),
            ("/api/designs/{id}/variant", apigwv2.HttpMethod.POST),
            ("/api/designs/{id}/quote", apigwv2.HttpMethod.POST),
            ("/api/pass/checkout", apigwv2.HttpMethod.POST),
            ("/api/pass/confirm", apigwv2.HttpMethod.POST),
            ("/api/designs/{id}/share", apigwv2.HttpMethod.POST),
            ("/api/designs/{id}/unshare", apigwv2.HttpMethod.POST),
            # Public share pages (ADR-0013); CloudFront sends /s/* here and caches.
            ("/s/{id}", apigwv2.HttpMethod.GET),
            ("/s/{id}/{file}", apigwv2.HttpMethod.GET),
            # Help chat (ADR-0015): Claude Haiku answers from a fixed fact sheet.
            ("/api/chat", apigwv2.HttpMethod.POST),
            ("/api/chat/handoff", apigwv2.HttpMethod.POST),
            # Project Pass extras and funnel counts (ADR-0016).
            ("/api/designs/{id}/plan", apigwv2.HttpMethod.GET),
            ("/api/event", apigwv2.HttpMethod.POST),
            # Guests, sample yard and design emails (ADR-0017).
            ("/api/sample", apigwv2.HttpMethod.POST),
            ("/api/photos/{id}/area", apigwv2.HttpMethod.POST),
            ("/api/unsubscribe", apigwv2.HttpMethod.GET),
            # Choosing plants (ADR-0019).
            ("/api/plants/check", apigwv2.HttpMethod.POST),
            ("/api/plants/extra", apigwv2.HttpMethod.GET),
            ("/api/designs/{id}/plants", apigwv2.HttpMethod.POST),
            # My home (ADR-0020).
            ("/api/home", apigwv2.HttpMethod.GET),
            ("/api/home/pick", apigwv2.HttpMethod.POST),
            ("/api/home/later", apigwv2.HttpMethod.POST),
            # Whole-home plan and quote (ADR-0021).
            ("/api/home/plan", apigwv2.HttpMethod.GET),
            ("/api/home/quote", apigwv2.HttpMethod.POST),
            ("/api/home/view", apigwv2.HttpMethod.POST),  # rename a view (v21.1)
            ("/api/designs/{id}", apigwv2.HttpMethod.DELETE),  # delete a design (v21.2)
        ]
        for path, method in routes:
            api.add_routes(path=path, methods=[method], integration=integration)

        # ---------- sample yard and follow-up mailer (ADR-0017) ----------
        s3deploy.BucketDeployment(
            self, "SampleYard",
            sources=[s3deploy.Source.asset(str(SAMPLES_DIR), exclude=["README.md"])],
            destination_bucket=media,
            destination_key_prefix="samples/",
            prune=True,
        )
        mailer_fn = lambda_.Function(
            self, "MailerFn",
            description="YardViz follow-up emails (day 2 and day 6), hourly",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="mailer.handler",
            code=lambda_.Code.from_asset(str(APP_CODE), exclude=["__pycache__", "*.pyc"]),
            memory_size=256,
            timeout=Duration.minutes(2),
            log_group=logs.LogGroup(self, "MailerFnLogs", retention=logs.RetentionDays.ONE_MONTH,
                                    removal_policy=RemovalPolicy.DESTROY),
            environment=common_env,
        )
        table.grant(mailer_fn, "dynamodb:Scan", "dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem")
        emails_mode.grant_read(mailer_fn)
        mailing_address.grant_read(mailer_fn)
        self._allow_send_email(mailer_fn, stack, sender_email)
        events.Rule(
            self, "MailerHourly", description="Send YardViz follow-up emails that are due",
            schedule=events.Schedule.rate(Duration.hours(1)),
            targets=[targets.LambdaFunction(mailer_fn)],
        )

        # ---------- admin portal (ADR-0014) ----------
        # An admin-only user pool: no public sign-up, authenticator-app MFA required.
        # Cognito's managed login pages handle the password, the MFA setup (QR code)
        # and every sign-in, so YardViz code never sees an admin password.
        admin_pool = cognito.UserPool(
            self, "AdminPool",
            user_pool_name="yardviz-admins",
            feature_plan=cognito.FeaturePlan.ESSENTIALS,  # managed login; free under 10,000 users
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(email=True),
            auto_verify=cognito.AutoVerifiedAttrs(email=True),
            mfa=cognito.Mfa.REQUIRED,
            mfa_second_factor=cognito.MfaSecondFactor(otp=True, sms=False, email=False),
            password_policy=cognito.PasswordPolicy(min_length=14, require_lowercase=True, require_uppercase=True,
                                                   require_digits=True, require_symbols=False,
                                                   temp_password_validity=Duration.days(3)),
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY,
            user_invitation=cognito.UserInvitationConfig(
                email_subject="Your YardViz admin account",
                email_body="Your YardViz admin username is {username} and your temporary password is {####}. "
                           "Sign in at https://" + domain_name + "/admin.html within 3 days. You'll choose a new "
                           "password and set up an authenticator app.",
            ),
            deletion_protection=True,
            removal_policy=RemovalPolicy.RETAIN,
        )
        cognito.CfnUserPoolGroup(self, "AdminsGroup", user_pool_id=admin_pool.user_pool_id, group_name="admins",
                                 description="May use the YardViz admin portal")
        admin_urls = [f"https://{domain_name}/admin.html", f"https://www.{domain_name}/admin.html"]
        admin_client = admin_pool.add_client(
            "AdminPortalClient",
            user_pool_client_name="admin-portal",
            generate_secret=False,  # a browser app: authorization code + PKCE
            auth_flows=cognito.AuthFlow(user_srp=True),
            o_auth=cognito.OAuthSettings(
                flows=cognito.OAuthFlows(authorization_code_grant=True),
                scopes=[cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL],
                callback_urls=admin_urls,
                logout_urls=admin_urls,
            ),
            supported_identity_providers=[cognito.UserPoolClientIdentityProvider.COGNITO],
            prevent_user_existence_errors=True,
            access_token_validity=Duration.hours(1),
            id_token_validity=Duration.hours(1),
            refresh_token_validity=Duration.hours(8),
        )
        admin_domain = admin_pool.add_domain(
            "AdminLoginDomain",
            cognito_domain=cognito.CognitoDomainOptions(domain_prefix=f"yardviz-admin-{stack.account}"),
            managed_login_version=cognito.ManagedLoginVersion.NEWER_MANAGED_LOGIN,
        )
        cognito.CfnManagedLoginBranding(
            self, "AdminLoginBranding", user_pool_id=admin_pool.user_pool_id,
            client_id=admin_client.user_pool_client_id, use_cognito_provided_values=True,
        )

        # Its own function and role: it may scan the table and change passes,
        # which the public API function never needs.
        admin_fn = lambda_.Function(
            self, "AdminFn",
            description="YardViz admin portal API (Cognito-protected)",
            runtime=lambda_.Runtime.PYTHON_3_12,
            architecture=lambda_.Architecture.ARM_64,
            handler="admin.handler",
            code=lambda_.Code.from_asset(str(APP_CODE), exclude=["__pycache__", "*.pyc"]),
            memory_size=512,
            timeout=Duration.seconds(20),
            log_group=logs.LogGroup(self, "AdminFnLogs", retention=logs.RetentionDays.ONE_YEAR,
                                    removal_policy=RemovalPolicy.DESTROY),
            environment={
                **common_env,
                "DAILY_DESIGNS_TOTAL": str(config["dailyDesignsTotal"]),
                "PASS_DAYS": str(config["passDays"]),
                "PASS_DESIGNS_PER_DAY": str(config["passDesignsPerDay"]),
                "PASS_PRICE_LABEL": config["passPriceLabel"],
            },
        )
        table.grant(admin_fn, "dynamodb:Scan", "dynamodb:GetItem", "dynamodb:BatchGetItem",
                    "dynamodb:UpdateItem", "dynamodb:DeleteItem")
        media.grant_read(admin_fn, "designs/*")
        media.grant_read(admin_fn, "clean/*")
        self._allow_send_email(admin_fn, stack, sender_email)  # the "your pass is active" email

        admin_auth = authorizers.HttpJwtAuthorizer(
            "AdminJwt",
            f"https://cognito-idp.{stack.region}.amazonaws.com/{admin_pool.user_pool_id}",
            jwt_audience=[admin_client.user_pool_client_id],
        )
        admin_integration = integrations.HttpLambdaIntegration("AdminIntegration", admin_fn)
        for path, method in [
            ("/api/admin/summary", apigwv2.HttpMethod.GET),
            ("/api/admin/user", apigwv2.HttpMethod.GET),
            ("/api/admin/pass", apigwv2.HttpMethod.POST),
            ("/api/admin/share/remove", apigwv2.HttpMethod.POST),
            ("/api/admin/chats", apigwv2.HttpMethod.GET),
            ("/api/admin/plants", apigwv2.HttpMethod.GET),
            ("/api/admin/plants", apigwv2.HttpMethod.POST),
        ]:
            api.add_routes(path=path, methods=[method], integration=admin_integration, authorizer=admin_auth)

        # The admin page reads these from /admin-config.json, written at deploy time.
        self.admin_config = {
            "region": stack.region,
            "loginDomain": f"{admin_domain.domain_name}.auth.{stack.region}.amazoncognito.com",
            "clientId": admin_client.user_pool_client_id,
        }
        CfnOutput(stack, "AdminUserPoolId", value=admin_pool.user_pool_id)
        CfnOutput(stack, "AdminLoginUrl", value=f"https://{domain_name}/admin.html")
        self.api_domain = f"{api.api_id}.execute-api.{stack.region}.amazonaws.com"

        # ---------- alarms (email) ----------
        # AWS emails a confirmation link to this address once; click it.
        topic = sns.Topic(self, "AlarmTopic", display_name="YardViz alarms")
        topic.add_subscription(subs.EmailSubscription(config["notifyEmail"]))
        alarms = [
            cloudwatch.Alarm(
                self, "DlqAlarm", alarm_description="A design message landed in the dead-letter queue",
                metric=dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5)),
                threshold=1, evaluation_periods=1,
                comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            ),
            cloudwatch.Alarm(
                self, "WorkerErrorsAlarm", alarm_description="Design worker Lambda errors",
                metric=worker_fn.metric_errors(period=Duration.minutes(5)),
                threshold=1, evaluation_periods=1,
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            ),
            cloudwatch.Alarm(
                self, "ApiErrorsAlarm", alarm_description="API Lambda errors",
                metric=api_fn.metric_errors(period=Duration.minutes(5)),
                threshold=3, evaluation_periods=1,
                treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
            ),
        ]
        # Gemini problems (bad key, billing, API change) are handled in code, so
        # they don't count as Lambda errors; a log metric filter catches them.
        gemini_errors = logs.MetricFilter(
            self, "GeminiErrorFilter",
            log_group=worker_fn.log_group,
            metric_namespace="YardViz",
            metric_name="GeminiErrors",
            filter_pattern=logs.FilterPattern.literal('"gemini_error"'),
            metric_value="1",
        )
        alarms.append(cloudwatch.Alarm(
            self, "GeminiErrorsAlarm", alarm_description="Gemini image edits are failing (check the spending cap, key and billing)",
            metric=gemini_errors.metric(statistic="Sum", period=Duration.minutes(5)),
            threshold=1, evaluation_periods=1,
            comparison_operator=cloudwatch.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
            treat_missing_data=cloudwatch.TreatMissingData.NOT_BREACHING,
        ))
        for alarm in alarms:
            alarm.add_alarm_action(cw_actions.SnsAction(topic))

        CfnOutput(stack, "TableName", value=table.table_name)
        CfnOutput(stack, "MediaBucketName", value=media.bucket_name)
        CfnOutput(stack, "ApiOriginDomain", value=self.api_domain)
        CfnOutput(stack, "WorkerFunctionName", value=worker_fn.function_name)
        CfnOutput(stack, "KillSwitchParameter", value=SWITCH_PARAM)
        CfnOutput(stack, "PassLinkParameter", value=PASS_LINK_PARAM)
        CfnOutput(stack, "DesignEmailsParameter", value=EMAILS_MODE_PARAM)
        CfnOutput(stack, "MailingAddressParameter", value=MAILING_ADDRESS_PARAM)

    @staticmethod
    def _allow_send_email(fn, stack, sender_email):
        # While SES is in the sandbox it also checks the recipient identity,
        # hence identity/*. The condition pins the From address.
        fn.add_to_role_policy(iam.PolicyStatement(
            actions=["ses:SendEmail", "ses:SendRawEmail"],
            resources=[f"arn:aws:ses:{stack.region}:{stack.account}:identity/*"],
            # Matches both "grant@yardviz.com" and "YardViz <grant@yardviz.com>".
            conditions={"StringLike": {"ses:FromAddress": [sender_email, f"*<{sender_email}>"]}},
        ))
