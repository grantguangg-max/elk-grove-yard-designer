#!/usr/bin/env python3
"""Pre-flight check: can this AWS account call Claude on Bedrock, and does the
Gemini API key in SSM work?

Run from the repo root before deploying (uses your AWS CLI credentials):
    python scripts/check_bedrock.py

It reads the model ids and regions from infra/cdk.json, makes one small call to
each model (about $0.08 in total), and saves the test image to output/.
If the configured region fails, it tries the other US regions and tells you
which values to put in infra/cdk.json.
"""
import base64
import io
import json
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
CONTEXT = json.loads((ROOT / "infra" / "cdk.json").read_text())["context"]
REGIONS = ["us-east-2", "us-west-2", "us-east-1"]


def test_text(region, model_id):
    client = boto3.client("bedrock-runtime", region_name=region)
    start = time.time()
    response = client.converse(
        modelId=model_id,
        messages=[{"role": "user", "content": [{"text": "Reply with the single word OK."}]}],
        inferenceConfig={"maxTokens": 10},
    )
    text = response["output"]["message"]["content"][0]["text"].strip()
    return f"replied {text!r} in {time.time() - start:.1f}s"


def sample_yard():
    image = Image.new("RGB", (1024, 640), (150, 190, 230))  # sky
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 380, 1024, 640], fill=(110, 150, 70))   # lawn
    draw.rectangle([300, 180, 760, 400], fill=(200, 190, 170))  # house
    draw.polygon([(280, 190), (530, 80), (780, 190)], fill=(120, 80, 60))  # roof
    draw.rectangle([490, 290, 560, 400], fill=(90, 60, 40))    # door
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=88)
    return buffer.getvalue()


def check(label, fn, model_key, region_key):
    model_id, region = CONTEXT[model_key], CONTEXT[region_key]
    candidates = [region] + [r for r in REGIONS if r != region]
    for r in candidates:
        try:
            print(f"  {label} in {r}: {fn(r, model_id)}")
            if r != region:
                print(f'  -> set "{region_key}": "{r}" in infra/cdk.json')
            return True
        except (ClientError, RuntimeError) as err:
            code = err.response["Error"]["Code"] if isinstance(err, ClientError) else "Error"
            print(f"  {label} in {r}: FAILED ({code}: {str(err)[:160]})")
    return False


def check_gemini():
    import urllib.error
    import urllib.request
    name = CONTEXT.get("geminiKeyParameter", "/yardviz/gemini-api-key")
    try:
        key = boto3.client("ssm", region_name=CONTEXT["appRegion"]).get_parameter(
            Name=name, WithDecryption=True)["Parameter"]["Value"].strip()
    except ClientError as err:
        print(f"  Gemini key: FAILED to read {name} from SSM ({err.response['Error']['Code']}).")
        print("  -> create it: see the deploy steps (read -s ... aws ssm put-parameter --type SecureString)")
        return False
    body = {"contents": [{"role": "user", "parts": [
        {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(sample_yard()).decode("ascii")}},
        {"text": "Replace the green lawn with a California native garden of sage, manzanita and "
                 "decomposed granite. Keep the house exactly the same."}]}],
        "generationConfig": {"responseModalities": ["IMAGE"]}}
    model = CONTEXT.get("geminiModel", "gemini-3.1-flash-image")
    url = f"https://generativelanguage.googleapis.com/v1/models/{model}:generateContent"
    request = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
    start = time.time()
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as err:
        print(f"  Gemini {model}: FAILED HTTP {err.code}: {err.read()[:300].decode('utf-8', 'replace')}")
        return False
    for cand in result.get("candidates") or []:
        for part in (cand.get("content") or {}).get("parts") or []:
            data = part.get("inlineData") or part.get("inline_data")
            if data:
                out = ROOT / "output" / "check-gemini.png"
                out.parent.mkdir(exist_ok=True)
                out.write_bytes(base64.b64decode(data["data"]))
                print(f"  Gemini {model}: image saved to {out.relative_to(ROOT)} in {time.time() - start:.1f}s")
                return True
    print(f"  Gemini {model}: FAILED, no image returned: {json.dumps(result)[:300]}")
    return False


if __name__ == "__main__":
    print(f"Account: {boto3.client('sts').get_caller_identity()['Account']}")
    print(f"Text model:  {CONTEXT['textModelId']}")
    ok_text = check("text", test_text, "textModelId", "textModelRegion")
    print("Gemini (image edits):")
    ok_gemini = check_gemini()
    ok = ok_text and ok_gemini
    print("\nAll good: ready to deploy." if ok else "\nFix the failures above before deploying.")
    sys.exit(0 if ok else 1)
