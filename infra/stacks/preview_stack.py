"""A test copy of the site at an address of its own (ADR-0075).

It has the same pages and the same API code, with its own table and its own picture bucket. It shares nothing with YardSiteStack and can't reach it: its
one function may use its own table, bucket and switch, and nothing else. So it can't send email, take a payment, call a model or read a key. Finished
sample designs and sign-in links come from scripts/fill_test_site.py.

    cd infra && cdk deploy YardTestStack -c testSite=true
    cd infra && cdk destroy YardTestStack -c testSite=true      # removes all of it
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_apigatewayv2 as apigwv2
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_dynamodb as dynamodb
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from aws_cdk import aws_ssm as ssm
from constructs import Construct

from stacks.backend import APP_CODE, PILLOW_LAYER, ROUTES

WEB_DIR = Path(__file__).resolve().parents[2] / "web"
SWITCH_PARAM = "/yardviz-test/designs-enabled"


def version():
    """The commit these pages come from, so a tester can tell which version they are looking at."""
    try:
        return subprocess.run(["git", "log", "-1", "--format=%h, %cd", "--date=format:%b %d"], cwd=Path(__file__).parent, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


BANNER = ('<div style="background:#F2C14E;color:#15231B;text-align:center;font:700 14px/1.4 sans-serif;padding:6px 12px" class="no-print" data-test-copy>'
          f"Test copy of YardViz, version {version()}. Nothing here is real, and new designs are off.</div><style>@media print {{ [data-test-copy] {{ display: none }} }}</style>")
BEACON = re.compile(r"[ \t]*<script[^>]*cloudflareinsights[^>]*></script>\n?")


def pages(source=WEB_DIR):
    """The site's files with a banner on every page and without visit counts, so tests never show up in the live site's numbers."""
    out = Path(tempfile.mkdtemp(prefix="yardviz-test-")) / "web"
    shutil.copytree(source, out)
    for page in out.glob("*.html"):
        html = BEACON.sub("", page.read_text(encoding="utf-8"))
        if "cloudflareinsights" in html:
            raise SystemExit(f"{page.name} would still count test visits.")
        page.write_text(re.sub(r"(<body[^>]*>)", lambda m: m[1] + BANNER, html, count=1), encoding="utf-8")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    return out


class PreviewStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, config: dict, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        def bucket(name):
            return s3.Bucket(self, name, block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
                             object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED, removal_policy=RemovalPolicy.DESTROY, auto_delete_objects=True)
        site, media = bucket("TestSite"), bucket("TestMedia")
        table = dynamodb.TableV2(self, "TestTable", partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
                                 billing=dynamodb.Billing.on_demand(), time_to_live_attribute="expires_at", removal_policy=RemovalPolicy.DESTROY)
        switch = ssm.StringParameter(self, "TestDesignsSwitch", parameter_name=SWITCH_PARAM, string_value="false",
                                     description="YardViz test copy: new designs stay off")
        if not (PILLOW_LAYER / "python" / "PIL").is_dir():
            raise SystemExit("Pillow layer not built. From the repo root run: ./scripts/build_layer.sh")
        pillow = lambda_.LayerVersion(self, "TestPillow", code=lambda_.Code.from_asset(str(PILLOW_LAYER)),
                                      compatible_runtimes=[lambda_.Runtime.PYTHON_3_12], compatible_architectures=[lambda_.Architecture.ARM_64])
        fn = lambda_.Function(
            self, "TestApiFn", description="YardViz test copy: API", runtime=lambda_.Runtime.PYTHON_3_12, architecture=lambda_.Architecture.ARM_64,
            handler="api.handler", code=lambda_.Code.from_asset(str(APP_CODE), exclude=["__pycache__", "*.pyc"]), layers=[pillow], memory_size=512,
            timeout=Duration.seconds(28),
            log_group=logs.LogGroup(self, "TestApiLogs", retention=logs.RetentionDays.ONE_WEEK, removal_policy=RemovalPolicy.DESTROY),
            environment={
                "TABLE_NAME": table.table_name, "MEDIA_BUCKET": media.bucket_name, "DESIGNS_SWITCH_PARAM": SWITCH_PARAM,
                "SITE_URL": "https://test-copy.invalid", "SENDER_EMAIL": "nobody@test-copy.invalid", "NOTIFY_EMAIL": "nobody@test-copy.invalid",
                "QUEUE_URL": "https://test-copy.invalid", "TEXT_MODEL_ID": "off", "TEXT_MODEL_REGION": self.region,
                "DAILY_MAP_LOOKS_TOTAL": "0", "DAILY_PHOTO_CHECKS_TOTAL": "0", "CHAT_DAILY_TOTAL": "0", "DAILY_GUEST_DESIGNS_TOTAL": "0",
                "PASS_DAYS": str(config["passDays"]), "PASS_DESIGNS_PER_DAY": str(config["passDesignsPerDay"]), "PASS_PRICE_LABEL": config["passPriceLabel"],
            },
        )
        table.grant(fn, "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:BatchGetItem")
        for prefix in ("clean/*", "designs/*"):
            media.grant_read(fn, prefix)
            media.grant_delete(fn, prefix)
        switch.grant_read(fn)

        api = apigwv2.HttpApi(self, "TestApi", description="YardViz test copy", create_default_stage=False)
        apigwv2.HttpStage(self, "TestStage", http_api=api, stage_name="$default", auto_deploy=True,
                          throttle=apigwv2.ThrottleSettings(rate_limit=10, burst_limit=20))
        integration = integrations.HttpLambdaIntegration("TestIntegration", fn)
        for path, method in ROUTES:
            api.add_routes(path=path, methods=[method], integration=integration)

        headers = cloudfront.ResponseHeadersPolicy(
            self, "TestHeaders", comment="YardViz test copy: keep it out of search engines",
            custom_headers_behavior=cloudfront.ResponseCustomHeadersBehavior(custom_headers=[
                cloudfront.ResponseCustomHeader(header="X-Robots-Tag", value="noindex, nofollow", override=True)]),
            security_headers_behavior=cloudfront.ResponseSecurityHeadersBehavior(
                content_type_options=cloudfront.ResponseHeadersContentTypeOptions(override=True),
                referrer_policy=cloudfront.ResponseHeadersReferrerPolicy(referrer_policy=cloudfront.HeadersReferrerPolicy.STRICT_ORIGIN_WHEN_CROSS_ORIGIN, override=True)),
        )
        distribution = cloudfront.Distribution(
            self, "TestDistribution", comment="YardViz test copy", default_root_object="index.html", price_class=cloudfront.PriceClass.PRICE_CLASS_100,
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(site), viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED, response_headers_policy=headers, compress=True),
            additional_behaviors={"/api/*": cloudfront.BehaviorOptions(
                origin=origins.HttpOrigin(f"{api.api_id}.execute-api.{self.region}.amazonaws.com", protocol_policy=cloudfront.OriginProtocolPolicy.HTTPS_ONLY),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.HTTPS_ONLY, allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
                cache_policy=cloudfront.CachePolicy.CACHING_DISABLED, origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                response_headers_policy=headers)},
            error_responses=[cloudfront.ErrorResponse(http_status=code, response_http_status=404, response_page_path="/404.html", ttl=Duration.minutes(5)) for code in (403, 404)],
        )
        # No distribution here: refreshing the cache needs a permission that covers every site in the account. max-age=0 makes CloudFront check instead.
        s3deploy.BucketDeployment(self, "DeployTestSite", sources=[s3deploy.Source.asset(str(pages()))], destination_bucket=site,
                                  cache_control=[s3deploy.CacheControl.from_string("public, max-age=0, must-revalidate")])

        CfnOutput(self, "SiteUrl", value=f"https://{distribution.distribution_domain_name}")
        CfnOutput(self, "TableName", value=table.table_name)
        CfnOutput(self, "MediaBucketName", value=media.bucket_name)
        CfnOutput(self, "IsTestCopy", value="yes")
