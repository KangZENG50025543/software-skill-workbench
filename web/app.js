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
let selectedRecording;

function actionSummary(action) {
 if (!action || typeof action!=="object") return "Read model action";
 const location = action.sheet ? action.sheet+"!" : "";
 if (action.op==="write") return "Write "+location+Object.keys(action.cells||{}).join(", ");
 if (action.op==="copy_values") return "Copy "+location+action.source+" to "+action.dest;
 if (action.range) return (action.op||"Action")+" "+location+action.range;
 if (Array.isArray(action.path)) return action.op+" · layer "+action.path.join(".");
 return action.op||"Read model action";
}

function showActions(panel, value) {
 const result=value.result||{};
 const steps=value.action_log||result.action_log||
             (Array.isArray(result.actions)?result.actions.map(action=>({action})):[]);
 if (!steps.length) return;
 panel.append(escText("h3","Actions"));
 const list=document.createElement("ol");list.className="record-actions";
 for (const step of steps) {
  const item=document.createElement("li"), details=document.createElement("details");
  details.append(escText("summary",actionSummary(step.action)));
  details.append(escText("pre",JSON.stringify(step.action,null,2)));
  if (step.feedback) {
   details.append(escText("strong",step.feedback.ok===false?"Action rejected":"Tool feedback"));
   details.append(escText("pre",JSON.stringify(step.feedback,null,2)));
  }
  item.append(details);list.append(item);
 }
 panel.append(list);
}

function showOutput(panel, value) {
 const result=value.result;
 if (result?.instruction) panel.append(escText("p",result.instruction));
 const roll=document.createElement("p");roll.className="summary";
 const verdict=result?.strict_pass??result?.business_pass;
 const labels=[value.state,result?.submitted===true?"Submitted":result?.submitted===false?"Draft":null,
               result?.reopened===true?"Reopened":result?.reopened===false?"Reopen failed":null,
               verdict===true?"Task passed":verdict===false?"Task failed":null];
 for (const label of labels.filter(Boolean)) roll.append(escText("span",label));
 panel.append(roll);
 if (value.message) panel.append(escText("p",value.message));
 if (result?.native_error) panel.append(escText("p","Native file operation: "+result.native_error));
 if (result?.transport_error) panel.append(escText("p","Model request: "+result.transport_error));
 if (result?.assessment && verdict==null) panel.append(escText("p",result.assessment));
 for (const file of value.files) {
  const link=document.createElement("a");link.href=file.href;link.download=file.name;
  link.textContent=file.name;panel.append(link);
 }
 const preview=value.files.find(f=>f.name==="preview.png");
 if (preview) {
  const img=document.createElement("img");img.src=preview.href;
  img.alt="Rendered preview of the saved PSD";img.className="output-preview";panel.append(img);
 }
 if (value.workbook_preview) {
  const wrap=document.createElement("div");wrap.className="output-grid";
  wrap.append(escText("strong",value.workbook_preview.sheet+" · saved values"));
  const table=document.createElement("table");table.className="grid-preview";
  for (const row of value.workbook_preview.rows) {
   const tr=document.createElement("tr");
   for (const x of row) tr.append(escText("td",x));
   table.append(tr);
  }
  wrap.append(table);panel.append(wrap);
 }
 showActions(panel,value);
 const tests=result?.checks?.checks;
 if (tests && Object.keys(tests).length) {
  panel.append(escText("h3","Document checks"));
  const list=document.createElement("ul");list.className="validation-items";
  for (const [name,verdict] of Object.entries(tests)) {
   list.append(escText("li",name.replaceAll("_"," ")+" · "+(verdict===true?"passed":verdict===false?"failed":String(verdict))));
  }
  panel.append(list);
 }
 if (result) {
  const d=document.createElement("details");
  d.append(escText("summary","Validation receipt"),escText("pre",JSON.stringify(result,null,2)));
  panel.append(d);
 }
}

async function recording(name) {
 selectedRecording=name;
 for (const button of document.querySelectorAll("[data-recording]"))
  button.setAttribute("aria-pressed",String(button.dataset.recording===name));
 const panel=$("record-detail");panel.hidden=false;panel.replaceChildren(escText("p","Loading recording…"));
 try {
  const value=await api("/api/examples/"+name);
  if (selectedRecording!==name) return;
  panel.replaceChildren(escText("strong","Recorded "+(name==="calc"?"Calc":"Photopea")+" run · "+value.condition));
  showOutput(panel,value);
 } catch (err) {
  if (selectedRecording===name) panel.replaceChildren(escText("p",err.message));
 }
}

async function detail(id) {
 clearTimeout(timer);activeJob=id;
 const value=await api("/api/jobs/"+id);if(activeJob!==id)return;
 const panel=$("detail");panel.replaceChildren();
 panel.append(escText("strong","Live "+(value.app==="calc"?"LibreOffice Calc":"Photopea")+" · "+value.mode+" · "+value.condition));
 showOutput(panel,value);
 if (value.mode==="learn"&&value.state==="error") {
  const b=escText("button","Resume learning from checkpoint");b.className="quiet";b.id="resume-learning";
  b.onclick=async()=>{
   try {b.disabled=true;await post("/api/jobs",{retry:id});await refresh();await detail(id);}
   catch(e){$("run-status").textContent=e.message;b.disabled=false;}
  };
  panel.append(b);
 }
 if (["queued","running"].includes(value.state)) {
  $("run-status").textContent="Job "+id.slice(0,6)+" is "+value.state+".";
  timer=setTimeout(()=>refresh().then(()=>{if(activeJob===id)return detail(id);}).catch(e=>$("run-status").textContent=e.message),1800);
 } else {
  $("run-status").textContent="Job "+id.slice(0,6)+" · "+value.state+".";
 }
}
async function refresh(){const jobs=await api("/api/jobs");const list=$("runs");list.replaceChildren();if(!jobs.length)list.append(escText("p","Your new runs will appear here."));const val=$("learned").value;$("learned").replaceChildren(opt("","Packaged source and feedback"));for(const j of jobs){const b=escText("button",(j.app==="calc"?"LibreOffice Calc":"Photopea")+" · "+j.condition);b.className="item";b.append(escText("small",j.mode+" · "+j.state+" · "+j.id.slice(0,8)));b.onclick=()=>{clearTimeout(timer);detail(j.id);};list.append(b);if(j.mode==="learn"&&j.state==="finished")$("learned").append(opt(j.id,"Learning run "+j.id.slice(0,8)));}if([...$("learned").options].some(x=>x.value===val))$("learned").value=val;}
async function init(){
 [token,knowledge,evidence]=await Promise.all([api("/api/session").then(x=>x.token),api("/skill.json"),api("/evidence.json")]);
 document.querySelectorAll("[data-recording]").forEach(b=>b.onclick=()=>recording(b.dataset.recording));
 document.querySelectorAll("input[name=app]").forEach(x=>x.onchange=setApp);$("input-mode").onchange=setMode;
 $("setup-toggle").onclick=()=>{$("setup").hidden=!$("setup").hidden;$("setup-toggle").setAttribute("aria-expanded",String(!$("setup").hidden));};
 $("task").onsubmit=e=>{e.preventDefault();launch("run");};$("learn").onclick=()=>launch("learn");
 document.querySelectorAll("[data-version]").forEach(b=>b.onclick=()=>{version=b.dataset.version;showKnowledge();});
 $("refresh").onclick=()=>refresh().then(()=>activeJob&&detail(activeJob));setApp();await refresh();
}init().catch(e=>$("run-status").textContent=e.message);
