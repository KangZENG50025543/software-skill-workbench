"""Run the Photopea demo on one PSD, save the editable result and reopened preview."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "runtime"))
from provider import encode, key, read, sha, write
from run_demo import cases, execute, material_path


def knowledge_for(condition, folder):
    if condition == "none":
        return {"version": "none"}
    if condition == "raw":
        request = read(folder / "requests/v1/request.json")
        source = json.loads(request["messages"][1]["content"])
        return {"version": "raw", "source_experience": source,
                "feedback_experience": read(folder / "feedback.json")}
    version = {"initial": "v1", "updated": "v2"}[condition]
    skill = read(folder / (version + ".json"))
    request = read(folder / "requests" / version / "request.json")
    receipt = read(folder / "requests" / version / "receipt.json")
    answer = json.loads(receipt["reply"]["choices"][0]["message"]["content"])
    if (sha(skill["text"].encode()) != skill["sha256"]
            or sha(encode(request)) != receipt["request_sha256"]
            or receipt["request_sha256"] != skill["receipt"]["request_sha256"]
            or answer["text"].strip() != skill["text"]
            or receipt["reply"]["id"] != skill["receipt"]["response_id"]):
        raise ValueError("The learned text differs from its bound model request or response")
    return {"version": version, "skill": skill["text"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", choices=["transfer", "current"])
    parser.add_argument("--input", type=Path)
    parser.add_argument("--replacement", type=Path)
    parser.add_argument("--instruction")
    parser.add_argument("--condition", choices=["none", "raw", "initial", "updated"], default="updated")
    parser.add_argument("--knowledge", type=Path, default=ROOT / "prepared")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.example and (args.input or args.replacement):
        parser.error("Use --example or your own --input and --replacement")
    if args.example:
        case = cases()[args.example].copy()
        custom = args.instruction is not None and args.instruction.strip() != case["instruction"]
        if args.instruction is not None:
            case["instruction"] = args.instruction.strip()
    else:
        if not all((args.input, args.replacement, args.instruction)):
            parser.error("Provide --input, --replacement and --instruction or select --example")
        case = dict(id="custom", start_psd=str(args.input.resolve()),
                    replacement_png=str(args.replacement.resolve()), instruction=args.instruction.strip())
        custom = True
    if not case["instruction"]:
        parser.error("A nonempty user instruction is required")
    if args.output.resolve() in {material_path(case, name) for name in ("start_psd", "replacement_png")}:
        parser.error("Choose a result directory separate from the input files")
    out = args.output.resolve()
    condition = knowledge_for(args.condition, args.knowledge.resolve())
    key()
    started = time.monotonic()
    record = execute(out / "trace", case, args.condition, condition, custom)
    for name, field in [("delivery.psd", "output"), ("preview.png", "reopened")]:
        shutil.copyfile(record["files"][field], out / name)
    usage = [step["receipt"]["usage"] for step in record["action_history"]]
    result = {k: record[k] for k in ("id", "instruction", "submitted", "termination", "artifact_pass",
              "qualified", "checks", "knowledge_sha256", "skill_version", "input_sha256", "output_sha256",
              "decision_count", "model", "completed_utc")}
    result.update(condition=args.condition, strict_pass=record["qualified"], reopened=True,
                  actions=[step.get("action") for step in record["action_history"]],
                  usage={k:sum(u[k] for u in usage) for k in ("prompt_tokens","completion_tokens","total_tokens")},
                  wall_seconds=time.monotonic()-started, saved_file="delivery.psd", preview="preview.png",
                  initial="trace/"+str(Path(record["files"]["initial"]).relative_to(out/"trace").as_posix()),
                  trace="trace/result.json", files={"output":"delivery.psd","preview":"preview.png"})
    write(out / "result.json", result)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()

