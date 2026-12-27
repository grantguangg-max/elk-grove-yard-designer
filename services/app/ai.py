"""Bedrock calls to Claude Haiku 4.5 (vision in, JSON answers out)."""
import json
import os

from common import client, log


class Truncated(ValueError):
    """The answer hit max_tokens, so its JSON is cut off (v20.1)."""


def ask_json(images, system, question, max_tokens=1500, temperature=0.3, model_id=None, label=None):
    """Send JPEG images plus a question to the text model (or model_id); return its JSON answer.
    Raises Truncated when the answer ran out of room, ValueError when it isn't JSON.
    label: log the answer's length under this name, to watch how close it gets to the limit."""
    content = [{"image": {"format": image_format(img), "source": {"bytes": img}}} for img in images]
    content.append({"text": question})
    response = client("bedrock-runtime", os.environ["TEXT_MODEL_REGION"]).converse(
        modelId=model_id or os.environ["TEXT_MODEL_ID"],
        system=[{"text": system}],
        messages=[{"role": "user", "content": content}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": temperature},
    )
    text = "".join(part.get("text", "") for part in response["output"]["message"]["content"])
    if label:
        log("model_answer", kind=label, out_tokens=(response.get("usage") or {}).get("outputTokens"),
            limit=max_tokens, stop=response.get("stopReason"))
    if response.get("stopReason") == "max_tokens":
        raise Truncated(f"answer cut off at {max_tokens} tokens")
    return parse_json(text)


def image_format(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "jpeg"


def parse_json(text):
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("model returned no JSON")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("model JSON is not an object")
    return data
