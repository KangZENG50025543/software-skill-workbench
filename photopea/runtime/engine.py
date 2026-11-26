"""Execute a badge-source edit in real Photopea, then check the saved PSD independently."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import os
from tempfile import TemporaryDirectory


from PIL import Image
from psd_tools import PSDImage
from editor import editor
from scoring import rgba, rows
from websocket import WebSocketConnectionClosedException, WebSocketTimeoutException
from startup import PhotopeaUnavailable, boot, seed_cache

TRANSPORT_ERRORS = (OSError, WebSocketConnectionClosedException, WebSocketTimeoutException)


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def image_rgba(blob):
    with Image.open(io.BytesIO(blob)) as picture:
        return picture.convert("RGBA")


def observe(live, psd_data, replacement):
    native = PSDImage.open(io.BytesIO(psd_data))
    target_pixels = rgba(image_rgba(replacement))
    panel = live.snapshot()
    aliases, source_pixels, flat = {}, {}, []

    def visit(panel_rows, container, parents):
        nodes = list(reversed(list(container)))
        if len(nodes) != len(panel_rows):
            raise ValueError("Photopea and the saved PSD disagree on the layer count")
        for row, layer in zip(panel_rows, nodes):
            if row["name"] != layer.name:
                raise ValueError("Photopea and the saved PSD disagree on layer order")
            item = {
                "path": row["path"],
                "name": row["name"],
                "parents": parents,
                "kind": layer.kind,
                "visible": row["visible"],
                "bounds": list(layer.bbox),
            }
            if layer.kind == "smartobject":
                key = layer.smart_object.unique_id
                if key not in source_pixels:
                    child = PSDImage.open(io.BytesIO(layer.smart_object.data))
                    source_pixels[key] = rgba(child.composite(force=True))
                item["embedded"] = aliases.setdefault(key, f"S{len(aliases)+1}")
                item["child_sha256"] = source_pixels[key][1]
                item["child_size"] = list(source_pixels[key][0])
                item["matches_replacement"] = source_pixels[key] == target_pixels
            flat.append(item)
            if layer.is_group():
                visit(row.get("layers", []), layer, parents + [row["name"]])

    visit(panel["layers"], native, [])
    return {
        "width": panel["width"],
        "height": panel["height"],
        "layers": flat,
        "replacement_pixel_sha256": target_pixels[1],
        "replacement_size": list(target_pixels[0]),
    }


class NativeSession:
    """One working copy and editor. The executor has no access to the fixture design."""

    def __init__(self, outdir):
        self.out = Path(outdir)
        self.live = self.context = self.temp = None
        self.current, self.submitted, self.sealed = None, False, False
        self.startup = []

    def __enter__(self):
        self.out.mkdir(parents=True, exist_ok=True)
        if (self.out / "events.jsonl").exists() or (self.out / "delivery.psd").exists():
            raise FileExistsError("Use a fresh directory for each execution")
        self._start_editor()
        return self

    def _start_editor(self):
        for attempt in (1, 2):
            self.temp = TemporaryDirectory(
                prefix="demo-photopea-", dir=self.out, ignore_cleanup_errors=True
            )
            directory = Path(self.temp.name) / "native"
            cache = os.getenv("PHOTOPEA_CACHE")
            self.context = editor(
                directory,
                init_profile=(lambda p: seed_cache(p, Path(cache))) if cache else None,
                boot=lambda session: boot(session, directory),
            )
            try:
                self.live = self.context.__enter__()
            except BaseException as exc:
                self.temp.cleanup()
                self.startup.append(
                    {"attempt": attempt, "ready": False, "error": f"{type(exc).__name__}: {exc}"}
                )
                if isinstance(exc, PhotopeaUnavailable):
                    self.startup[-1]["error_code"] = "editor_unavailable"
                write_json(self.out / "startup.json", self.startup)
                transient = isinstance(exc, TRANSPORT_ERRORS)
                if not transient or attempt == 2:
                    raise
            else:
                self.startup.append({"attempt": attempt, "ready": True})
                write_json(self.out / "startup.json", self.startup)
                return

    def __exit__(self, *args):
        try:
            return self.context.__exit__(*args)
        finally:
            self.temp.cleanup()

    def event(self, record):
        with (self.out / "events.jsonl").open("a", encoding="utf-8") as f:
            print(json.dumps(record, ensure_ascii=False), file=f)

    def _run(self, phase, operation, checkpoint=None):
        try:
            return operation()
        except TRANSPORT_ERRORS as exc:
            self.event(
                {
                    "op": "recover_transport",
                    "phase": phase,
                    "error": f"{type(exc).__name__}: {exc}",
                    "restore_sha256": digest(checkpoint) if checkpoint is not None else None,
                }
            )
            try:
                self.__exit__(None, None, None)
            except TRANSPORT_ERRORS:
                pass
            self._start_editor()
            if checkpoint is not None:
                self.live.load(checkpoint)
            return operation()

    def open(self, input_psd, replacement_png):
        if self.current is not None:
            raise RuntimeError("A document is already open")
        self.source = Path(input_psd).read_bytes()
        self.art = Path(replacement_png).read_bytes()

        def open_input():
            self.live.load(self.source)
            return observe(self.live, self.source, self.art), self.live.export("png")

        self.current, initial = self._run("open", open_input)
        self.checkpoint = self.source
        (self.out / "initial.png").write_bytes(initial)
        write_json(self.out / "observation.json", self.current)
        self.event(
            {
                "op": "open",
                "input_sha256": digest(self.source),
                "art_sha256": digest(self.art),
                "preview_sha256": digest((self.out / "initial.png").read_bytes()),
            }
        )
        return self.current

    def apply(self, action):
        if not self.current or self.sealed or self.submitted:
            raise RuntimeError("A live unsubmitted document is required")
        if action == {"op": "deliver"}:
            self.submitted = True
            self.event(action)
            return self.current
        if action.get("op") != "replace_source" or set(action) != {"op", "path"}:
            raise ValueError("Expected replace_source(path) or deliver")
        path = action["path"]
        if not isinstance(path, list) or not path or any(type(i) is not int or i < 0 for i in path):
            raise ValueError("Unknown layer path")
        row = next((r for r in self.current["layers"] if r["path"] == path), None)
        if not row or "embedded" not in row:
            raise ValueError("Select an observed embedded object")
        if row["child_size"] != self.current["replacement_size"]:
            raise ValueError(
                "This demonstration requires matching replacement and source dimensions"
            )
        before = self.current

        def edit():
            self.live.replace_source(path, self.art)
            raw = self.live.export("psd")
            return observe(self.live, raw, self.art), raw

        self.current, self.checkpoint = self._run("replace_source", edit, self.checkpoint)
        changes = [
            a["path"]
            for a, b in zip(before["layers"], self.current["layers"])
            if a.get("child_sha256") != b.get("child_sha256")
        ]
        self.event(
            {
                "op": "replace_source",
                "selected_path": path,
                "selected_name": row["name"],
                "checkpoint_sha256": digest(self.checkpoint),
                "changed_rendered_sources_at": changes,
                "observed_layers": self.current["layers"],
            }
        )
        return self.current

    def save_reopen(self, submitted=None):
        if not self.current or self.sealed:
            raise RuntimeError("A document must be open and unsealed")
        if submitted is not None and bool(submitted) != self.submitted:
            raise ValueError("Submission must originate from an explicit deliver decision")
        raw = self._run("save_psd", lambda: self.live.export("psd"), self.checkpoint)
        (self.out / "delivery.psd").write_bytes(raw)
        saved = self._run("render_saved", lambda: self.live.export("png"), raw)
        (self.out / "saved.png").write_bytes(saved)

        def reopen():
            self.live.send(
                "if(app.documents.length)app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);"
            )
            self.live.load((self.out / "delivery.psd").read_bytes())
            return self.live.export("png"), observe(self.live, raw, self.art)

        reopened, self.current = self._run("reopen", reopen)
        (self.out / "reopened.png").write_bytes(reopened)
        write_json(self.out / "reopened-observation.json", self.current)
        receipt = {
            "submitted": self.submitted,
            "reopened": True,
            "sha256": digest(raw),
            "input_sha256": digest(self.source),
            "replacement_sha256": digest(self.art),
            "saved_rgba_sha256": rgba(image_rgba(saved))[1],
            "reopened_rgba_sha256": rgba(image_rgba(reopened))[1],
        }
        write_json(self.out / "submission.json", receipt)
        self.event({"op": "save_reopen", **receipt})
        self.sealed = True
        return receipt


def assess(packdir, outdir):
    """Compare a registered starting file and the reopened, retained editable delivery."""
    pack, out = Path(packdir), Path(outdir)
    public = pack / "public"
    receipt = json.loads((out / "submission.json").read_bytes())
    original = (public / "start.psd").read_bytes()
    artwork = (public / "replacement.png").read_bytes()
    delivery = (out / "delivery.psd").read_bytes()
    if (receipt["input_sha256"], receipt["replacement_sha256"], receipt["sha256"]) != (
        digest(original),
        digest(artwork),
        digest(delivery),
    ):
        raise ValueError("Independent grade requires the registered input and unchanged output")
    design = json.loads((pack / "design.json").read_bytes())
    targets = {i["label"] for src in design["sources"] if src["target"] for i in src["instances"]}
    before, after = PSDImage.open(io.BytesIO(original)), PSDImage.open(io.BytesIO(delivery))
    initial, actual = rows(before), rows(after)
    art = image_rgba(artwork)
    pixel_ref = rgba(art)
    expected = image_rgba((public / "start.png").read_bytes())
    checks = {
        k: True
        for k in (
            "targets",
            "protection",
            "shared_sources",
            "editable",
            "render_saved",
            "render_reopened",
        )
    }
    issues = []

    def check(group, test, reason):
        if not test:
            checks[group] = False
            issues.append(reason)

    check(
        "editable",
        before.size == after.size and list(initial) == list(actual),
        "canvas_or_layer_order",
    )
    for name, orig in initial.items():
        other = actual.get(name, {})
        check(
            "editable",
            all(
                other.get(k) == orig[k]
                for k in ("kind", "box", "visible", "opacity", "mode", "parent")
            ),
            "layer_structure:" + name,
        )
        if name in targets:
            expected.paste(art, orig["box"][:2])
            check(
                "targets",
                other.get("child") == pixel_ref and other.get("pixels") == pixel_ref,
                "target:" + name,
            )
        else:
            check(
                "protection",
                all(other.get(k) == orig.get(k) for k in ("pixels", "child")),
                "protected_pixels:" + name,
            )
        if "editable_tree" in orig and (name not in targets or orig["child"] == pixel_ref):
            check(
                "protection",
                other.get("editable_tree") == orig["editable_tree"],
                "protected_editable_structure:" + name,
            )
    smart = [n for n, r in initial.items() if "source" in r]
    for ix, n in enumerate(smart):
        for m in smart[ix + 1 :]:
            a, b = actual.get(n, {}).get("source"), actual.get(m, {}).get("source")
            check(
                "shared_sources",
                bool(a and b) and (a == b) == (initial[n]["source"] == initial[m]["source"]),
                "sharing:" + n + " | " + m,
            )
    wanted_render = rgba(expected)
    for name, key in (("saved", "render_saved"), ("reopened", "render_reopened")):
        observed_render = rgba(image_rgba((out / (name + ".png")).read_bytes()))
        check(key, observed_render == wanted_render, "preview:" + name)
        check(
            key, observed_render[1] == receipt.get(name + "_rgba_sha256"), "receipt_preview:" + name
        )
    check("render_reopened", receipt.get("reopened") is True, "reopen_receipt")
    file_pass = all(checks.values())
    report = {
        "passed": file_pass and receipt["submitted"],
        "artifact_pass": file_pass,
        "submitted": receipt["submitted"],
        "checks": checks,
        "issues": issues,
        "sha256": receipt["sha256"],
        "target_layers": sorted(targets),
    }
    if not receipt["submitted"]:
        issues.append("not_submitted")
    write_json(out / "score.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pack", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--actions", type=Path, help="JSON list of public native actions")
    parser.add_argument("--assess", action="store_true")
    args = parser.parse_args()
    if args.actions:
        public = args.pack / "public"
        with NativeSession(args.out) as session:
            session.open(public / "start.psd", public / "replacement.png")
            for action in json.loads(args.actions.read_bytes()):
                session.apply(action)
            session.save_reopen()
    if args.assess:
        print(json.dumps(assess(args.pack, args.out)))
