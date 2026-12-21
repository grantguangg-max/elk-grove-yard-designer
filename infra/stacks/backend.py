"""Everything behind /api: sign-in, uploads, the AI design pipeline, quotes.

  CloudFront /api/* -> HTTP API (throttled) -> API Lambda -> DynamoDB, S3, SES, SQS
  Photo check (in the API, before any image is made): strip metadata ->
      Rekognition moderation -> Claude Haiku 4.5 (is it a yard, quality, size
      estimate, privacy flags, pre-filled choices)
  SQS (+ dead-letter queue) -> worker Lambda (max 2 at once)
      -> Claude Haiku (designer's brief) -> Gemini 3.1 Flash Image (edits the yard)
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
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cloudwatch as cloudwatch
from aws_cdk import aws_cloudwatch_actions as cw_actions
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_lambda_event_sources as event_sources
from aws_cdk import aws_logs as logs
from aws_cdk import aws_route53 as route53
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_ses as ses
from aws_cdk import aws_sns as sns
from aws_cdk import aws_sns_subscriptions as subs
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_ssm as ssm
from constructs import Construct

APP_CODE = Path(__file__).resolve().parents[2] / "services" / "app"
PILLOW_LAYER = Path(__file__).resolve().parents[2] / "build" / "layers" / "pillow"
SWITCH_PARAM = "/yardviz/designs-enabled"
# The Stripe Payment Link for the Project Pass (ADR-0012). Not created here: set it
# yourself, so test mode, live mode or "off" can change without a deploy.
PASS_LINK_PARAM = "/yardviz/pass-payment-link"
# A restricted Stripe key (Checkout Sessions: read) as a SecureString, so the API
# can confirm a payment when the buyer comes back from checkout. Optional.
STRIPE_KEY_PARAM = "/yardviz/stripe-secret-key"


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
                allowed_methods=[s3.HttpMethods.POST],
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
            visibility_timeout=Duration.minutes(8),  # longer than the worker timeout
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

        common_env = {
            "TABLE_NAME": table.table_name,
            "MEDIA_BUCKET": media.bucket_name,
            "SENDER_EMAIL": sender_email,
            "SITE_URL": f"https://{domain_name}",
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
                "DAILY_DESIGNS_PER_USER": str(config["dailyDesignsPerUser"]),
                "DAILY_DESIGNS_TOTAL": str(config["dailyDesignsTotal"]),
                "DESIGNS_SWITCH_PARAM": SWITCH_PARAM,
                "DAILY_PHOTO_CHECKS_PER_USER": str(config["dailyPhotoChecksPerUser"]),
                "DAILY_PHOTO_CHECKS_TOTAL": str(config["dailyPhotoChecksTotal"]),
                "TEXT_MODEL_ID": config["textModelId"],
                "TEXT_MODEL_REGION": config["textModelRegion"],
                "PASS_LINK_PARAM": PASS_LINK_PARAM,
                "STRIPE_KEY_PARAM": STRIPE_KEY_PARAM,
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
        queue.grant_send_messages(api_fn)
        switch.grant_read(api_fn)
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
            timeout=Duration.minutes(4),  # up to 2 image edits plus 3 Claude calls
            log_group=logs.LogGroup(self, "WorkerFnLogs", retention=logs.RetentionDays.ONE_MONTH,
                                    removal_policy=RemovalPolicy.DESTROY),
            environment={
                **common_env,
                "TEXT_MODEL_ID": config["textModelId"],
                "TEXT_MODEL_REGION": config["textModelRegion"],
                "GEMINI_MODEL": config["geminiModel"],
                "GEMINI_KEY_PARAM": config["geminiKeyParameter"],
            },
        )
        worker_fn.add_event_source(event_sources.SqsEventSource(
            queue, batch_size=1, max_concurrency=2, report_batch_item_failures=True,
        ))
        table.grant(worker_fn, "dynamodb:GetItem", "dynamodb:UpdateItem")
        media.grant_read(worker_fn, "clean/*")
        media.grant_put(worker_fn, "designs/*")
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
        ]
        for path, method in routes:
            api.add_routes(path=path, methods=[method], integration=integration)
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
            self, "GeminiErrorsAlarm", alarm_description="Gemini image edits are failing (check key and billing)",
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
