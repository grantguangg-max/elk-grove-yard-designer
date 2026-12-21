# Sample yard

The photo visitors can design without uploading their own ("Try the sample yard").
CDK copies this folder to the media bucket under `samples/` (ADR-0017).

- `sample-yard.jpg`: the photo. No house numbers, plates, people or street signs.
- `sample-yard.json`: its photo-check result (what the check would say), plus `size`.

To swap in a new photo, run from the repo root with AWS credentials that can call Bedrock:

    python3 scripts/make_sample_yard.py ~/Pictures/yv-elkgrove-front-01.jpg

It cleans the photo the same way uploads are cleaned, runs the real photo check and
writes both files here. Look at the JSON, then deploy.
