"""Static site: private S3 bucket behind CloudFront, with DNS for apex and www.

The same distribution also fronts the API at /api/* (ADR-0005, ADR-0006).
"""
from pathlib import Path

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_certificatemanager as acm
from aws_cdk import aws_cloudfront as cloudfront
from aws_cdk import aws_cloudfront_origins as origins
from aws_cdk import aws_route53 as route53
from aws_cdk import aws_route53_targets as targets
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_s3_deployment as s3deploy
from constructs import Construct

from stacks.backend import Backend

WEB_DIR = Path(__file__).resolve().parents[2] / "web"


class SiteStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        domain_name: str,
        certificate_arn: str,
        config: dict,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        zone = route53.HostedZone.from_lookup(self, "Zone", domain_name=domain_name)
        # Created once in us-east-1 by scripts/request-certificate.sh (see ADR-0003).
        certificate = acm.Certificate.from_certificate_arn(self, "SiteCertificate", certificate_arn)
        www_name = f"www.{domain_name}"

        # Private bucket: no public access at all. Only CloudFront can read it (OAC).
        # The site files live in git, so the bucket is safe to delete with the stack.
        site_bucket = s3.Bucket(
            self,
            "SiteBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            object_ownership=s3.ObjectOwnership.BUCKET_OWNER_ENFORCED,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        distribution = cloudfront.Distribution(
            self,
            "SiteDistribution",
            comment=f"{domain_name} static site",
            default_behavior=cloudfront.BehaviorOptions(
                # Origin Access Control: CloudFront signs its requests to S3;
                # the bucket policy CDK writes allows only this distribution.
                origin=origins.S3BucketOrigin.with_origin_access_control(site_bucket),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                cache_policy=cloudfront.CachePolicy.CACHING_OPTIMIZED,
                response_headers_policy=cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
                compress=True,
            ),
            domain_names=[domain_name, www_name],
            certificate=certificate,
            minimum_protocol_version=cloudfront.SecurityPolicyProtocol.TLS_V1_2_2021,
            default_root_object="index.html",
            # North America + Europe edge locations only: the cheapest price class,
            # and every Elk Grove visitor is served from a US edge anyway.
            price_class=cloudfront.PriceClass.PRICE_CLASS_100,
            http_version=cloudfront.HttpVersion.HTTP2_AND_3,
            error_responses=[
                # A private bucket answers 403 for missing files; show the 404 page.
                cloudfront.ErrorResponse(
                    http_status=403,
                    response_http_status=404,
                    response_page_path="/404.html",
                    ttl=Duration.minutes(5),
                ),
                cloudfront.ErrorResponse(
                    http_status=404,
                    response_http_status=404,
                    response_page_path="/404.html",
                    ttl=Duration.minutes(5),
                ),
            ],
        )

        # The API and design pipeline. CloudFront sends /api/* to it: same domain
        # as the site, so the browser makes no cross-origin API calls.
        # The id "LeadCapture" is kept from the first release (see backend.py).
        backend = Backend(self, "LeadCapture", zone=zone, domain_name=domain_name, config=config)
        api_origin = origins.HttpOrigin(
            backend.api_domain, protocol_policy=cloudfront.OriginProtocolPolicy.HTTPS_ONLY
        )
        distribution.add_behavior(
            "/api/*",
            api_origin,
            viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.HTTPS_ONLY,
            allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
            # Never cache API answers; pass the query string, body and headers
            # through, except Host (API Gateway needs its own hostname).
            cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
            origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
            response_headers_policy=cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
        )

        # Public share pages and their images (ADR-0013), rendered by the API Lambda.
        # Cached a few minutes at the edge (the Lambda sets Cache-Control), keyed on
        # the path only: no cookies, headers or query strings reach the Lambda.
        share_cache = cloudfront.CachePolicy(
            self, "ShareCache",
            comment="YardViz share pages: cache by path, honor origin Cache-Control",
            default_ttl=Duration.minutes(5), min_ttl=Duration.seconds(0), max_ttl=Duration.hours(1),
            cookie_behavior=cloudfront.CacheCookieBehavior.none(),
            header_behavior=cloudfront.CacheHeaderBehavior.none(),
            query_string_behavior=cloudfront.CacheQueryStringBehavior.none(),
            enable_accept_encoding_gzip=True, enable_accept_encoding_brotli=True,
        )
        distribution.add_behavior(
            "/s/*",
            api_origin,
            viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            allowed_methods=cloudfront.AllowedMethods.ALLOW_GET_HEAD,
            cache_policy=share_cache,
            response_headers_policy=cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
        )

        # DNS: apex and www both point at CloudFront, over IPv4 (A) and IPv6 (AAAA).
        cf_target = route53.RecordTarget.from_alias(targets.CloudFrontTarget(distribution))
        for record_id, name in (("Apex", domain_name), ("Www", www_name)):
            route53.ARecord(self, f"{record_id}A", zone=zone, record_name=name, target=cf_target)
            route53.AaaaRecord(self, f"{record_id}Aaaa", zone=zone, record_name=name, target=cf_target)

        # Upload web/ to the bucket and clear CloudFront's cache on every deploy.
        s3deploy.BucketDeployment(
            self,
            "DeploySite",
            sources=[
                s3deploy.Source.asset(str(WEB_DIR)),
                # Public values only (pool domain and app client id), for admin.html.
                s3deploy.Source.json_data("admin-config.json", backend.admin_config),
            ],
            destination_bucket=site_bucket,
            distribution=distribution,
            distribution_paths=["/*"],
            # Browsers must check with CloudFront before reusing a file (a quick
            # 304 when nothing changed), so after a deploy no visitor mixes a new
            # page or script with an old stylesheet. CloudFront still caches at
            # the edge and is cleared on every deploy.
            cache_control=[s3deploy.CacheControl.from_string("public, max-age=0, must-revalidate")],
        )

        CfnOutput(self, "SiteUrl", value=f"https://{domain_name}")
        CfnOutput(self, "CloudFrontDomain", value=distribution.distribution_domain_name)
        CfnOutput(self, "DistributionId", value=distribution.distribution_id)
        CfnOutput(self, "SiteBucketName", value=site_bucket.bucket_name)
