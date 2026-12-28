# YardViz: rules for working in this repository

YardViz (yardviz.com) turns one photo of a yard into a new design, a plant plan and a ballpark cost, for Greater
Sacramento homeowners. It is a live business and a public AWS portfolio project. Grant makes the decisions and runs
every deploy.

## Never

- Never deploy, and never ask for AWS credentials. Grant runs `cdk deploy` himself.
- Never put a key, password, token or customer detail in the code, a commit, a pull request or a chat. This repository is
  public. Keys live in AWS SSM Parameter Store.
- Never commit test photos of homes. Photos stay out unless they are generated sample homes with no address showing.
- Never merge. Open a draft pull request and wait for Grant.
- Never weaken a limit on cost or abuse (daily quotas, global caps, the kill switch) without asking first.

## Run the tests

```bash
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install -q -r requirements-dev.txt
/tmp/venv/bin/python -m pytest -q
```

All tests must pass (558 at v27.1, about 2 minutes). They need no AWS account and make no paid calls. Paste the last line
of the result in the pull request.

`scripts/run_test_set.py` draws real pictures. It needs Grant's AWS login and costs about 5 to 9 cents a design, so write
the exact command for him instead of running it.

## Where things are

| Path | What |
| --- | --- |
| `web/` | The site: plain HTML, CSS and JavaScript, no build step |
| `services/app/api.py` | The API |
| `services/app/worker.py` | Makes a design: plan, brief, picture, checks |
| `services/app/compose.py`, `area.py` | Measures the picture against the photo |
| `services/app/trees.py` | Decides whether a new tree has room |
| `services/app/estimate.py` | Every cost number. The model never sets a price |
| `services/app/options.py` | Styles, features and the choices in the form |
| `infra/` | AWS CDK in Python, region us-east-2, settings in `infra/cdk.json` |
| `docs/adr/` | The decision log |
| `tests/` | pytest |

## How to make a change

1. Branch from `main`. One topic per pull request.
2. Say what changes for the visitor, and why, in plain words. Grant has to be able to explain it in an interview.
3. Add or update a test for every change in behavior.
4. A new design decision gets a record in `docs/adr/`, numbered after the last one. A follow-up goes in the existing record.
5. End the pull request with: test result, what Grant should check on the live site, the deploy commands, and how to undo it.

Deploy commands for Grant, after he merges:

```bash
cd ~/projects/elk-grove-yard-designer && git pull
source infra/.venv/bin/activate
cd infra && cdk diff && cdk deploy
```

## Words on the site

- Say "YardViz design". Site and marketing copy doesn't talk about AI, but the disclosures in the terms, the privacy page and
  the help chat stay.
- A cost is a "ballpark planning estimate, not a bid".
- Don't promise quotes, callbacks or a rebate.
- Costs, plant water use and rebate rules must match the code and their sources. If a number changes in one place, change it
  everywhere it is shown.
