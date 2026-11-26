"""Provider-bound decisions with inspectable request and response receipts."""

import hashlib
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone
from uuid import uuid4

import api_client

MODEL = "deepseek-flash"
PARAMS = dict(
    model=MODEL,
    base_url="https://api.deepseek.com",
    temperature=0.2,
    seed=113,
    json_mode=True,
    thinking="disabled",
)



def utc():
    return datetime.now(timezone.utc).isoformat()


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def put(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid4().hex + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write(path, obj):
    put(
        path,
        (
            json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode(),
    )


def key():
    if value := os.getenv("DEEPSEEK_API_KEY"):
        return value
    config = os.getenv("FUNG_MODEL_CONFIG")
    if config and Path(config).is_file():
        for line in Path(config).read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.partition("=")
            if sep and name.strip().removeprefix("export ") == "DEEPSEEK_API_KEY":
                return value.strip().strip("'").strip('"')
    raise RuntimeError("Missing DeepSeek API configuration")


def ask(folder, system, payload, limit):
    folder = Path(folder)
    req = {
        "parameters": {**PARAMS, "max_tokens": limit},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": encode(payload).decode()},
        ],
    }
    req_hash = sha(encode(req))
    if (folder / "request.json").is_file() and read(folder / "request.json") != req:
        raise RuntimeError("This request directory already belongs to different input")
    if not (folder / "request.json").exists():
        write(folder / "request.json", req)
    if (folder / "receipt.json").is_file():
        stored = read(folder / "receipt.json")
        if stored["request_sha256"] != req_hash:
            raise RuntimeError("Cached receipt mismatch")
    else:
        reply = api_client.chat(req["messages"], api_key=key(), **req["parameters"])
        if reply.get("model") != MODEL or not reply.get("id"):
            raise RuntimeError("Unexpected provider response identity")
        stored = {"utc": utc(), "request_sha256": req_hash, "reply": reply}
        write(folder / "receipt.json", stored)
    response = stored["reply"]
    if response["choices"][0].get("finish_reason") != "stop":
        raise RuntimeError("Incomplete provider response; see receipt")
    answer = json.loads(response["choices"][0]["message"]["content"])
    if not isinstance(answer, dict):
        raise ValueError("Model returned a non-object")
    return answer, {
        "response_id": response["id"],
        "model": response["model"],
        "usage": response["usage"],
        "request_sha256": req_hash,
        "receipt_path": str(folder / "receipt.json"),
    }
