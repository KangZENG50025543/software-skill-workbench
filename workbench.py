"""Local review workbench for editable PSD and XLSX jobs."""
import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "web"
ARMS = {"none", "raw", "initial", "updated"}
APP_EXT = {"photopea": ".psd", "calc": ".xlsx"}
ARTIFACT_NAMES = {"delivery.psd", "working.xlsx", "submitted.xlsx", "result.json", "preview.png", "v1.json", "v2.json", "v1.md", "v2.md", "diff.json", "feedback.json"}
RECORDED_FILES = {
    "photopea": ("delivery.psd", "preview.png", "receipt.json"),
    "calc": ("submitted.xlsx", "receipt.json"),
}

gate = threading.Lock()
retry_lock = threading.Lock()

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)

def safe_output(folder):
    result = folder / "out"
    return [p for p in result.glob("*") if p.is_file() and p.name in ARTIFACT_NAMES]

def calc_action_log(folder):
    """Read completed per-turn commands and feedback while a local job is running."""
    rows = []
    for path in sorted(folder.glob("turn-*/action.json")):
        try:
            entry = read_json(path)
        except (FileNotFoundError, json.JSONDecodeError):
            # The adapter may still be writing the current turn.
            continue
        rows.append({"action": entry.get("action"), "feedback": entry.get("feedback")})
    return rows


def process_job(job, spec, uploads, learned):
    with gate:
        status = {"id": job.name, "app": spec["app"], "mode": spec["mode"], "condition": spec["condition"], "state": "running"}
        save_json(job / "status.json", status)
        app = ROOT / spec["app"]
        target = job / "out"
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        tmp = job / "temp"
        tmp.mkdir(exist_ok=True)
        env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
        if spec["mode"] == "learn":
            cmd = [sys.executable, "-B", str(app / "learn.py"), "--output", str(target)]
        else:
            cmd = [sys.executable, "-B", str(app / "run.py"), "--condition", spec["condition"], "--output", str(target)]
            if spec["input"]:
                cmd.extend(["--input",str(uploads / spec["input"]), "--instruction", spec["instruction"]])
                if spec["app"] == "photopea":
                    cmd.extend(["--replacement", str(uploads / spec["replacement"])])
            else:
                cmd.append("--example")
                if spec["app"] == "photopea":
                    cmd.append(spec["example"])
            if learned is not None:
                cmd.extend(["--knowledge", str(learned)])
        try:
            with (job / "run.log").open("w", encoding="utf-8") as log:
                done = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=2400)
            status["exit_code"] = done.returncode
            status["state"] = "finished" if done.returncode == 0 else "error"
            if done.returncode:
                lines = (job / "run.log").read_text(encoding="utf-8",errors="replace").splitlines()
                status["message"] = (lines[-1] if lines else "Adapter exited before producing an artifact.")[:500]
        except (OSError, subprocess.TimeoutExpired) as exc:
            status.update(state="error", message=type(exc).__name__)
        save_json(job / "status.json", status)

def workbook_preview(path):
    from openpyxl import load_workbook
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = book.worksheets[0]
        rows = list(sheet.iter_rows(max_row=10, max_col=6, values_only=True))
        while rows and all(v is None for v in rows[-1]):
            rows.pop()
        width = max((i for row in rows for i,v in enumerate(row,1) if v is not None), default=0)
        return {"sheet": sheet.title, "rows": [["" if v is None else str(v)[:150] for v in row[:width]] for row in rows]}
    finally:
        book.close()


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, data, mime, code=200, filename=None):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        if filename:
            self.send_header("Content-Disposition", 'attachment; filename="'+filename+'"')
        self.end_headers()
        self.wfile.write(data)

    def data(self, value, code=200):
        self.send_bytes(json.dumps(value,ensure_ascii=False).encode(), "application/json; charset=utf-8", code)

    def recorded_example(self, app, filename):
        directory = ROOT / "examples" / app
        if filename:
            if filename not in RECORDED_FILES[app] or not (directory / filename).is_file():
                return self.data({"error": "Unknown recorded output"}, 404)
            path = directory / filename
            return self.send_bytes(path.read_bytes(), mimetypes.guess_type(filename)[0]
                                   or "application/octet-stream", filename=filename)

        receipt = directory / "receipt.json"
        if not receipt.is_file():
            return self.data({"error": "Recorded example is unavailable"}, 404)
        result = read_json(receipt)
        files = [{"name": name, "href": f"/api/examples/{app}/{name}"}
                 for name in RECORDED_FILES[app] if (directory / name).is_file()]
        record = {"app": app, "condition": result["condition"], "result": result, "files": files}
        if app == "calc" and (directory / "submitted.xlsx").is_file():
            record["workbook_preview"] = workbook_preview(directory / "submitted.xlsx")
        return self.data(record)

    def do_GET(self):
        path = urlsplit(self.path).path
        if self.headers.get("Host") != self.server.address:
            return self.data({"error":"Invalid local host"},403)
        if path == "/api/session":
            return self.data({"token": self.server.token})
        example = re.fullmatch(r"/api/examples/(photopea|calc)(?:/([a-z0-9.]+))?", path)
        if example:
            return self.recorded_example(*example.groups())
        if path == "/api/jobs":
            jobs = []
            for d in sorted(self.server.jobs.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True):
                if (d / "status.json").is_file():
                    jobs.append(read_json(d / "status.json"))
            return self.data(jobs)
        m = re.fullmatch(r"/api/jobs/([a-f0-9]{20})(?:/([a-z0-9.]+))?",path)
        if m:
            job = self.server.jobs / m[1]
            if not (job / "status.json").exists():
                return self.data({"error":"Unknown run"},404)
            paths = safe_output(job)
            if m[2]:
                file = next((p for p in paths if p.name == m[2]), None)
                if file is None:
                    return self.data({"error":"Missing output"},404)
                return self.send_bytes(file.read_bytes(),mimetypes.guess_type(file.name)[0] or "application/octet-stream",filename=file.name)
            obj=read_json(job / "status.json")
            if obj["app"] == "calc":
                obj["action_log"] = calc_action_log(job / "out")
            obj["files"]=[{"name":p.name,"bytes":p.stat().st_size,"href":path+"/"+p.name} for p in paths]
            if obj["state"] in ("finished","error") and (job/"out/result.json").is_file():
                obj["result"]=read_json(job/"out/result.json")
                if obj["app"] == "calc" and any(p.name == "submitted.xlsx" for p in paths):
                    obj["workbook_preview"] = workbook_preview(job/"out/submitted.xlsx")
            return self.data(obj)
        static = {"/": "index.html", "/app.js":"app.js", "/style.css":"style.css","/evidence.json":"evidence.json",
                  "/neural.png":"neural.png","/preview.png":"preview.png","/skill.json":"skill.json"}
        file = STATIC / static[path] if path in static else None
        if file and file.is_file():
            return self.send_bytes(file.read_bytes(),mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.data({"error":"Not found"},404)

    def do_POST(self):
        if self.headers.get("Host") != self.server.address or self.headers.get("X-Workbench-Token") != self.server.token:
            return self.data({"error":"Reload the local workbench and try again."},403)
        path=urlsplit(self.path).path
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0 < size <= (128*1024*1024 if path.startswith("/api/upload/") else 65536):
                raise ValueError("Input size is outside the supported range.")
            if path.startswith("/api/upload/"):
                ext=path.removeprefix("/api/upload/")
                magic={"psd":b"8BPS","xlsx":b"PK","png":b"\x89PNG\r\n\x1a\n"}
                if ext not in magic:
                    raise ValueError("Unsupported file type")
                data=self.rfile.read(size)
                if len(data)!=size or not data.startswith(magic[ext]):
                    raise ValueError("File content does not match the selected type")
                key=hashlib.sha256(data).hexdigest()+"."+ext
                (self.server.uploads/key).write_bytes(data)
                return self.data({"key":key})
            if path != "/api/jobs":
                return self.data({"error":"Unknown endpoint"},404)
            body=json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError("Expected a job specification")
            if "retry" in body:
                job_id=body["retry"]
                if not isinstance(job_id,str) or not re.fullmatch("[0-9a-f]{20}",job_id):
                    raise ValueError("Invalid learning run")
                job=self.server.jobs/job_id
                with retry_lock:
                    status=read_json(job/"status.json")
                    if status["mode"]!="learn" or status["state"]!="error":
                        raise ValueError("Only a stopped learning session can resume")
                    spec=read_json(job/"input.json")
                    save_json(job/"status.json",dict(id=job_id,app=spec["app"],condition=spec["condition"],mode="learn",state="queued"))
                    threading.Thread(target=process_job,args=(job,spec,self.server.uploads,None),daemon=True).start()
                return self.data({"id":job_id},202)
            app=body.get("app"); mode=body.get("mode","run")
            if app not in APP_EXT or body.get("condition") not in ARMS or mode not in ("run","learn"):
                raise ValueError("Unknown application, operation or experience condition")
            if mode=="learn" and app!="photopea":
                raise ValueError("Interactive learning uses the Photopea source package")
            def attachment(key,extension):
                value=body.get(key)
                if value and not (isinstance(value,str) and re.fullmatch("[0-9a-f]{64}"+re.escape(extension),value)
                                  and (self.server.uploads/value).is_file()):
                    raise ValueError("Missing uploaded "+key)
                return value
            src=attachment("input",APP_EXT[app]);replacement=attachment("replacement",".png")
            instruction=body.get("instruction","")
            if not isinstance(instruction,str) or (src and not instruction.strip()) or (src and app=="photopea" and not replacement):
                raise ValueError("Custom runs require an instruction and Photopea also requires replacement PNG artwork")
            example=body.get("example","transfer")
            if example not in ("transfer","current"):
                raise ValueError("Unknown example")
            learned=None; key=body.get("knowledge")
            if key:
                if app!="photopea" or not isinstance(key,str) or not re.fullmatch("[0-9a-f]{20}",key):
                    raise ValueError("Unknown learning session")
                prior=self.server.jobs/key; state=read_json(prior/"status.json")
                if state["mode"]!="learn" or state["state"]!="finished":
                    raise ValueError("Learning session is incomplete")
                learned=prior/"out"
            spec=dict(app=app, condition=body["condition"],mode=mode,input=src,replacement=replacement,instruction=instruction,example=example,knowledge=key)
            job=self.server.jobs/secrets.token_hex(10);job.mkdir()
            save_json(job/"input.json",spec)
            save_json(job/"status.json",dict(id=job.name,app=app,condition=spec["condition"],mode=mode,state="queued"))
            threading.Thread(target=process_job,args=(job,spec,self.server.uploads,learned),daemon=True).start()
            self.data({"id":job.name},202)
        except (KeyError,FileNotFoundError,ValueError,TypeError):
            self.data({"error":"Check the input file, instruction, application and learning session."},400)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=8849)
    parser.add_argument("--workspace",type=Path,default=ROOT/"workspace")
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    server=ThreadingHTTPServer(("127.0.0.1",args.port), Handler)
    server.address="127.0.0.1:"+str(server.server_port)
    server.jobs=args.workspace.resolve()/"jobs";server.uploads=args.workspace.resolve()/"uploads"
    for path in (server.jobs,server.uploads):path.mkdir(exist_ok=True,parents=True)
    server.token=secrets.token_urlsafe(32)
    url="http://"+server.address+"/"
    print(url,flush=True)
    if not args.no_browser:webbrowser.open(url)
    server.serve_forever()

if __name__=="__main__":
    main()
