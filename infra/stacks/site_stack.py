"""Static site: private S3 bucket behind CloudFront, with DNS for apex and www."""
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

WEB_DIR = Path(__file__).resolve().parents[2] / "web"


class SiteStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        domain_name: str,
        certificate_arn: str,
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

        # DNS: apex and www both point at CloudFront, over IPv4 (A) and IPv6 (AAAA).
        cf_target = route53.RecordTarget.from_alias(targets.CloudFrontTarget(distribution))
        for record_id, name in (("Apex", domain_name), ("Www", www_name)):
            route53.ARecord(self, f"{record_id}A", zone=zone, record_name=name, target=cf_target)
            route53.AaaaRecord(self, f"{record_id}Aaaa", zone=zone, record_name=name, target=cf_target)

        # Upload web/ to the bucket and clear CloudFront's cache on every deploy.
        s3deploy.BucketDeployment(
            self,
            "DeploySite",
            sources=[s3deploy.Source.asset(str(WEB_DIR))],
            destination_bucket=site_bucket,
            distribution=distribution,
            distribution_paths=["/*"],
        )

        CfnOutput(self, "SiteUrl", value=f"https://{domain_name}")
        CfnOutput(self, "CloudFrontDomain", value=distribution.distribution_domain_name)
        CfnOutput(self, "DistributionId", value=distribution.distribution_id)
        CfnOutput(self, "SiteBucketName", value=site_bucket.bucket_name)
