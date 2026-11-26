"""Start a disposable Chromium session on the local machine."""
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.request import ProxyHandler, build_opener
import psutil
import websocket

def browser_path():
    override = os.environ.get("PHOTOPEA_BROWSER")
    if override:
        if Path(override).is_file():
            return override
        raise FileNotFoundError("PHOTOPEA_BROWSER does not name a browser executable")
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        if found := shutil.which(name):
            return found
    for name in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        if folder := os.environ.get(name):
            for suffix in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                if (file := Path(folder) / suffix).is_file():
                    return file
    raise FileNotFoundError("Install Chrome/Edge/Chromium or set PHOTOPEA_BROWSER")

class Page:
    def __init__(self, url):
        self.ws=websocket.create_connection(url,timeout=200,suppress_origin=True)
        self.seq=0

    def command(self,method,params=None):
        self.seq+=1
        self.ws.send(json.dumps({'id':self.seq,'method':method,'params':params or {}}))
        while True:
            msg=json.loads(self.ws.recv())
            if msg.get('id')!=self.seq:
                continue
            if 'error' in msg:
                raise RuntimeError(str(msg['error']))
            return msg['result']

    def evaluate(self,expression):
        result=self.command('Runtime.evaluate',{'expression':expression,'awaitPromise':True,'returnByValue':True})
        if 'exceptionDetails' in result:
            raise RuntimeError(result.get('result',{}).get('description',str(result['exceptionDetails'])))
        return result['result'].get('value')

    def viewport(self):
        shot=self.command('Page.captureScreenshot',{'format':'jpeg','quality':77,'fromSurface':True})
        return base64.b64decode(shot['data'],validate=True)


@contextmanager
def browser(run,url,*,disable_gpu=True,init_profile=None,browser_flags=()):
    profile=run/'browser-profile'
    temp=run/'browser-temp'
    profile.mkdir()
    if init_profile is not None:
        init_profile(profile)
    temp.mkdir()
    stream=(run/'browser.log').open('wb')
    render_flags = ['--disable-gpu'] if disable_gpu else ['--enable-unsafe-swiftshader','--force-color-profile=srgb']
    proc=subprocess.Popen([str(browser_path()),'--headless=new','--remote-debugging-port=0',*render_flags,*browser_flags,
        '--no-first-run','--no-default-browser-check','--disable-extensions','--disable-sync',
        '--disable-component-update','--disable-background-networking','--window-size=1440,1000',
        '--user-data-dir='+str(profile),'--disk-cache-dir='+str(profile/'http-cache'),url],
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),env={**{k:v for k,v in os.environ.items() if k not in {"DEEPSEEK_API_KEY","FUNG_MODEL_CONFIG"}},'TEMP':str(temp),'TMP':str(temp)},
        cwd=run,stdout=stream,stderr=stream)
    page=None
    try:
        begin=time.monotonic()
        while time.monotonic()-begin<90:
            if proc.poll() is not None:
                raise RuntimeError('Isolated browser exited')
            devtools=profile/'DevToolsActivePort'
            if devtools.is_file():
                port=int(devtools.read_text().splitlines()[0])
                targets=json.loads(build_opener(ProxyHandler({})).open(f'http://127.0.0.1:{port}/json/list',timeout=5).read())
                target=next((t for t in targets if t.get('type')=='page' and t.get('url')==url),None)
                if target:
                    page=Page(target['webSocketDebuggerUrl'])
                    while not page.evaluate('Boolean(window.propertyRun)') and time.monotonic()-begin<90:
                        time.sleep(.05)
                    if page.evaluate('Boolean(window.propertyRun)'):
                        yield page
                        return
                    break
            time.sleep(.1)
        raise TimeoutError('Property worker did not initialize')
    finally:
        if page:
            page.ws.close()
        if proc.poll() is None:
            try:
                parent=psutil.Process(proc.pid)
                children=parent.children(recursive=True)
                parent.terminate()
                for child in children:
                    try: child.terminate()
                    except psutil.NoSuchProcess: pass
                psutil.wait_procs([parent,*children],timeout=5)
            except psutil.NoSuchProcess:
                pass
            proc.wait(timeout=10)
        stream.close()


