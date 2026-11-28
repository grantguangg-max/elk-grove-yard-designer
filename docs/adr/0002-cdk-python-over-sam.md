# ADR-0002: Define infrastructure with AWS CDK (Python) instead of SAM

- **Status:** Proposed
- **Date:** 2026-11-25
- **Decider:** Grant Guan

## Context

- Everything must be infrastructure-as-code, so the stack can be rebuilt, reviewed and explained.
- The stack goes well beyond Lambda and API Gateway: CloudFront, ACM in a second region, Route 53, WAF, SQS, DynamoDB, SES, Budgets and IAM.
- I read Python comfortably; AI writes most of the code, and I review every `cdk diff` before deploying.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. AWS CDK in Python | Real code (loops, functions); high-level constructs set safe defaults (OAC, bucket policies, least-privilege grants); `cdk diff` shows changes before deploy | Extra layer over CloudFormation to learn; needs Node.js for the CLI and Docker for bundling Python Lambdas |
| B. AWS SAM (YAML) | Simple for Lambda + API Gateway; fast local testing with `sam local` | CloudFront, ACM, WAF, Budgets need raw CloudFormation; long YAML files |
| C. Terraform | Multi-cloud, widely used | Separate state to manage; less aligned with AWS-native exam topics |
| D. Console clicks | Fastest the first time | Not repeatable, not reviewable, nothing to show in a portfolio |

## Decision

We chose **A (CDK in Python)** because it covers every service in the plan in one language I already read, and its constructs generate secure defaults (for example, the OAC bucket policy) that I would otherwise hand-write.

## Consequences

- **Good:** one `cdk deploy` rebuilds the environment; changes are reviewed as diffs in Git.
- **Bad / trade-offs:** I depend on Docker for Lambda packaging; CDK upgrades occasionally rename or deprecate APIs.
- **Follow-ups:** pin `aws-cdk-lib` in `infra/requirements.txt`; upgrade on purpose, not by accident.

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [x] Reliability
- [ ] Performance efficiency
- [ ] Cost optimization
- [ ] Sustainability

## Revisit when

The app becomes mostly Lambda + API Gateway with heavy local testing needs (SAM), or the project goes multi-cloud (Terraform).

## Interview summary (30 seconds)

> My stack spans about ten AWS services, not just Lambda, so I needed IaC that handles CloudFront, ACM, WAF and Budgets as easily as functions. CDK in Python let me express that as reviewable code, and its constructs write secure defaults like the origin-access-control bucket policy for me. I review every `cdk diff` before I deploy.
