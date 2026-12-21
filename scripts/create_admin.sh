#!/usr/bin/env bash
# Create a YardViz admin (ADR-0014). Cognito emails them a temporary password;
# at first sign-in on https://yardviz.com/admin.html they choose a new password
# and set up an authenticator app (required).
#
#   ./scripts/create_admin.sh grant@yardviz.com
#
# To remove an admin later:
#   aws cognito-idp admin-delete-user --region us-east-2 --user-pool-id <pool> --username <email>
set -euo pipefail
EMAIL="${1:?Usage: ./scripts/create_admin.sh you@example.com}"
REGION="${REGION:-us-east-2}"
STACK="${STACK:-YardSiteStack}"

POOL=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='AdminUserPoolId'].OutputValue" --output text)
if [ -z "$POOL" ] || [ "$POOL" = "None" ]; then
  echo "No AdminUserPoolId output on $STACK. Deploy the stack first (cd infra && cdk deploy)." >&2
  exit 1
fi

aws cognito-idp admin-create-user --region "$REGION" --user-pool-id "$POOL" --username "$EMAIL" \
  --user-attributes Name=email,Value="$EMAIL" Name=email_verified,Value=true \
  --desired-delivery-mediums EMAIL --query "User.UserStatus" --output text
aws cognito-idp admin-add-user-to-group --region "$REGION" --user-pool-id "$POOL" --username "$EMAIL" --group-name admins
echo "Created admin $EMAIL in pool $POOL. Check that inbox for the temporary password,"
echo "then sign in at https://yardviz.com/admin.html within 3 days."
