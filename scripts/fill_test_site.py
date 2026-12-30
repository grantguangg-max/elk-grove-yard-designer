"""Fill the test copy of the site (ADR-0075) with sample designs, and print its sign-in links.

    python scripts/fill_test_site.py                 # 5 test accounts, links that work for 14 days
    python scripts/fill_test_site.py --accounts 2

Each account is made up (tester1@example.com), has a Project Pass and the same four finished designs of our example home. A link works once and then
keeps that browser signed in for 7 days. Run it again for fresh links: the accounts and their designs start over.

It only ever writes to the stack named YardTestStack, and stops if that stack isn't marked as a test copy.
"""
import argparse
import json
import os
import secrets
import sys
import uuid
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STACK = "YardTestStack"
EXAMPLES = ROOT / "web" / "examples"
sys.path.insert(0, str(ROOT / "services" / "app"))

# What to test with each design. The four of an account, in the order the page lists them.
DESIGNS = [
    {"case": "Front yard, not measured yet", "style": "california_native"},
    {"case": "Front yard, already measured", "style": "california_native", "measured": True},
    {"case": "Front yard with plants the City doesn't accept", "style": "pollinator_cottage", "measured": True},
    {"case": "Back yard that keeps its lawn: no map and no rebate", "style": "california_native", "area": "back"},
]
# The sample home has no back yard picture, so the pictures still show its front. The words are for a back yard that keeps its lawn.
BACK_WORDS = {
    "design_summary": "The lawn stays. California native beds go in around it, with a small patio by the back door and a western redbud for shade.",
    "zones": [
        {"where": "around the lawn", "design": "John Dourley manzanita, Cleveland sage and deer grass along the fence, with California fuchsia and blue-eyed grass in front"},
        {"where": "by the patio", "design": "one western redbud, with poppies seeded around it"},
        {"where": "by the back door", "design": "a small stone patio with room for two chairs, and a flagstone walk to it"},
    ],
    "phasing": "Do the beds, the mulch and the drip irrigation first. The patio and the path lights can wait. The lawn stays as it is.",
}
LABELS = {"california_native": "California native", "pollinator_cottage": "Pollinator cottage"}


def dynamo(value):
    return json.loads(json.dumps(value), parse_float=Decimal)


def design(case, owner, now):
    """One finished design, and the pictures it needs: ({item}, {key: file})."""
    import estimate
    import plants as plant_list
    sample = json.loads((EXAMPLES / "sample-plan.json").read_text())
    style, area = case["style"], case.get("area", "front")
    did, prefs, analysis = uuid.uuid4().hex, sample["prefs"], sample["analysis"]
    shop = {k: sample["shopping"][k] for k in ("version", "materials", "tips")}
    rows = [{k: v for k, v in p.items() if k not in ("look", "spacing_ft", "by_size")} for p in sample["shopping"]["plants"]]
    if style != "california_native":
        look = json.loads((EXAMPLES / "demo.json").read_text())["styles"][style]["budgets"]["15k_30k"]
        rows = []
        for p in look["plants"]:
            known = plant_list.find(p["name"])
            tree = known["type"] == "tree"
            rows.append({"name": p["name"], "botanical_name": known["botanical"], "quantity": 1 if tree else 4, "container": "15 gallon" if tree else "1 gallon",
                         "mature_width_ft": known["width"], "where": "by the front door" if tree else "in the main bed"})
        shop["tips"] = sample["shopping"]["tips"][:1]
        analysis = {**analysis, "design_summary": look["summary"], "plants": look["plants"],
                    "zones": [{"where": "main bed", "design": ", ".join(p["name"] for p in look["plants"][1:])}, {"where": "by the front door", "design": look["plants"][0]["name"]}]}
    labels = {**prefs["labels"], "style": LABELS[style], "area": "Front yard" if area == "front" else "Back yard"}
    prefs = {**prefs, "style": style, "area": area, "labels": labels}
    if area != "front":
        prefs.update(lawn="keep", labels={**labels, "lawn": "Keep the lawn"})
        analysis = {**analysis, **BACK_WORDS}
        rows = [{**p, "where": "in the beds around the lawn"} for p in rows]
    item = {
        "pk": f"DESIGN#{did}", "owner": owner, "status": "done", "photo_id": uuid.uuid4().hex, "clean_key": f"clean/{did}.jpg", "prefs": prefs,
        "photo_summary": case["case"], "created_at": now, "expires_at": now + 90 * 86400, "style_label": labels["style"], "area_label": labels["area"],
        "design_key": f"designs/{did}.jpg", "before_key": f"designs/{did}-before.jpg", "image_size": sample["image_size"],
        "estimate": estimate.compute(prefs), "analysis": analysis, "shopping": {**shop, "plants": rows, "asked": [p["name"] for p in rows]},
    }
    if area == "front":
        item["map_spots"] = {"version": 1, "at": now, "things": sample["seen"]["things"] if style == "california_native" else []}
    if case.get("measured"):
        item["yard"] = {**sample["yard"], "at": now * 1000}
    before = EXAMPLES / "home-before.jpg"
    return item, {item["design_key"]: EXAMPLES / f"home-big-{style}.jpg", item["before_key"]: before, item["clean_key"]: before}


def fill(table, put_file, site, accounts=5, days=14):
    """Make the test accounts and return their sign-in links. put_file(key, path) stores a picture."""
    from common import email_id, now, sha256
    links = []
    for n in range(1, accounts + 1):
        email, t, token = f"tester{n}@example.com", now(), secrets.token_urlsafe(32)
        pk, ids = email_id(email), []
        for k, case in enumerate(DESIGNS):
            item, files = design(case, pk, t + k)
            for name, path in files.items():
                put_file(name, path)
            table.put_item(Item=dynamo(item))
            ids.append(item["pk"][7:])
        table.put_item(Item={"pk": pk, "email": email, "status": "verified", "created_at": t, "design_ids": ids[::-1],
                             "pass_until": t + 30 * 86400, "pass_designs_left": 60, "login_token_hash": sha256(token), "login_expires": t + days * 86400})
        links.append(f"{site}/api/auth/verify?id={pk}&t={token}")
    return links


def main():
    import boto3
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--accounts", type=int, default=5)
    parser.add_argument("--region", default="us-east-2")
    args = parser.parse_args()
    stack = boto3.client("cloudformation", region_name=args.region).describe_stacks(StackName=STACK)["Stacks"][0]
    out = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    if out.get("IsTestCopy") != "yes":
        raise SystemExit("That stack isn't marked as a test copy. Nothing was changed.")
    os.environ.update({"AWS_REGION": args.region, "AWS_DEFAULT_REGION": args.region, "TABLE_NAME": out["TableName"]})
    s3 = boto3.client("s3", region_name=args.region)
    links = fill(boto3.resource("dynamodb", region_name=args.region).Table(out["TableName"]),
                 lambda key, path: s3.upload_file(str(path), out["MediaBucketName"], key, ExtraArgs={"ContentType": "image/jpeg"}), out["SiteUrl"], args.accounts)
    print("Test site: " + out["SiteUrl"] + "\nEach link signs in once:")
    for link in links:
        print("  " + link)


if __name__ == "__main__":
    main()
