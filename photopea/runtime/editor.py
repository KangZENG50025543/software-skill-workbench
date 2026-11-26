"""An isolated Photopea session, exposing only registered public bytes and native document actions."""
import base64
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import threading
import time

ROOT = Path(__file__).resolve().parent
from browser import browser

HTML="""<meta charset=utf-8><script type=module>
import {PhotopeaChannel} from '/channel';
const ch=new PhotopeaChannel({softTimeoutMs:90000});
window.addEventListener('message',e=>ch.handleMessage(e));
window.propertyRun={boot:async()=>{
 const f=document.createElement('iframe');document.body.replaceChildren(f);
 const ready=ch.beginSession({source:f.contentWindow}); f.src='https://www.photopea.com/#'+encodeURIComponent(JSON.stringify({environment:{lang:'en',intro:false}}));await ready;
},send:async(code,input,output)=>{
 const msg=input?await (await fetch('/blob/'+input)).arrayBuffer():"try{"+code+"}catch(e){app.echoToOE('ERR:'+String(e));}";
 const rr=await ch.send(msg,{label:input?'open bytes':'document operation'});
 for(const x of rr) if(typeof x==='string'&&x.startsWith('ERR:')) throw Error(x);
 if(output){let a=rr.find(x=>x instanceof ArrayBuffer);if(!a)throw Error('No native export');let r=await fetch('/blob/'+output,{method:'POST',body:a});if(!r.ok)throw Error('Failed to retain native export');}
 return rr.filter(x=>typeof x==='string');}};
</script><body></body>"""


@contextmanager
def editor(directory,*,init_profile=None,browser_flags=(),boot=None):
    directory.mkdir(parents=True,exist_ok=True)
    data={}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path=="/": t,b="text/html",HTML.encode()
            elif self.path=="/channel": t,b="text/javascript",(ROOT/"photopea_channel.mjs").read_bytes()
            elif self.path.startswith("/blob/") and self.path[6:] in data: t,b="application/octet-stream",data[self.path[6:]]
            else: self.send_error(404);return
            self.send_response(200);self.send_header("Content-Type",t);self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
        def do_POST(self):
            if not self.path.startswith("/blob/"):self.send_error(404);return
            data[self.path[6:]]=self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200);self.end_headers()
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
    try:
        with browser(directory,"http://127.0.0.1:%d/"%server.server_port,disable_gpu=False,
                     init_profile=init_profile,browser_flags=browser_flags) as page:
            session=Editor(page,data)
            if boot is None: session.boot()
            else: boot(session)
            yield session
    finally: server.shutdown();server.server_close();worker.join()


class Editor:
    def __init__(self,page,data):self.page,self.data=page,data
    def boot(self):self.page.evaluate("window.propertyRun.boot()")
    def send(self,code="",inp=None,out=None):
        return self.page.evaluate("window.propertyRun.send("+",".join(json.dumps(a) for a in (code,inp,out))+")")
    def load(self,raw):
        self.data['input']=raw;self.send(inp='input')
    def export(self,fmt):
        self.send("app.activeDocument.saveToOE("+json.dumps(fmt)+");",out="output");return self.data["output"]
    def snapshot(self):
        result=self.send("""var d=app.activeDocument;
        function scan(ls,path){var arr=[];for(var i=0;i<ls.length;i++){
         var l=ls[i], p=path.concat([i]), x={path:p,name:l.name,visible:l.visible,kind:String(l.kind)};
         try{x.smart=l.kind===LayerKind.SMARTOBJECT;}catch(e){}
         if(l.typename==='LayerSet')x.layers=scan(l.layers,p); arr.push(x);}return arr;}
        app.echoToOE(JSON.stringify({docs:app.documents.length,width:Number(d.width),height:Number(d.height),layers:scan(d.layers,[])}));""")
        return json.loads(result[-1])
    def select(self,path):
        if not path or any(type(x) is not int or x<0 for x in path):raise ValueError("Use a visible layer path")
        return "var d=app.activeDocument,l=d;var ix="+json.dumps(path)+";for(var i=0;i<ix.length;i++)l=l.layers[ix[i]];d.activeLayer=l;"
    def replace_source(self,path,replacement):
        self.send(self.select(path)+"if(l.kind!==LayerKind.SMARTOBJECT)throw Error('Select a smart layer');executeAction(stringIDToTypeID('placedLayerEditContents'));")
        if self.snapshot()['docs']!=2:raise ValueError("Selected layer did not open an editable child")
        self.load(replacement)
        self.send("var src=app.activeDocument,child=app.documents[1];src.activeLayer.duplicate(child,ElementPlacement.PLACEATBEGINNING);src.close(SaveOptions.DONOTSAVECHANGES);app.activeDocument=child;")
        if self.snapshot()['docs']!=2:raise ValueError("Replacement did not return to embedded source")
        self.send("app.activeDocument.save();")
        self.send("app.activeDocument.close(SaveOptions.DONOTSAVECHANGES);")
        if self.snapshot()['docs']!=1:raise ValueError("Expected to return to the parent")
