"""Boot the official Photopea iframe and surface its actual navigation failure."""

import json
import re
import shutil
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from browser import Page
from websocket import WebSocketException


class PhotopeaUnavailable(ConnectionError):
    """The editor never became available; no task action has run in this instance."""


def seed_cache(profile, seed):
    # Copy only browser-managed caches from this project's material-building browser.
    for name in ("http-cache/Default/Cache", "Default/Service Worker"):
        source = seed / name
        if source.is_dir():
            shutil.copytree(source, profile / name, dirs_exist_ok=True)


def navigation_error(directory):
    port = (Path(directory) / "browser-profile/DevToolsActivePort").read_text().splitlines()[0]
    local = build_opener(ProxyHandler({}))
    with local.open(f"http://127.0.0.1:{int(port)}/json/list", timeout=1) as reply:
        targets = json.load(reply)
    for entry in targets:
        if entry["type"] != "iframe" or not entry["url"].startswith("https://www.photopea.com/"):
            continue
        frame = Page(entry["webSocketDebuggerUrl"])
        try:
            frame.ws.settimeout(1)
            doc = frame.command("Page.getFrameTree")["frameTree"]["frame"]
            if doc.get("url") == "chrome-error://chromewebdata/":
                reason = frame.evaluate(
                    "document.documentElement.textContent.match(/ERR_[A-Z_]+/)?.[0] || ''"
                )
                return (
                    reason
                    if re.fullmatch("ERR_[A-Z_]+", reason or "")
                    else "browser_navigation_error"
                )
        finally:
            frame.ws.close()
    return None


def boot(session, directory, timeout=35):
    session.page.evaluate(
        "window.demoReady=false;window.propertyRun.boot().then(()=>window.demoReady=true).catch(e=>window.demoReady=String(e));void 0"
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = session.page.evaluate("window.demoReady")
        if state is True:
            return
        if isinstance(state, str):
            raise PhotopeaUnavailable("Photopea startup: " + state)
        try:
            error = navigation_error(directory)
        except (KeyError, OSError, ValueError, RuntimeError, URLError, WebSocketException):
            error = None  # A target can disappear while being attached during navigation.
        if error:
            raise PhotopeaUnavailable(f"www.photopea.com: {error}")
        time.sleep(0.5)
    raise PhotopeaUnavailable(f"www.photopea.com: no ready signal within {timeout}s")
