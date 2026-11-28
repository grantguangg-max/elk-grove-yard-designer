#!/usr/bin/env bash
# Request (or reuse) the CloudFront TLS certificate in us-east-1 and validate it
# through Route 53 DNS. Run once, after the domain shows "Successful" in Route 53.
#
# Why a script and not CDK: this account's AWS-managed guardrails block
# CloudFormation in us-east-1, but allow ACM and Route 53 there (ADR-0003).
#
# Usage:  ./scripts/request-certificate.sh yourdomain.com
set -euo pipefail

DOMAIN="${1:?Usage: ./scripts/request-certificate.sh yourdomain.com}"
REGION="us-east-1"   # CloudFront only accepts certificates from us-east-1

echo "Looking up the Route 53 hosted zone for ${DOMAIN}..."
ZONE_ID=$(aws route53 list-hosted-zones-by-name --dns-name "${DOMAIN}" \
  --query "HostedZones[?Name=='${DOMAIN}.'].Id | [0]" --output text)
if [ -z "${ZONE_ID}" ] || [ "${ZONE_ID}" = "None" ]; then
  echo "No hosted zone found for ${DOMAIN}. Has the domain registration finished?" >&2
  exit 1
fi
ZONE_ID="${ZONE_ID#/hostedzone/}"
echo "  Hosted zone: ${ZONE_ID}"

# Reuse an existing certificate for this domain if there is one.
ARN=$(aws acm list-certificates --region "${REGION}" \
  --certificate-statuses ISSUED PENDING_VALIDATION \
  --query "CertificateSummaryList[?DomainName=='${DOMAIN}'].CertificateArn | [0]" --output text)

if [ -z "${ARN}" ] || [ "${ARN}" = "None" ]; then
  echo "Requesting a certificate for ${DOMAIN} and www.${DOMAIN}..."
  ARN=$(aws acm request-certificate --region "${REGION}" \
    --domain-name "${DOMAIN}" \
    --subject-alternative-names "www.${DOMAIN}" \
    --validation-method DNS \
    --tags Key=Project,Value=elk-grove-yard-designer \
    --query CertificateArn --output text)
else
  echo "Reusing existing certificate."
fi
echo "  Certificate: ${ARN}"

STATUS=$(aws acm describe-certificate --region "${REGION}" --certificate-arn "${ARN}" \
  --query Certificate.Status --output text)

if [ "${STATUS}" != "ISSUED" ]; then
  echo "Waiting for ACM to publish the DNS validation records..."
  for _ in $(seq 1 30); do
    COUNT=$(aws acm describe-certificate --region "${REGION}" --certificate-arn "${ARN}" \
      --query "length(Certificate.DomainValidationOptions[?ResourceRecord])" --output text)
    [ "${COUNT}" -ge 1 ] && break
    sleep 4
  done

  RECORDS=$(aws acm describe-certificate --region "${REGION}" --certificate-arn "${ARN}" \
    --query "Certificate.DomainValidationOptions[].ResourceRecord" --output json)

  CHANGE_FILE=$(mktemp)
  python3 - "${RECORDS}" > "${CHANGE_FILE}" <<'PY'
import json, sys
records = json.loads(sys.argv[1])
unique = {r["Name"]: r for r in records if r}
print(json.dumps({
    "Comment": "ACM DNS validation for the CloudFront certificate",
    "Changes": [
        {"Action": "UPSERT",
         "ResourceRecordSet": {"Name": r["Name"], "Type": r["Type"], "TTL": 300,
                               "ResourceRecords": [{"Value": r["Value"]}]}}
        for r in unique.values()
    ],
}))
PY

  echo "Writing validation records to Route 53..."
  aws route53 change-resource-record-sets --hosted-zone-id "${ZONE_ID}" \
    --change-batch "file://${CHANGE_FILE}" --query ChangeInfo.Status --output text
  rm -f "${CHANGE_FILE}"

  echo "Waiting for the certificate to be issued (usually 2-10 minutes)..."
  aws acm wait certificate-validated --region "${REGION}" --certificate-arn "${ARN}"
fi

echo
echo "Certificate ISSUED. Put this in infra/cdk.json as \"certificateArn\":"
echo "  ${ARN}"
