# ADR-0003: Deploy in the account's home region; certificate in us-east-1 by script; Bedrock in the home region (us-east-2)

- **Status:** Accepted
- **Date:** 2026-11-25
- **Decider:** Grant Guan

## Context

- This AWS account was created through AWS's new sign-up experience, so it is a *project* account inside an AWS-managed organization.
- AWS-managed service control policies (SCPs) sit above IAM. Even with `AdministratorAccess`, CloudFormation (and therefore CDK) is denied everywhere except the project's **home region: `us-east-2` (US East, Ohio)**.
- In **us-east-1** the SCPs allow only global and "partitional" services, including ACM, CloudFront, Route 53, WAF and Budgets, but not CloudFormation.
- Bedrock calls are allowed in the home region, and both models (Claude Haiku 4.5 and Stability Control Structure) are offered in us-east-2. A test call from us-east-2 returned in 668 ms. us-west-2 also allows Bedrock calls and stays as the fallback.
- CloudFront accepts TLS certificates only from ACM in us-east-1.
- First symptom: `cdk bootstrap` in us-west-2 and us-east-1 failed with `AccessDenied ... explicit deny in a service control policy`.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Work within the guardrails: all stacks in the home region; certificate created once in us-east-1 with a CLI script and passed to CDK by ARN; Lambda calls Bedrock in the same region (us-east-2) | Keeps the account's AWS-managed spend limits as an extra safety net; no irreversible change; small code change | The certificate sits outside CloudFormation (one documented script); if a model is ever missing from us-east-2, the worker switches to us-west-2 by config |
| B. Activate "advanced features" in AWS Settings, then edit the SCPs | Any region, full control of the organization | **Irreversible**; removes spend limits; I'd own organization-level guardrails earlier than I need to |
| C. Open a separate standard AWS account | Classic account with no project guardrails | Redo verification, Bedrock access and budgets; no reason to split accounts this early |

## Decision

We chose **A**. It works within the account's guardrails, keeps the spend limits, and needs no irreversible change. The certificate is the only resource outside CDK, and `scripts/request-certificate.sh` makes it repeatable.

## Consequences

- **Good:** the guardrails stay as an extra cost and security control; the deploy stays a single CDK stack in one region.
- **Bad / trade-offs:** the certificate's lifecycle is managed by script, not CloudFormation (ACM still renews it automatically while the DNS validation records exist). Bedrock stays in-region, with us-west-2 as a fallback.
- **Follow-ups:** the Week 3 worker Lambda reads `BEDROCK_REGION` from config (default `us-east-2`, fallback `us-west-2`). Revisit option B if a needed service or region is ever blocked.

## Well-Architected pillars touched

- [x] Operational excellence
- [x] Security
- [x] Reliability
- [ ] Performance efficiency
- [x] Cost optimization
- [ ] Sustainability

## Revisit when

A required service or region is blocked by the project SCPs, or the project needs multiple accounts (for example, separate dev and prod).

## Interview summary (30 seconds)

> My first `cdk bootstrap` failed with an explicit deny from a service control policy, even though I had admin access. I traced it to AWS-managed guardrails on my account that allow CloudFormation only in one home region. Instead of making an irreversible change to lift them, I designed within them: the app runs in the home region, the CloudFront certificate is created by a small script in us-east-1, and Lambda calls Bedrock in the same region. It's the same situation as working inside a company's landing zone.
