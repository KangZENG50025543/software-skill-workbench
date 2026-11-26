const $=id=>document.getElementById(id);
let token, knowledge, evidence, activeJob, timer, version="initial";
const escText=(tag,txt)=>{const el=document.createElement(tag);el.textContent=txt;return el;};
const opt=(value,text)=>new Option(text,value);
const app=()=>document.querySelector("input[name=app]:checked").value;
async function api(url,init={}){const response=await fetch(url,init);const body=await response.json();if(!response.ok)throw Error(body.error||response.statusText);return body;}
function post(url,body){return api(url,{method:"POST",headers:{"Content-Type":"application/json","X-Workbench-Token":token},body:JSON.stringify(body)});}
async function upload(file,ext){if(!file)throw Error("Choose the required file.");return (await api("/api/upload/"+ext,{method:"POST",headers:{"X-Workbench-Token":token},body:file})).key;}
function setApp(){
 const ps=app()==="photopea";
 $("input-mode").replaceChildren(...(ps?[opt("transfer","Media collection proof"),opt("current","Neural atlas proof")]:[opt("transfer","Bundled workbook")]),opt("custom","Use my own file…"));
 $("source").accept=ps?".psd":".xlsx";$("replacement-label").hidden=!ps;$("knowledge-choice").hidden=!ps;$("learn").hidden=!ps;
 $("run-button").firstChild.textContent=ps?"Run in Photopea ":"Run in Calc ";
 $("run-status").textContent="";setMode();showKnowledge();
}
function setMode(){
 const mode=$("input-mode").value;const ps=app()==="photopea";const custom=mode==="custom";
 $("input-files").hidden=!custom;
 const rec=(evidence[app()]||{})[mode];
 $("preview-title").textContent=custom?"Custom input":(rec?.title||"Workbook");
 $("preview-kind").textContent=custom?"Local file":(ps?"Source PSD":"Source XLSX");
 const box=$("sheet");box.replaceChildren();
 if(custom){box.append(escText("p",ps?"Choose a PSD and its replacement artwork.":"Choose an editable workbook."));}
 else if(rec?.image){const img=document.createElement("img");img.src=rec.image;img.alt=rec.title;box.append(img);}
 else if(rec?.rows?.length){const table=document.createElement("table");table.className="grid-preview";for(const row of rec.rows){const tr=document.createElement("tr");for(const col of row){tr.append(escText("td",col==null?"":String(col)));}table.append(tr);}box.append(table);}
 else {box.append(escText("p","Open the bundled workbook in LibreOffice Calc."));}
 $("preview-caption").textContent=custom?"Your instruction and file are used for this run.":(rec?.instruction||"The bundled example includes its original task instruction.");
}
function showKnowledge(){
 $("experience-desc").textContent=app()==="photopea"?"Recorded Photopea source lesson and its revision after editorial feedback.":"Recorded workbook experience supplied to the model under each condition.";
 const txt=knowledge?.[app()]?.[version];$("knowledge-text").textContent=typeof txt==="string"?txt:JSON.stringify(txt||{},null,2);
 for(const b of document.querySelectorAll("[data-version]"))b.setAttribute("aria-pressed",String(b.dataset.version===version));
}
async function launch(mode){
 try{
 $("run-button").disabled=true;$("learn").disabled=true;
 const ps=app()==="photopea", custom=mode==="run"&&$("input-mode").value==="custom";
 const spec={app:app(),mode,condition:$("condition").value,example:custom?"transfer":$("input-mode").value,instruction:custom?$("instruction").value:""};
 if(mode==="learn")spec.example="transfer";
 if(custom){if(!spec.instruction.trim())throw Error("Enter the task instruction.");spec.input=await upload($("source").files[0],ps?"psd":"xlsx");if(ps)spec.replacement=await upload($("replacement").files[0],"png");}
 if(ps&&mode==="run")spec.knowledge=$("learned").value;
 $("run-status").textContent="Starting local job…";const job=await post("/api/jobs",spec);activeJob=job.id;
 await refresh();await detail(job.id);$("history").scrollIntoView({behavior:"smooth"});
 }catch(e){$("run-status").textContent=e.message;}finally{$("run-button").disabled=false;$("learn").disabled=false;}
}
async function detail(id){
 clearTimeout(timer);activeJob=id;const v=await api("/api/jobs/"+id);if(activeJob!==id)return;const panel=$("detail");panel.replaceChildren();
 panel.append(escText("strong",(v.app==="calc"?"LibreOffice Calc":"Photopea")+" · "+v.mode+" · "+v.condition));
 const roll=document.createElement("p");roll.className="summary";
 const verdict=v.result?.strict_pass??v.result?.business_pass;
 for(const lbl of [v.state,v.result?.submitted===true?"Submitted":v.result?.submitted===false?"Draft":null,v.result?.reopened===true?"Reopened":null,verdict===true?"Task passed":verdict===false?"Task failed":null].filter(Boolean))roll.append(escText("span",lbl));
 panel.append(roll);if(v.message)panel.append(escText("p",v.message));
 if(v.mode==="learn"&&v.state==="error"){const b=escText("button","Resume learning from checkpoint");b.className="quiet";b.id="resume-learning";b.onclick=async()=>{try{b.disabled=true;await post("/api/jobs",{retry:id});await refresh();await detail(id);}catch(e){$("run-status").textContent=e.message;b.disabled=false;}};panel.append(b);}
 for(const f of v.files){const a=document.createElement("a");a.href=f.href;a.download=f.name;a.textContent=f.name;panel.append(a);}
 const preview=v.files.find(f=>f.name==="preview.png");
 if(preview){const img=document.createElement("img");img.src=preview.href;img.alt="Rendered preview of the saved PSD";img.className="output-preview";panel.append(img);}
 if(v.workbook_preview){const wrap=document.createElement("div");wrap.className="output-grid";wrap.append(escText("strong",v.workbook_preview.sheet+" · saved values"));const table=document.createElement("table");table.className="grid-preview";for(const row of v.workbook_preview.rows){const tr=document.createElement("tr");for(const value of row)tr.append(escText("td",value));table.append(tr);}wrap.append(table);panel.append(wrap);}
 if(v.result){const d=document.createElement("details");const summary=escText("summary","Validation and actions");d.append(summary,escText("pre",JSON.stringify(v.result,null,2)));panel.append(d);}
 if(["queued","running"].includes(v.state)){$("run-status").textContent="Job "+v.id.slice(0,6)+" is "+v.state+".";clearTimeout(timer);timer=setTimeout(()=>refresh().then(()=>detail(id)).catch(e=>$("run-status").textContent=e.message),1800);}else{$("run-status").textContent="Job "+id.slice(0,6)+" · "+v.state+".";}
}
async function refresh(){const jobs=await api("/api/jobs");const list=$("runs");list.replaceChildren();if(!jobs.length)list.append(escText("p","Your new runs will appear here."));const val=$("learned").value;$("learned").replaceChildren(opt("","Packaged source and feedback"));for(const j of jobs){const b=escText("button",(j.app==="calc"?"LibreOffice Calc":"Photopea")+" · "+j.condition);b.className="item";b.append(escText("small",j.mode+" · "+j.state+" · "+j.id.slice(0,8)));b.onclick=()=>{clearTimeout(timer);detail(j.id);};list.append(b);if(j.mode==="learn"&&j.state==="finished")$("learned").append(opt(j.id,"Learning run "+j.id.slice(0,8)));}if([...$("learned").options].some(x=>x.value===val))$("learned").value=val;}
async function init(){
 [token,knowledge,evidence]=await Promise.all([api("/api/session").then(x=>x.token),api("/skill.json"),api("/evidence.json")]);
 document.querySelectorAll("input[name=app]").forEach(x=>x.onchange=setApp);$("input-mode").onchange=setMode;
 $("setup-toggle").onclick=()=>{$("setup").hidden=!$("setup").hidden;$("setup-toggle").setAttribute("aria-expanded",String(!$("setup").hidden));};
 $("task").onsubmit=e=>{e.preventDefault();launch("run");};$("learn").onclick=()=>launch("learn");
 document.querySelectorAll("[data-version]").forEach(b=>b.onclick=()=>{version=b.dataset.version;showKnowledge();});
 $("refresh").onclick=()=>refresh().then(()=>activeJob&&detail(activeJob));setApp();await refresh();
}init().catch(e=>$("run-status").textContent=e.message);
