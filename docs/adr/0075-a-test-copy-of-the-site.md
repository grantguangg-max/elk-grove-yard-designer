# 0075: A test copy of the site

Until now a change was tried on the live site after it was deployed. Grant wanted to have a bigger change tested first, by ChatGPT among others.

## Decision

- `YardTestStack` has the same pages and the same API code at a CloudFront address of its own, with its own table and picture bucket. Its one function may
  use only those and its own switch: no email, no models, no keys, no Stripe. So a mistake in a test can't reach the live site, a customer or a bill.
- New designs are off. `scripts/fill_test_site.py` makes accounts with a Pass and four finished sample designs each, and prints a sign-in link for each.
  The app has no test login: the links use the normal sign-in, with a token the script writes to the test table. The live site gains no back door.
- Every page has a yellow "Test copy" bar, search engines are kept out, and the visit counter is removed so tests don't count as visits.
- It exists only when asked for: `cdk deploy YardTestStack -c testSite=true`. A normal deploy doesn't know about it.
- Everything is on demand, so it costs next to nothing while nobody uses it. `cdk destroy YardTestStack -c testSite=true` removes all of it.

- CDK's helper that copies the pages gets no permission to refresh CloudFront's cache, because that one can't be limited to one site. It can still read
  (not change) the account's shared CDK deployment files.
- The bar shows the commit and its date. ChatGPT's third report (December 30) was about an older copy than the live site, and nothing on the page said so.

## Limits

- It can't test drawing a design, emails or payment. Those are still tried on the live site.
- It shares the AWS account with the live site, not an account of its own.
