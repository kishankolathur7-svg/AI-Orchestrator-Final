'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
home:'<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
chat:'<path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H4l1.5-4A7.5 7.5 0 1 1 20 11.5z"/>',
team:'<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2m2-16a3 3 0 0 1 0 6m1 4a5 5 0 0 1 3 4v2"/>',
folder:'<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v10H3z"/>',
tasks:'<rect x="4" y="4" width="16" height="16" rx="2"/><path d="m7 11 2 2 4-4m2 2h2m-9 6h9"/>',
book:'<path d="M12 5v16m0-16C8 2 5 3 3 4v15c3-1 6-1 9 2 3-3 6-3 9-2V4c-2-1-5-2-9 1z"/>',
meeting:'<path d="M3 16V5h18v11H3zm5 4h8m-4-4v4"/><circle cx="12" cy="9" r="2"/><path d="M8 14a4 4 0 0 1 8 0"/>',
review:'<path d="M12 3 4 6v6c0 4 3 7 8 9 5-2 8-5 8-9V6zm-4 9 3 3 5-6"/>',
settings:'<circle cx="12" cy="12" r="3"/><path d="M10 3h4l1 3 3 1 3 3-2 2v2l2 2-3 3-3 1-1 1h-4l-1-2-3-1-3-3 2-2v-2L3 9l3-3 3-1z"/>',
plus:'<path d="M12 5v14M5 12h14"/>',
arrow:'<path d="m9 5 7 7-7 7"/>',
chip:'<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 3v3m6-3v3M9 18v3m6-3v3M3 9h3m-3 6h3m12-6h3m-3 6h3"/><rect x="10" y="10" width="4" height="4"/>',
code:'<path d="m8 6-6 6 6 6m8-12 6 6-6 6m-2-16-4 20"/>',
clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l4 2"/>',
file:'<path d="M6 3h9l4 4v14H6zM15 3v5h4M9 13h7m-7 4h7"/>',
download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
mic:'<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2m-7 9v3m-4 0h8"/>',
speaker:'<path d="M3 9h4l5-4v14l-5-4H3zM15 9a4 4 0 0 1 0 6m3-9a8 8 0 0 1 0 12"/>',
check:'<path d="m5 12 4 4L19 6"/>',activity:'<path d="M3 12h4l3-7 4 14 3-7h4"/>'
};
const ico=n=>'<svg class="ico" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">'+(paths[n]||paths.file)+'</svg>';
const navs=[['Home',[['home','Overview','home'],['chat','Conversations','chat'],['team','My team','team'],['study','Study room','book']]],['Work',[['projects','Projects','folder'],['studio','Engineering studio','code'],['tasks','Task board','tasks'],['notes','Knowledge','book'],['meetings','Meetings','meeting'],['review','Review queue','review']]],['System',[['providers','AI infrastructure','chip'],['governance','Governance','review'],['activity','Activity log','activity']]]];
let selectedRun='',activeRun=null,lastRunRender='',lastRunElement=null,importFiles=[],recorder=null,recordTimer=null,recordStream=null,transcribing=false;
let state=null,token='',page='home',agent='professor',project='',openProject='',chatMessage='',chatNotes=false,chatFile='',chatHistory=[],timer,loading=false;
const ag=id=>state.agents.find(a=>a.id===id)||state.agents[0];
const pr=id=>state.projects.find(p=>p.id===id);
const avatar=(a,size='')=>'<span class="avatar '+size+'" style="--avatar:'+esc(a.color)+'">'+esc(a.initials)+'</span>';
const status=s=>'<span class="status '+esc(s)+'">'+esc(s.replace('_',' '))+'</span>';
const date=s=>{try{return new Date(s).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})}catch{return s}};
const heading=(title,sub,button='')=>'<div class="page-heading"><div><h1>'+esc(title)+'</h1><p>'+esc(sub)+'</p></div>'+button+'</div>';
const btn=(label,action,icon='plus',type='primary',attr='')=>'<button class="'+type+'" data-action="'+action+'" '+attr+'>'+ico(icon)+esc(label)+'</button>';
const empty=(icon,title,copy,button='')=>'<div class="empty-center">'+ico(icon)+'<h2>'+esc(title)+'</h2><p>'+esc(copy)+'</p>'+button+'</div>';
const taskOwner=t=>ag(t.owner).name;
const projName=p=>pr(p)?.name||'Personal';
const localDate=()=>{const d=new Date();return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const opts=(items,chosen)=>items.map(([v,t])=>'<option value="'+esc(v)+'" '+(v===chosen?'selected':'')+'>'+esc(t)+'</option>').join('');
const projectOpts=(chosen='',personal=true)=>opts([...(personal?[['','Personal workspace']]:[]),...state.projects.map(p=>[p.id,p.name])],chosen);
const agentOpts=(chosen='coordinator')=>opts(state.agents.map(a=>[a.id,a.name]),chosen);
const lightThemes=[
 {id:"aurora",name:"Aurora",description:"Ice blue and soft lavender",colors:["#e4edff","#e9e4ff","#f6f8fd"]},
 {id:"mint",name:"Mint studio",description:"Fresh mint and cool jade",colors:["#d9f2e6","#d9efed","#f5faf7"]},
 {id:"sand",name:"Sunlit paper",description:"Warm cream and muted terracotta",colors:["#f8e6d9","#faeedb","#fffbf5"]}
];
let appearanceId="aurora";
function loadAppearance(){try{const v=localStorage.getItem("nexus-appearance");if(lightThemes.some(t=>t.id===v))appearanceId=v}catch{}}
function setAppearance(id){if(!lightThemes.some(t=>t.id===id))return;appearanceId=id;document.body.dataset.appearance=id;try{localStorage.setItem("nexus-appearance",id)}catch{}}
function appearanceModal(){modal("Appearance","Choose a light theme for this browser.",'<div class="theme-options">'+lightThemes.map(t=>'<button class="theme-option '+(appearanceId===t.id?'selected':'')+'" data-action="appearance-set" data-id="'+esc(t.id)+'" aria-pressed="'+String(appearanceId===t.id)+'"><span class="theme-sample">'+t.colors.map(c=>'<i style="background:'+c+'"></i>').join('')+'</span><strong>'+esc(t.name)+'</strong><small>'+esc(t.description)+'</small>'+(appearanceId===t.id?'<span class="theme-selected">Selected</span>':'')+'</button>').join('')+'</div>')}
function commandEntries(){
 return [...navs.flatMap(([g,items])=>items.map(([id,name,icon])=>({type:"page",id,name,meta:g,icon}))),{type:"page",id:"settings",name:"Settings",meta:"System",icon:"settings"},
 ...state.projects.map(p=>({type:"project",id:p.id,name:p.name,meta:"Project",icon:"folder"})),
 ...state.runs.map(r=>({type:"run",id:r.id,name:r.goal,meta:"Engineering run · "+r.status,icon:"code"}))];
}
function commandResults(query){
 const q=String(query||"").trim().toLowerCase().split(/\s+/).filter(Boolean),rows=commandEntries().filter(x=>q.every(w=>(x.name+" "+x.meta).toLowerCase().includes(w))).slice(0,16);
 return rows.length?rows.map(x=>'<button class="command-row" data-action="command-go" data-kind="'+esc(x.type)+'" data-id="'+esc(x.id)+'">'+ico(x.icon)+'<span><strong>'+esc(x.name)+'</strong><small>'+esc(x.meta)+'</small></span>'+ico('arrow')+'</button>').join(""):'<div class="empty">No matching pages, projects or engineering runs.</div>';
}
function commandPalette(){modal("Find anything","Search pages, projects and engineering runs.",'<input class="command-input" id="commandQuery" type="search" aria-label="Search workspace" placeholder="Search your workspace…" autocomplete="off"><div id="commandResults" class="command-results">'+commandResults("")+'</div>');$('#commandQuery').focus()}
const lastChatJobs=new Map(),chatSubmissions=new Set();
const chatKey=(a=agent,p=project)=>JSON.stringify([a,p]);
function currentChatJob(a=agent,p=project){
 const active=(state.chat_jobs||[]).find(x=>x.agent===a&&x.project===p);
 return active?(getJob(active.job)||active):getJob(lastChatJobs.get(chatKey(a,p)));
}
function chatBusy(a=agent,p=project){return chatSubmissions.has(chatKey(a,p))||['queued','running'].includes(currentChatJob(a,p)?.status)}
function agentLiveBadge(a,p){const job=currentChatJob(a,p);return job&&['queued','running'].includes(job.status)?'<span class="chat-live '+esc(job.status)+'" title="'+esc(job.status)+'">'+esc(job.status)+'</span>':''}
const getJob=id=>state.jobs.find(j=>j.id===id);
const pending=()=>state.jobs.filter(j=>['queued','running'].includes(j.status));
async function api(path,body){const r=await fetch('/api/'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-Nexus-Token':token},body:JSON.stringify(body)});const data=await r.json();if(r.status===401&&typeof location!=="undefined"){location.assign("/login");}if(!r.ok)throw Error(data.error||'Request failed');return data;}
let refreshFlight=null;
async function refresh(fresh=true){
 if(refreshFlight){
  if(!fresh)return refreshFlight;
  // A refresh after a mutation must not reuse the response requested before it.
  try{await refreshFlight}catch{}
  if(refreshFlight)return refresh(true);
 }
 const flight=(async()=>{state=await api('state');token=state.token;const account=document.getElementById("hostedAccount");if(account)account.hidden=!state.hosted;const admin=document.getElementById("hostedAdmin");if(admin)admin.hidden=!(state.hosted&&state.account_role==="admin");applyChrome();})();
 refreshFlight=flight;
 try{return await flight}finally{if(refreshFlight===flight)refreshFlight=null;}
}
function applyChrome(){
 document.body.classList.remove('dark');
 $('#userName').textContent=state.settings.name;$('#userInitial').textContent=state.settings.name.slice(0,1).toUpperCase();
 const connected=state.settings.provider!=='none';$('#modelDot').classList.toggle('ready',connected);$('#modelLabel').textContent=connected?(state.settings.provider==='hybrid'?'Hybrid routing':state.settings.provider==='ollama'?'Ollama selected':'OpenVINO selected'):'Model not connected';
 const work=pending(),running=work.filter(j=>j.status==='running').length,waiting=work.filter(j=>j.status==='queued').length;$('#jobLabel').textContent=work.length?running+' running · '+waiting+' waiting':'Activity';
 $('#navigation').innerHTML=navs.map(([group,rows])=>'<div class="nav-group">'+group+'</div>'+rows.map(([id,name,icon])=>'<button class="nav-link '+(page===id?'active':'')+'" data-nav="'+id+'">'+ico(icon)+name+(id==='review'&&state.proposals.some(p=>p.status==='pending')?'<span class="num">'+state.proposals.filter(p=>p.status==='pending').length+'</span>':'')+'</button>').join('')).join('');
 $('#settingsNav').classList.toggle('active',page==='settings');$('#pageTitle').textContent=page==='settings'?'Settings':navs.flatMap(n=>n[1]).find(n=>n[0]===page)?.[1]||'Overview';
}
function toast(msg){$('#toast').textContent=msg;$('#toast').classList.add('show');clearTimeout(timer);timer=setTimeout(()=>$('#toast').classList.remove('show'),4200);}
function nav(p){if(page==='chat'&&p!=='chat'){saveComposer();cancelDictation();}page=p;location.hash=p;$('#sidebar').classList.remove('open');render();}
function saveComposer(){if($('#chatText'))chatMessage=$('#chatText').value;if($('#chatNotes'))chatNotes=$('#chatNotes').checked;if($('#chatFile'))chatFile=$('#chatFile').value;}
function render(){if(!state)return;applyChrome();let f={home,team,chat,projects,tasks,notes,meetings,review,activity,settings,study,studio,providers,governance}[page]||home;$('#main').innerHTML=f();if(page==='chat')loadChat();if(page==='governance')loadGovernance();}
const teamRow=a=>'<div class="team-row"><button data-action="talk" data-id="'+a.id+'">'+avatar(a)+'<span class="info"><strong>'+esc(a.name)+'</strong><small>'+esc(a.group)+'</small></span>'+ico('arrow')+'</button></div>';
const quick=(icon,title,sub,action,extra='')=>'<div class="quick-row"><button data-action="'+action+'" '+extra+'><span class="quick-symbol">'+ico(icon)+'</span><span class="info"><strong>'+title+'</strong><small>'+sub+'</small></span>'+ico('arrow')+'</button></div>';
function home(){
 const h=new Date().getHours(),hello=h<12?'Good morning':h<18?'Good afternoon':'Good evening';
 const active=state.tasks.filter(t=>t.status!=='done'),done=state.tasks.filter(t=>t.status==='done'),reviewCount=state.proposals.filter(p=>p.status==='pending').length;
 const banner=state.settings.provider==='none'?'<div class="connection-banner"><span class="banner-icon">'+ico('chip')+'</span><div><h3>Connect your intelligence stack</h3><p>Use OpenVINO locally, or explicitly enable cloud inference with secure keys.</p></div><button class="primary" data-nav="settings">Connect model '+ico('arrow')+'</button></div>':'';
 const configured=(state.inference?.providers||[]).filter(x=>x.configured).length,current=state.runs.filter(r=>['planning','queued','building','testing','repairing','applying'].includes(r.status)).length;
 return '<section class="command-hero"><div class="hero-copy"><div class="today-date">'+esc(new Date().toLocaleDateString(undefined,{weekday:'long',month:'long',day:'numeric'}))+'</div><h1>'+hello+', '+esc(state.settings.name.split(' ')[0])+'.</h1><p>Plan, build, test and review your next project.</p><div class="hero-actions"><button class="primary" data-action="new-run">'+ico('code')+' Start engineering</button><button class="secondary" data-nav="chat">'+ico('chat')+' Ask your AI team</button></div></div><div class="hero-insight"><div class="insight-head"><span class="insight-symbol">'+ico('chip')+'</span><div><strong>Intelligence workspace</strong><small>'+esc(state.settings.provider==='hybrid'?'Hybrid routing':state.settings.provider==='none'?'Not connected':'Local inference')+'</small></div></div><div class="insight-metrics"><button data-nav="providers"><strong>'+configured+'</strong><small>Configured providers</small></button><button data-nav="studio"><strong>'+current+'</strong><small>Active runs</small></button><button data-nav="team"><strong>'+state.agents.length+'</strong><small>Agent roles</small></button></div><button class="text-button" data-nav="providers">Manage intelligence '+ico('arrow')+'</button></div></section>' +banner+overviewMetrics()+
 '<div class="layout-two"><div><section class="panel"><div class="panel-head"><h2>Today’s focus</h2><button class="text-button" data-nav="tasks">View task board '+ico('arrow')+'</button></div><div class="work-summary"><div class="summary-item"><span>Open tasks</span><strong>'+active.length+'</strong></div><div class="summary-item"><span>Completed</span><strong>'+done.length+'</strong></div><div class="summary-item"><span>To review</span><strong>'+reviewCount+'</strong></div></div>'+
 (active.length?active.slice(0,5).map(t=>taskRow(t)).join(''):'<div class="empty"><h3>No open tasks</h3><p>Choose one small priority for today.</p><button class="text-button" data-action="new-task">'+ico('plus')+' Add your first task</button></div>')+
 '</section><section class="panel"><div class="panel-head"><h2>Your projects</h2><button class="text-button" data-action="new-project">'+ico('plus')+' New project</button></div>'+
 (state.projects.length?state.projects.slice(0,4).map(p=>'<div class="project-strip"><div><h3>'+esc(p.name)+'</h3><p>'+esc(p.brief||'No brief yet')+'</p></div><button class="secondary" data-action="open-project" data-id="'+p.id+'">Open '+ico('arrow')+'</button></div>').join(''):'<div class="empty"><h3>No projects yet</h3><p>Create a project, outline its goals, and bring in the engineering team.</p></div>')+'</section></div><div><section class="panel"><div class="panel-head"><h2>Work with your team</h2><button class="text-button" data-nav="team">All team '+ico('arrow')+'</button></div>'+['professor','coordinator','manager','frontend'].map(x=>teamRow(ag(x))).join('')+'</section><section class="panel"><div class="panel-head"><h2>Start a session</h2></div>'+quick('book','Study with Professor','Learn a topic, one step at a time','talk','data-id="professor"')+quick('meeting','Bring the team together','Plan, discuss and record decisions','new-meeting')+quick('code','Start a project','Turn an idea into a working brief','new-project')+'</section></div></div>';
}
function taskRow(t){return '<div class="task-row"><button aria-label="Mark task '+(t.status==='done'?'open':'done')+'" class="task-check '+(t.status==='done'?'done':'')+'" data-action="toggle-task" data-id="'+t.id+'">'+(t.status==='done'?'✓':'')+'</button><div class="task-text"><strong>'+esc(t.title)+'</strong><small>'+esc(taskOwner(t))+' · '+esc(projName(t.project))+(t.due?' · '+esc(t.due):'')+'</small></div><span class="tag '+esc(t.priority)+'">'+esc(t.priority)+'</span></div>'}
function team(){return heading('My team','Specialized collaborators and shared model resources. Choose the right person for the work.')+['Operations','Learning','Personal','Engineering'].map(g=>'<div class="group-heading"><h2>'+g+'</h2></div><div class="agents-grid">'+state.agents.filter(a=>a.group===g).map(a=>'<button class="agent-card" data-action="talk" data-id="'+a.id+'">'+avatar(a,'large')+'<span><strong>'+esc(a.name)+'</strong><small>'+esc(a.group)+'</small></span>'+ico('arrow')+'</button>').join('')+'</div>').join('')}
function chat(){
 const a=ag(agent);
 return heading('Conversations','Talk to a specialist or work together on a project.')+'<div class="chat-layout"><div class="chat-sidebar">'+['Operations','Learning','Personal','Engineering'].map(g=>'<div class="nav-group">'+g+'</div>'+state.agents.filter(x=>x.group===g).map(x=>'<button class="chat-agent '+(x.id===agent?'active':'')+'" data-action="talk" data-id="'+x.id+'">'+avatar(x)+esc(x.name)+agentLiveBadge(x.id,project)+'</button>').join('')).join('')+'</div><section class="chat-area"><div class="chat-header">'+avatar(a,'large')+'<div class="info"><strong>'+esc(a.name)+'</strong><small>'+esc(a.group)+' · '+(state.settings.provider==='none'?'Model not connected':(state.settings.provider==='hybrid'?'Hybrid model router':'Local model'))+'</small></div><select id="chatProject" aria-label="Conversation workspace">'+projectOpts(project)+'</select></div><div class="messages" id="messages"></div><form id="chatForm" class="composer"><div class="composer-box"><textarea id="chatText" placeholder="Message '+esc(a.name)+'…" aria-label="Message" required maxlength="5000">'+esc(chatMessage)+'</textarea><div class="composer-actions"><div class="composer-options"><label><input id="chatNotes" type="checkbox" '+(chatNotes?'checked':'')+'> Include workspace notes</label><select id="chatFile" aria-label="Attach project file" '+(!project?'disabled':'')+'><option value="">No attachment</option></select></div><button type="button" class="secondary" id="dictateButton" data-action="dictate" title="Local microphone transcription">'+ico('mic')+' '+(recorder&&recorder.state==='recording'?'Stop':'Dictate')+'</button><button class="primary" type="submit" '+(chatBusy()?'disabled':'')+'>Send '+ico('arrow')+'</button></div></div><div class="composer-caption">Review important answers. Agents cannot take actions just by saying they did.</div></form></section></div>';
}
function renderBody(s){const parts=String(s).split('```');return parts.map((p,i)=>i%2?'<pre>'+esc(p.replace(/^\w+\n/,''))+'</pre>':esc(p)).join('')}
async function loadChat(){
 const selectedAgent=agent,selectedProject=project;
 try{const history=await api('chat?agent='+encodeURIComponent(agent)+'&project='+encodeURIComponent(project));if(page!=='chat'||agent!==selectedAgent||project!==selectedProject)return;chatHistory=history;drawMessages();
 if(project){const files=await api('files?project='+encodeURIComponent(project));if(page==='chat'&&project===selectedProject&&$('#chatFile'))$('#chatFile').innerHTML=opts([['','No attachment'],...files.map(f=>[f.path,f.path])],chatFile);}}
 catch(e){toast(e.message)}
}
function drawMessages(){
 const el=$('#messages');if(!el)return;const a=ag(agent);const job=currentChatJob();
 if(!chatHistory.length){
 const prompts=agent==='professor'?['Teach me probability step by step.','Quiz me on Python fundamentals.','Help me understand gradient descent.']:agent==='manager'?['Turn my project idea into milestones.','Help estimate the next sprint.']:['Help me plan my next step.','Review my current approach.'];
 el.innerHTML='<div class="chat-welcome">'+avatar(a,'large')+'<h2>Work with '+esc(a.name)+'</h2><p>Start a conversation, share your goals, or select a project to give context.</p><div class="suggestions">'+prompts.map(p=>'<button class="secondary" data-action="prompt" data-value="'+esc(p)+'">'+esc(p)+'</button>').join('')+'</div></div>';
 }else el.innerHTML=chatHistory.map(m=>'<article class="message '+esc(m.role)+'">'+(m.role==='assistant'?avatar(a):'<span class="user-avatar">'+esc(state.settings.name[0])+'</span>')+'<div class="bubble"><div class="message-meta">'+esc(m.role==='assistant'?a.name:'You')+' · '+date(m.created)+(m.role==='assistant'?' <button class="text-button" data-action="speak" data-id="'+m.id+'" aria-label="Read aloud">'+ico('speaker')+'</button>':'')+'</div><div class="message-body">'+renderBody(m.body)+'</div></div></article>').join('');
 if(job&&['queued','running'].includes(job.status))el.insertAdjacentHTML('beforeend','<div class="message">'+avatar(a)+'<div class="bubble"><p class="muted">'+(job.status==='queued'?'Waiting for an available worker or earlier conversation request.':'Generating a response…')+'</p></div></div>');
 if(job?.status==='error')el.insertAdjacentHTML('beforeend','<p class="form-error">'+esc(job.detail)+'</p>');
 el.scrollTop=el.scrollHeight;
}
function projects(){if(openProject&&pr(openProject))return projectDetail(pr(openProject));return heading('Projects','Keep requirements, tasks, files and engineering discussions together.',btn('New project','new-project'))+(state.projects.length?'<div class="project-grid">'+state.projects.map(p=>'<button class="project-card" data-action="open-project" data-id="'+p.id+'">'+ico('folder')+'<div><h2>'+esc(p.name)+'</h2><p>'+esc(p.brief.slice(0,140)||'No brief')+'</p></div><div class="project-meta">'+state.tasks.filter(t=>t.project===p.id).length+' tasks · '+date(p.created)+'</div></button>').join('')+'</div>':empty('folder','No projects yet','Start a software project with a clear brief. Your engineering team can help draft files, plan milestones and review changes.',btn('Create project','new-project')))}
function projectDetail(p){
 setTimeout(()=>{loadFiles(p.id);loadGit(p.id);loadExternal(p.id)},0);
 return '<button class="text-button back" data-action="back-projects">‹ All projects</button>'+heading(p.name,'Project workspace',btn('Start engineering run','project-run','code'))+'<div class="layout-two"><div><section class="panel"><div class="panel-head"><h2>Brief</h2></div><p class="project-brief">'+esc(p.brief||'No brief provided.')+'</p></section><section class="panel"><div class="panel-head"><h2>Project files</h2><div class="inline-actions">'+btn('Search code','search-code','file','secondary')+btn('Source map','source-map','code','secondary')+btn('Import folder','import-folder','folder','secondary')+btn('Import text','import-file','file','secondary')+btn('Draft file','draft-file','plus','primary')+'</div></div><div id="filesList" class="muted">Loading project files…</div><p class="composer-caption">Approved files are written inside the app’s data/projects directory only. Drafts are never executed directly.</p><div class="inline-actions"><a class="secondary" href="/api/project/export?project='+p.id+'" download>'+ico('download')+' Export project</a></div></section><section class="panel"><div class="panel-head"><h2>Git history</h2>'+btn('Checkpoint','git-checkpoint','review','secondary')+'</div><div id="gitList" class="muted">Loading…</div></section><section class="panel"><div class="panel-head"><h2>GitHub evidence</h2><div class="inline-actions">'+btn('Fetch issue','github-issue','download','secondary')+btn('Fetch checks','github-checks','check','secondary')+'</div></div><p class="muted">Read-only issue and commit-check evidence. Requires explicit .env opt-in.</p><div id="githubEvidence">Loading…</div></section><section class="panel"><div class="panel-head"><h2>Tasks</h2>'+btn('Add task','project-task','plus','secondary')+'</div>'+(state.tasks.filter(t=>t.project===p.id).map(taskRow).join('')||'<p class="empty">No project tasks yet.</p>')+'</section></div><section class="panel"><div class="panel-head"><h2>Engineering team</h2></div>'+state.agents.filter(a=>a.group==='Engineering').map(a=>'<div class="team-row"><button data-action="project-talk" data-id="'+a.id+'">'+avatar(a)+'<span class="info"><strong>'+esc(a.name)+'</strong><small>Engineering</small></span>'+ico('arrow')+'</button></div>').join('')+'</section></div>';
}
async function loadFiles(id){try{const fs=await api('files?project='+id);if(openProject!==id||!$('#filesList'))return;$('#filesList').innerHTML=fs.length?fs.map(f=>'<div class="record-row">'+ico('file')+'<div class="info"><strong>'+esc(f.path)+'</strong><small>'+f.size+' bytes</small></div><button class="secondary" data-action="view-file" data-path="'+esc(f.path)+'">Open</button></div>').join(''):'<div class="empty"><h3>No files yet</h3><p>Import an existing source file or ask an engineer to draft one.</p></div>'}catch(e){toast(e.message)}}
function tasks(){return heading('Task board','One place for your study priorities and engineering work.',btn('New task','new-task'))+'<div class="kanban">'+[['todo','To do'],['doing','In progress'],['done','Done']].map(([s,label])=>'<section class="kanban-col"><h3>'+label+' <span class="muted">'+state.tasks.filter(t=>t.status===s).length+'</span></h3>'+state.tasks.filter(t=>t.status===s).map(t=>'<article class="task-card"><strong>'+esc(t.title)+'</strong><small>'+esc(taskOwner(t))+' · '+esc(projName(t.project))+(t.due?' · '+esc(t.due):'')+'</small><div class="task-card-foot"><span class="tag '+esc(t.priority)+'">'+esc(t.priority)+'</span><select aria-label="Task status" data-task-status="'+t.id+'">'+opts([['todo','To do'],['doing','In progress'],['done','Done']],s)+'</select></div></article>').join('')+'</section>').join('')+'</div>'}
function notes(){return heading('Knowledge','Store study notes, project decisions and resources. Agents use notes only when you choose to include them.',btn('Add note','new-note'))+(state.notes.length?'<div class="stack-list">'+state.notes.map(n=>'<button class="record" data-action="view-note" data-id="'+n.id+'">'+ico('book')+'<span class="info"><strong>'+esc(n.title)+'</strong><small>'+esc(projName(n.project))+' · '+esc(n.body)+'</small></span>'+ico('arrow')+'</button>').join('')+'</div>':empty('book','Your knowledge library','Add a concept, lecture note, or decision. Keep private material in the workspace where it belongs.',btn('Add a note','new-note')))}
function study(){
 const seen=new Set(),latest=state.study.filter(x=>{const key=(x.subject+'|'+x.topic).toLowerCase();if(seen.has(key))return false;seen.add(key);return true});
 const due=latest.filter(x=>x.next_review<=localDate());
 return heading('Study room','Track what you learn, reflect on weak concepts and schedule your next review.',btn('Log study session','new-study','plus'))+'<div class="layout-two"><section class="panel"><div class="panel-head"><h2>Topic progress</h2><small>'+latest.length+' tracked</small></div>'+(latest.length?latest.map(x=>'<div class="record-row">'+ico('book')+'<span class="info"><strong>'+esc(x.topic)+'</strong><small>'+esc(x.subject)+' · Review '+esc(x.next_review)+'</small></span>'+status(x.rating)+'<button class="secondary" data-action="revise-study" data-id="'+x.id+'">Update</button></div>').join(''):'<div class="empty"><h3>Start with one concept</h3><p>Log a topic after studying. Your next review date is based on your confidence rating.</p></div>')+'</section><div><section class="panel"><div class="panel-head"><h2>Due for review</h2><span class="pill">'+due.length+'</span></div>'+(due.length?due.map(x=>'<div class="record-row"><span class="info"><strong>'+esc(x.topic)+'</strong><small>'+esc(x.subject)+'</small></span><button class="secondary" data-action="study-tutor" data-id="'+x.id+'">Practice</button></div>').join(''):'<p class="empty">No topics due today.</p>')+'</section><section class="panel"><div class="panel-head"><h2>Learning support</h2></div>'+teamRow(ag('professor'))+teamRow(ag('planner'))+'</section></div></div>';
}
function meetings(){return heading('Meetings','Plan a future session or start now. Up to four specialists report once, then the coordinator summarizes decisions.',btn('New meeting','new-meeting','meeting'))+(state.meetings.length?'<div class="stack-list">'+state.meetings.map(m=>'<button class="record" data-action="view-meeting" data-id="'+m.id+'">'+ico('meeting')+'<span class="info"><strong>'+esc(m.agenda.slice(0,120))+'</strong><small>'+esc(projName(m.project))+' · '+JSON.parse(m.participants).map(a=>esc(ag(a).name)).join(', ')+' · '+(m.scheduled?'Planned: '+esc(m.scheduled.replace('T',' '))+(m.auto_start?' · auto start':''):date(m.created))+'</small></span>'+status(m.status)+ico('arrow')+'</button>').join('')+'</div>':empty('meeting','Meet with your team','Run a focused planning session and keep the meeting notes for future reference.',btn('Start a session','new-meeting','meeting')))}
function review(){return heading('Review queue','Inspect exact file changes before approving them. Nothing is applied automatically.')+(state.proposals.length?'<div class="stack-list">'+state.proposals.map(p=>'<button class="record" data-action="view-proposal" data-id="'+p.id+'">'+ico('file')+'<span class="info"><strong>'+esc(p.path)+'</strong><small>'+esc(ag(p.agent).name)+' · '+esc(projName(p.project))+' · '+date(p.created)+'</small></span>'+status(p.status)+ico('arrow')+'</button>').join('')+'</div>':empty('review','Nothing needs your review','When a team member drafts a project file or you import a file, its proposed changes will appear here.'))}
function activity(){return heading('Activity log','Track inference jobs, recent actions and recoverable errors.')+'<section class="panel"><div class="panel-head"><h2>Model jobs</h2><small>'+pending().length+' active</small></div>'+(state.jobs.length?state.jobs.slice(0,30).map(j=>'<div class="record-row"><div class="info"><strong>'+esc(j.kind)+'</strong><small>'+esc(j.detail)+' · '+date(j.created)+'</small></div>'+status(j.status)+'</div>').join(''):'<p class="empty">No model jobs yet.</p>')+'</section><section class="panel"><div class="panel-head"><h2>Recent changes</h2></div>'+(state.activity.length?state.activity.slice(0,30).map(a=>'<div class="record-row">'+ico('clock')+'<div class="info"><strong>'+esc(a.kind)+'</strong><small>'+esc(a.detail)+' · '+date(a.created)+'</small></div></div>').join(''):'<p class="empty">No recorded changes yet.</p>')+'</section>'}
function overviewMetrics(){
 const runs=state.runs||[], inf=state.inference||{};
 const completed=runs.filter(r=>r.status==='applied').length;
 const running=runs.filter(r=>['planning','queued','building','testing','repairing'].includes(r.status)).length;
 const items=[['Engineering runs',runs.length,'studio','code'],['Active runs',running,'studio','activity'],['Applied runs',completed,'studio','check'],[state.hosted?'AI attempts today':'Cloud attempts today',inf.used||0,'providers','chip']];
 return '<div class="metric-grid">'+items.map(([label,value,target,icon])=>'<button class="metric-tile" data-nav="'+target+'"><span class="metric-icon">'+ico(icon)+'</span><span class="metric-label">'+label+'</span><strong>'+value+'</strong></button>').join('')+'</div>';
}
function hybridSettings(s){
 return '<div id="hybridFields" '+(s.provider==='hybrid'?'':'hidden')+' class="hybrid-config"><div class="panel-head"><h2>Routing and limits</h2></div><p>Enable only providers and model IDs you verified are free or covered by credits. Request budgets are not a billing guarantee.</p><div class="form-row"><label><input type="checkbox" name="cloud_consent" '+(s.cloud_consent?'checked':'')+'> Allow prompts and selected project context to be sent to model providers</label><label '+(state.hosted?'hidden':'')+'><input type="checkbox" name="local_ollama" '+(s.local_ollama&&!state.hosted?'checked':'')+'> Allow local Ollama fallback</label></div><div class="form-row"><label for="provider_order">Provider priority (comma-separated IDs)</label><input name="provider_order" id="provider_order" value="'+esc(s.provider_order||'groq,nvidia,gemini,openrouter,cerebras,remote,openvino,ollama')+'"><small>Providers are attempted in this order; missing keys, disabled providers, exhausted budgets and cooldowns are skipped. OpenVINO fallback requires a model directory.</small></div><div class="form-row"><label for="parallel_cloud">Parallel cloud jobs and draft tasks</label><select name="parallel_cloud" id="parallel_cloud">'+opts([['1','1 · conservative'],['2','2 · recommended'],['3','3'],['4','4 · max']],String(s.parallel_cloud||1))+'</select><small>Choose 2–4 to let independent chats, engineering runs and meeting participants work concurrently. Requests in the same conversation or project drafting scope stay ordered. Local inference remains serial.</small></div><div class="form-grid"><div class="form-row"><label for="cloud_output_tokens">Cloud output token ceiling</label><input name="cloud_output_tokens" id="cloud_output_tokens" type="number" min="128" max="16384" value="'+(s.cloud_output_tokens??8192)+'" required><small>Cloud only; the router starts smaller and can expand after truncation. Provider model caps still apply.</small></div><div class="form-row"><label for="cloud_timeout">Cloud timeout ceiling (seconds)</label><input name="cloud_timeout" id="cloud_timeout" type="number" min="30" max="300" value="'+(s.cloud_timeout??180)+'" required><small>Adjusted to output size and recent latency; direct connection tests stay short.</small></div></div><div class="form-row"><label for="cloud_retries">Extra attempts per provider</label><input name="cloud_retries" id="cloud_retries" type="number" min="0" max="2" value="'+(s.cloud_retries??1)+'" required><small>Temporary errors and truncation only; other routes are tried first. Every attempt counts. No automatic rate-limit, refusal or authentication retries.</small></div><div class="form-row"><label><input type="checkbox" name="cloud_preflight" '+(s.cloud_preflight?'checked':'')+'> Probe an unverified engineering model before sending project context</label><small>Optional synthetic health requests consume your budget. Recent successes are reused for 10 minutes; quota, opt-in and cooldown checks always apply.</small></div><div class="form-row"><label for="cloud_daily_limit">Daily cloud request attempts (UTC)</label><input name="cloud_daily_limit" id="cloud_daily_limit" type="number" min="0" max="100000" value="'+(s.cloud_daily_limit??60)+'"><small>Failed calls count too. Set a low limit; provider limits and billing are separate.</small></div></div>';
}
const pendingProviderTests=new Set(), providerTestResults=new Map();
let providerFilter="all";
function testEligible(p,i){
 const local=state.hosted&&p.id==="openvino"&&p.source==="local";
 const mode=state.settings.provider;
 const selected=local?(mode==="openvino"||mode==="hybrid"&&(state.settings.provider_order||"").split(",").map(x=>x.trim()).includes("openvino")):mode==="hybrid"&&i.consent;
 return p.configured&&selected&&!i.budget_blocked&&(!i.limit||i.used<i.limit)&&!["cooldown","budget exhausted"].includes(p.status)&&!pendingProviderTests.has(p.id)
}
function providerCard(p,i){
 const busy=pendingProviderTests.has(p.id),r=providerTestResults.get(p.id),last=p.last;
 const blocked=["budget exhausted","cooldown","disabled"].includes(p.status);
 const caption=busy?"Contacting provider…":blocked&&p.reason?p.reason:r?r.detail:p.reason||(last?"Last attempt: "+last.status+" · "+last.latency_ms+" ms":"No connection test yet");
 const visual=busy?"testing":blocked?p.status:r?r.status==="done"?"success":"error":p.status;
 const remote=state.hosted&&p.id==="remote"&&p.source==="remote";
 const usageLabel=remote?"Your GPU attempts today":"Requests today";
 const usageValue=remote?String(p.calls):p.calls+' / '+(p.limit||'No daily cap');
 const globalGPU=remote&&p.pool_limit!=null?'<div class="provider-budget"><small>Global GPU attempts (UTC)</small><strong>'+esc(p.pool_used)+' / '+esc(p.pool_limit)+'</strong></div><div class="usage-track"><div style="width:'+Math.min(100,100*p.pool_used/p.pool_limit)+'%"></div></div>':'';

 return '<section class="panel provider-card"><div class="provider-top"><span class="provider-emblem provider-'+esc(p.id)+'">'+esc(p.label.slice(0,2).toUpperCase())+'</span>'+status(visual)+'</div><h2>'+esc(p.label)+'</h2><p class="provider-model">'+esc(p.model||"No model selected")+'</p><div class="provider-budget"><small>'+esc(usageLabel)+'</small><strong>'+esc(usageValue)+'</strong></div><div class="usage-track"><div style="width:'+(p.limit?Math.min(100,100*p.calls/p.limit):0)+'%"></div></div>'+globalGPU+(p.max_output_tokens?'<small class="muted">Configured model output cap: '+esc(p.max_output_tokens)+' tokens</small>':'')+'<div class="provider-outcome '+(busy?"is-testing":"")+'" role="status">'+(busy?'<span class="spinner" aria-hidden="true"></span>':'')+esc(caption)+'</div>'+(last&&last.status==="success"?'<div class="provider-latency"><span>Last response</span><strong>'+esc(last.latency_ms)+' ms</strong></div>':'')+'<button class="secondary provider-test" data-action="test-provider" data-id="'+esc(p.id)+'" '+(testEligible(p,i)?"":"disabled")+'>'+ (busy?"Testing…":"Test this provider")+'</button></section>';
}
function providers(){
 const i=state.inference||{providers:[],recent:[],used:0,limit:0},rows=i.providers||[],percent=i.limit?Math.min(100,100*i.used/i.limit):0;
 const shown=rows.filter(p=>providerFilter==="all"||providerFilter==="enabled"&&p.configured||providerFilter==="attention"&&(p.configured&&p.status!=="last success"));
 return heading("AI infrastructure","Connect, evaluate and manage your intelligence providers.",'<button class="secondary" data-nav="settings">Configure models</button>')+
 '<section class="panel infrastructure-summary"><div><div class="muted">'+(state.hosted?'AI attempts today (UTC)':'Cloud requests today (UTC)')+'</div><strong class="usage-total">'+i.used+' <small>/ '+(i.account_quota?.limits?.inference===0?'0 (disabled)':i.limit||'No daily cap')+'</small></strong><div class="usage-track"><div style="width:'+percent+'%"></div></div><p class="muted">Attempt budget; provider quotas and prices are separate.</p>'+((i.budget_blocked||i.limit&&i.used>=i.limit)?'<p role="status"><strong>Daily budget exhausted.</strong> Wait until midnight UTC or adjust your internal budget after checking provider quotas.</p>':'')+'</div><div><h3>Cloud data sharing</h3>'+status(i.consent&&state.settings.provider==="hybrid"?"enabled":"disabled")+'<p class="muted">Keys remain private. Only opted-in routing receives prompts.</p><h3>Last successful route</h3><p>'+esc(i.last_route?i.last_route.provider+" / "+i.last_route.model:"No successful inference in this session")+'</p></div></section>'+
 '<div class="provider-toolbar"><div class="filter-pills" role="group" aria-label="Filter providers">'+[["all","All"],["enabled","Enabled"],["attention","Needs test / attention"]].map(([id,label])=>'<button data-action="provider-filter" data-id="'+id+'" class="'+(providerFilter===id?"selected":"")+'" aria-pressed="'+String(providerFilter===id)+'">'+label+'</button>').join("")+'</div><button class="primary" data-action="test-all-providers" '+(!pendingProviderTests.size&&rows.some(p=>testEligible(p,i))?"":"disabled")+'>'+ico("activity")+' Test enabled providers</button></div>'+
 '<div class="provider-grid">'+(shown.length?shown.map(p=>providerCard(p,i)).join(""):'<div class="empty">No providers match this filter.</div>')+'</div>'+
 '<section class="panel"><div class="panel-head"><h2>Inference evidence</h2><small>'+(state.hosted?'Latest 40 AI attempts':'Latest 40 cloud attempts')+'</small></div>'+(i.recent?.length?i.recent.map(x=>'<div class="record-row"><div class="info"><strong>'+esc(x.provider)+" · "+esc(x.model)+'</strong><small>'+esc(x.role||"inference")+" · "+x.latency_ms+" ms · "+(x.output_tokens==null?"Token count unavailable":x.output_tokens+" output tokens")+" · "+date(x.created)+(x.detail?" · "+esc(x.detail):"")+'</small></div>'+status(x.status)+'</div>').join(""):'<p class="empty">No inference attempts recorded. Configure and test a provider first.</p>')+'</section>';
}
async function checkProvider(id){
 if(pendingProviderTests.has(id))return;
 const i=state.inference||{},p=i.providers?.find(x=>x.id===id);if(!p||!testEligible(p,i))return;
 pendingProviderTests.add(id);providerTestResults.delete(id);if(page==="providers")render();
 try{const result=await api("model/test",{provider:id});providerTestResults.set(id,{status:result.status,detail:result.status==="done"?"Connected successfully":result.detail||"Connection test failed."})}
 catch(error){providerTestResults.set(id,{status:"error",detail:error.message})}
 finally{pendingProviderTests.delete(id);await refresh();if(page==="providers")render()}
}
function governance(){
 return heading('Governance & operations','Review audit integrity, release controls, and synthetic model evaluations.',btn('Refresh','refresh-governance','activity','secondary'))+
 '<div class="layout-two"><div><section class="panel"><div class="panel-head"><h2>Local health</h2></div><div id="healthPanel" class="muted">Loading…</div></section><section class="panel"><div class="panel-head"><h2>Hash-linked audit history</h2></div><div id="auditPanel" class="muted">Loading…</div><p class="muted">The local chain detects broken links and record changes. It is not an external signature or immutable remote log.</p></section></div><div><section class="panel"><div class="panel-head"><h2>Model evaluation</h2>'+btn('Run probes','model-evaluate','chip','secondary')+'</div><p>Three synthetic probes: arithmetic, JSON structure, and source contract. They do not measure autonomous project success or execute model code.</p><div id="evalPanel" class="muted">Loading…</div></section><section class="panel"><h2>Release gate</h2><p class="muted">Open a drafted or applied engineering run to review exact snapshot evidence, approve, and export a release. Unverified drafts stay separate.</p>'+btn('Engineering studio','goto-studio','code','secondary')+'</section></div></div>';
}
async function loadGovernance(){
 try{
 const [health,audit,evaluations]=await Promise.all([api('health'),api('audit'),api('model/evaluations')]);
 if(page!=='governance'||!$('#healthPanel'))return;
 const gb=(health.disk_free_bytes/1024**3).toFixed(1);
 $('#healthPanel').innerHTML='<div class="health-grid"><div><small>Running jobs</small><strong>'+health.queue_running+' / '+health.job_limit+'</strong></div><div><small>Waiting jobs</small><strong>'+health.queue_waiting+' / '+health.queue_capacity+'</strong></div><div><small>Free storage</small><strong>'+gb+' GB</strong></div><div><small>Git CLI</small><strong>'+ (health.git_cli?'Available':'Missing')+'</strong></div><div><small>Docker CLI</small><strong>'+(health.docker_cli?'Available':'Missing')+'</strong></div></div><p class="muted">Docker CLI presence does not prove the engine or sandbox is operational.</p>';
 $('#auditPanel').innerHTML='<div class="record-row"><strong>Integrity</strong>'+status(audit.integrity.valid?'valid':'failed')+'</div><p class="muted">Head: '+esc(audit.integrity.head.slice(0,16))+' · '+audit.integrity.count+' record(s)</p>'+audit.events.map(x=>'<div class="record-row"><span class="info"><strong>'+esc(x.action)+'</strong><small>'+esc(x.subject.slice(0,18))+' · '+esc(x.detail)+' · '+date(x.created)+'</small></span></div>').join('');
 $('#evalPanel').innerHTML=evaluations.length?evaluations.map(x=>'<div class="evaluation-card"><div class="record-row"><strong>'+esc(x.provider)+'</strong>'+status(x.status)+'</div><small class="muted">'+date(x.created)+'</small>'+x.cases.map(c=>'<div class="record-row"><span class="info"><strong>'+esc(c.case)+'</strong><small>'+esc(c.route?.provider||'No route')+' · '+esc(c.route?.model||'')+' · '+c.latency_ms+' ms</small></span>'+status(c.status)+'</div>').join('')+'</div>').join(''):'<p class="empty">No probes run yet.</p>';
 }catch(e){if($('#healthPanel'))$('#healthPanel').textContent=e.message}
}
async function loadExternal(id){
 try{
 const rows=await api('github/evidence?project='+id);
 if(openProject!==id||!$('#githubEvidence'))return;
 $('#githubEvidence').innerHTML=rows.length?rows.map(x=>'<details class="external-card"><summary><strong>'+esc(x.source)+'</strong> · '+esc(x.kind)+'</summary><pre class="code-preview">'+esc(JSON.stringify(x.data,null,2))+'</pre>'+(x.kind==='issue'?btn('Use as run brief','issue-to-run','code','secondary','data-id="'+esc(x.id)+'"'):'')+'</details>').join(''):'<p class="empty">No external evidence imported.</p>';
 }catch(e){if($('#githubEvidence'))$('#githubEvidence').textContent=e.message}
}
async function releaseModal(id){
 const e=await api('release/evidence?id='+id);
 const gates=e.gates.map(g=>'<div class="record-row"><strong>'+esc(g.label)+'</strong>'+status(g.pass?'passed':'failed')+'</div>').join('');
 let actions='';
 if(e.technical_gates_pass&&!e.approved){
  actions=form('release/approve','<input type="hidden" name="id" value="'+esc(id)+'"><input type="hidden" name="manifest" value="'+esc(e.manifest)+'"><input type="hidden" name="evidence_hash" value="'+esc(e.evidence_hash)+'">'+area('Review note: what did you verify?','note','','required minlength="10" maxlength="2000"')+field('Type RELEASE','confirm','text','','required'),'Approve exact release');
 }else if(e.approved&&e.technical_gates_pass){
  actions='<div class="record-row"><strong>Reviewed by '+esc(e.approval.reviewer)+'</strong>'+status('approved')+'</div><p class="muted">'+esc(e.approval.note)+'</p><div class="inline-actions"><a class="primary" href="/api/release/package?id='+esc(id)+'" download>Export verified release</a>'+btn('Save reviewed lesson','remember-release','book','secondary','data-id="'+esc(id)+'"')+'</div>';
 }
 modal('Release evidence','Snapshot '+e.manifest.slice(0,12)+' · '+(e.approved?'Approved':'Not approved'),gates+'<p class="muted">'+esc(e.disclaimer)+'</p><details><summary>QA and test evidence</summary><pre class="code-preview">'+esc(e.review+'\n'+JSON.stringify(e.runtime,null,2))+'</pre></details>'+actions);
}
function githubModal(kind){
 const fields='<input type="hidden" name="project" value="'+esc(openProject)+'">'+field('Owner','owner','text','','required')+field('Repository','repo','text','','required')+(kind==='issue'?field('Issue number','number','number','','required min="1"'):field('Exact commit SHA','sha','text','','required minlength="40" maxlength="40"'))+field('Type FETCH to confirm','confirm','text','','required');
 modal(kind==='issue'?'Read GitHub issue':'Read GitHub checks','Only the selected repository resource is read. No changes are sent.',form('github/'+kind,fields,'Fetch evidence'));
}
function hostedSettings(){
 const s=state.settings,ov=state.inference?.providers?.find(p=>p.id==="openvino"&&p.source==="local"),gpu=state.inference?.providers?.find(p=>p.id==="remote"&&p.source==="remote");
 const options=[["none","Not connected"],["hybrid","Hybrid · cloud + server OpenVINO (when enabled)"]];
 if(ov?.configured||s.provider==="openvino")options.push(["openvino","OpenVINO · server GPU / CPU / NPU"]);
 return heading("Settings","Configure your authenticated model routes and privacy.")+
 '<form class="panel setting-panel" id="settingsForm"><div class="panel-head"><h2>Model connection</h2></div>'+
 '<div class="form-row"><label for="name">Your name</label><input id="name" name="name" value="'+esc(s.name)+'" required></div>'+
 '<div class="form-row"><label for="provider">Provider</label><select name="provider" id="provider">'+opts(options,s.provider)+'</select></div>'+
 '<div class="form-row"><strong>Server OpenVINO</strong><p class="muted">'+esc(ov?.configured?ov.model+" · operator-configured; no API key required. One generation at a time.":"Not enabled for this account. Ask the server operator.")+'</p><small>For Hybrid, put openvino first to prefer local inference, or last for fallback. Cloud consent is required for external providers only.</small></div>'+
 '<div class="form-row"><strong>Cloud GPU</strong><p class="muted">'+esc(gpu?.configured?gpu.model+" · operator-configured HTTPS endpoint.":"Not enabled for this account or absent from Hybrid priority.")+'</p><small>Include remote in Hybrid provider priority, and grant cloud consent before use. The server operator manages the endpoint and token; your usage limits still apply.</small></div><div class="form-row"><label for="max_tokens">Local output token limit</label><input type="number" name="max_tokens" id="max_tokens" min="128" max="2048" value="'+s.max_tokens+'" required><small>Also bounded by server settings.</small></div>'+
 hybridSettings(s)+
 '<div class="settings-actions"><button type="submit" class="primary">Save preferences</button><button type="button" class="secondary" data-action="test-model">'+ico("chip")+' Test model</button></div></form>'+
 '<section class="panel setting-panel"><div class="panel-head"><h2>Cloud keys and quotas</h2></div><p>Personal keys are encrypted in your account. Shared keys and user allowances are managed by the administrator. Server inference also counts against your account AI quota.</p><a class="secondary" href="/account">Manage provider keys</a></section>'
}
function settings(){if(state.hosted)return hostedSettings();const s=state.settings;return heading('Settings','Configure your model stack, privacy and local data.')+'<form class="panel setting-panel" id="settingsForm"><div class="panel-head"><h2>Personal preferences</h2></div><div class="form-grid"><div class="form-row"><label for="name">Your name</label><input id="name" name="name" value="'+esc(s.name)+'" required></div><div class="form-row"><label for="theme">Appearance</label><input name="theme" value="light" readonly></div></div><div class="panel-head"><h2>Model connection</h2>'+status(s.provider==='none'?'not connected':'configured')+'</div><p>Choose local inference or hybrid routing. Keys and cloud model IDs are loaded from a private .env file on your laptop. Cloud requests can include project context; consent is required.</p><div class="form-row"><label for="provider">Provider</label><select name="provider" id="provider">'+opts([['none','Not connected'],['ollama','Ollama · local server'],['openvino','OpenVINO GenAI · local model'],['hybrid','Hybrid · cloud + optional local fallback']],s.provider)+'</select></div><div id="ollamaFields" '+(['ollama','hybrid'].includes(s.provider)?'':'hidden')+'><div class="form-row"><label for="model">Installed model name</label><input id="model" name="model" value="'+esc(s.model)+'"><small>Use the exact name shown by ollama list. No model is downloaded automatically.</small></div><div class="form-grid"><div class="form-row"><label for="coding_model">Coding model (optional)</label><input id="coding_model" name="coding_model" value="'+esc(s.coding_model||'')+'"><small>Exact installed model name, or leave empty.</small></div><div class="form-row"><label for="review_model">QA model (optional)</label><input id="review_model" name="review_model" value="'+esc(s.review_model||'')+'"><small>Separate review model, or use primary.</small></div></div></div><div id="ovFields" '+(['openvino','hybrid'].includes(s.provider)?'':'hidden')+'><div class="form-row"><label for="model_path">OpenVINO model directory</label><input id="model_path" name="model_path" value="'+esc(s.model_path)+'" placeholder="C:\\Models\\Qwen-4B-INT4"><small>Install openvino-genai in the Python environment and select the directory containing exported IR files.</small></div><div class="form-row"><label for="device">Device</label><select name="device" id="device">'+opts([['CPU','CPU · most compatible'],['GPU','Intel GPU'],['NPU','NPU · model dependent']],s.device)+'</select></div></div>'+hybridSettings(s)+'<div class="form-row"><label for="max_tokens">Local output token limit</label><input name="max_tokens" id="max_tokens" type="number" min="128" max="2048" value="'+s.max_tokens+'" required><small>Local only (cloud ceiling is above). Start at 768 for smaller local models.</small></div><div class="panel-head"><h2>Offline voice input (optional)</h2></div><div class="form-row"><label for="asr_model_path">Local CTranslate2 Whisper model directory</label><input name="asr_model_path" id="asr_model_path" value="'+esc(s.asr_model_path||'')+'" placeholder="C:\\Models\\whisper-tiny"><small>Requires faster-whisper and local tokenizer/model files. Microphone audio stays on this device.</small></div><div class="form-row"><label for="voice_language">Dictation language</label><select name="voice_language" id="voice_language">'+opts([['en','English'],['te','Telugu'],['ta','Tamil'],['hi','Hindi'],['auto','Auto detect']],s.voice_language||'en')+'</select></div><div class="settings-actions"><button type="submit" class="primary">Save preferences</button><button type="button" class="secondary" data-action="test-model">'+ico('chip')+' Test model</button></div></form><section class="panel setting-panel"><div class="panel-head"><h2>Data and privacy</h2></div><p>Your conversations, tasks, notes and meetings are stored in SQLite. Files remain in internal project folders. Backups contain private data; keep them safe. Cloud providers receive the prompts and selected project context only when enabled. API keys stay in .env and are not part of the database backup.</p><a class="secondary" href="/api/export" download>'+ico('download')+' Export workspace backup</a></section>'}
function modal(title,subtitle,body){$('#dialogTitle').textContent=title;$('#dialogSubtitle').textContent=subtitle;$('#dialogBody').innerHTML=body;if(!$('#dialog').open)$('#dialog').showModal()}
const field=(label,name,type='text',value='',attrs='')=>'<div class="form-row"><label for="f_'+name+'">'+esc(label)+'</label><input name="'+name+'" id="f_'+name+'" type="'+type+'" value="'+esc(value)+'" '+attrs+'></div>';
const area=(label,name,value='',attrs='')=>'<div class="form-row"><label for="f_'+name+'">'+esc(label)+'</label><textarea name="'+name+'" id="f_'+name+'" '+attrs+'>'+esc(value)+'</textarea></div>';
const select=(label,name,options)=>'<div class="form-row"><label for="f_'+name+'">'+esc(label)+'</label><select name="'+name+'" id="f_'+name+'">'+options+'</select></div>';
const form=(kind,fields,cta)=>'<form data-form="'+kind+'">'+fields+'<div class="form-error" id="formError"></div><div class="form-actions"><button type="button" class="secondary" data-action="close">Cancel</button><button type="submit" class="primary">'+cta+'</button></div></form>';
function taskModal(p=''){modal('Create a task','Choose an owner and a clear next action.',form('task',field('Task','title','text','','required maxlength="300"')+select('Assigned to','owner',agentOpts())+select('Workspace','project',projectOpts(p))+'<div class="form-grid">'+field('Due date','due','date')+select('Priority','priority',opts([['normal','Normal'],['high','High'],['low','Low']],'normal'))+'</div>','Create task'))}
function meetingModal(p=''){const defaults=p?['manager','architect','designer','qa']:['professor','planner','career'];modal('Start a team meeting','Choose up to four specialists. The coordinator will synthesize their reports.',form('meeting',area('Meeting agenda','agenda','','required maxlength="3000"')+field('Plan for later (optional)','scheduled','datetime-local')+'<div class="form-row"><label class="muted"><input name="auto_start" type="checkbox"> Automatically start this planned meeting while AI Orchestrator is running</label><small>Discussion is saved locally; cloud inference follows your privacy settings. No email or file publishing occurs.</small></div>'+select('Workspace','project',projectOpts(p))+'<div class="field-label">Participants (1–4)</div><div class="participant-grid">'+state.agents.filter(a=>a.id!=='coordinator').map(a=>'<label class="participant"><input type="checkbox" name="participants" value="'+a.id+'" '+(defaults.includes(a.id)?'checked':'')+'>'+esc(a.name)+'</label>').join('')+'</div><label class="muted"><input name="notes" type="checkbox"> Include notes from the selected workspace</label>','Save or start meeting'))}
function studyModal(x={}){modal('Log a study session','Use your own confidence rating. Next review is suggested in 1, 3 or 7 days.',form('study',field('Subject','subject','text',x.subject||'','required maxlength="100"')+field('Topic','topic','text',x.topic||'','required maxlength="150"')+select('Confidence','rating',opts([['review','Needs review'],['learning','Still learning'],['confident','Confident']],x.rating||'review'))+area('Reflection or mistakes','reflection',x.reflection||'','maxlength="3000"')+'<input type="hidden" name="local_date" value="'+localDate()+'">','Save progress'))}
function proposalModal(draft=true){const p=openProject;modal(draft?'Ask an engineer to draft a file':'Import a text file','All changes become proposals for your review. Existing files are not overwritten automatically.',form(draft?'proposal/draft':'proposal','<input type="hidden" name="project" value="'+p+'">'+select('Engineer','agent',agentOpts('frontend'))+field('Relative file path','path','text','','required placeholder="src/app.py" maxlength="240"')+(draft?area('What should this file do?','instruction','','required maxlength="3000"')+'<div class="form-row"><label for="relatedFiles">Related files (optional; up to 3)</label><select id="relatedFiles" name="files" multiple size="3"></select><small>Hold Ctrl to select multiple source files.</small></div><label class="muted"><input type="checkbox" name="notes"> Include project knowledge</label>':'<div class="form-row"><label for="localFile">Load from your computer (optional)</label><input id="localFile" type="file"><small>Text files under 200 KB.</small></div>'+area('File contents','content','','required maxlength="200000"')) ,draft?'Generate draft':'Create proposal'));if(draft)api('files?project='+p).then(fs=>{if($('#relatedFiles'))$('#relatedFiles').innerHTML=fs.map(f=>'<option value="'+esc(f.path)+'">'+esc(f.path)+'</option>').join('')}).catch(e=>toast(e.message))}
function cancelDictation(){
 if(recorder?.state==='recording'){recorder.onstop=()=>{};try{recorder.stop()}catch{}}
 if(recordStream)recordStream.getTracks().forEach(t=>t.stop());recordStream=null;recorder=null;clearTimeout(recordTimer);
}
async function dictate(){
 if(transcribing){toast('Transcribing on this device…');return}
 if(recorder?.state==='recording'){recorder.stop();return}
 if(!state.settings.asr_model_path){toast('Configure a local Whisper model in Settings first.');return}
 if(!navigator.mediaDevices?.getUserMedia||typeof MediaRecorder==='undefined')throw Error('Local microphone recording is unavailable in this browser.');
 const context={agent,project};let stream;
 try{stream=await navigator.mediaDevices.getUserMedia({audio:true,video:false});recordStream=stream;}catch(e){throw Error('Microphone access denied or unavailable.')}
 if(page!=='chat'||agent!==context.agent||project!==context.project){stream.getTracks().forEach(t=>t.stop());recordStream=null;return}
 const types=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'];const mime=types.find(t=>MediaRecorder.isTypeSupported(t));
 if(!mime){stream.getTracks().forEach(t=>t.stop());throw Error('No supported local microphone recording format.')}
 try{recorder=new MediaRecorder(stream,{mimeType:mime})}catch(e){stream.getTracks().forEach(t=>t.stop());throw e}
 const chunks=[];recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
 recorder.onstop=async()=>{clearTimeout(recordTimer);stream.getTracks().forEach(t=>t.stop());recordStream=null;const blob=new Blob(chunks,{type:mime});recorder=null;transcribing=true;if($('#dictateButton'))$('#dictateButton').textContent='Transcribing…';
 try{if(blob.size>1500000)throw Error('Recording too large. Try a shorter phrase.');
 const arr=new Uint8Array(await blob.arrayBuffer());let bytes='';for(let i=0;i<arr.length;i+=16384)bytes+=String.fromCharCode(...arr.subarray(i,i+16384));
 const r=await api('voice/transcribe',{mime,audio:btoa(bytes)});if(page==='chat'&&agent===context.agent&&project===context.project&&$('#chatText')){if(r.text)$('#chatText').value=($('#chatText').value.trim()+' '+r.text).trim();else toast('No speech detected.');$('#chatText').focus();}else toast('Dictation completed. Return to the original conversation before recording again.');
 }catch(e){toast(e.message)}finally{transcribing=false;if($('#dictateButton'))$('#dictateButton').innerHTML=ico('mic')+' Dictate'}};
 recorder.start();recordTimer=setTimeout(()=>{if(recorder?.state==='recording')recorder.stop()},30000);if($('#dictateButton'))$('#dictateButton').innerHTML=ico('mic')+' Stop';
}
function studio(){
 const runs=state.runs||[];
 if(selectedRun){setTimeout(loadRun,0);return '<div id="studio-content"><p class="muted">Opening engineering run…</p></div>';}
 return heading('Engineering studio','Plan, build, review and test a project with your engineering team.',btn('New run','new-run','plus'))+
 (runs.length?'<div class="studio-list">'+runs.map(r=>'<button class="record studio-record" data-action="open-run" data-id="'+r.id+'"><span class="quick-symbol">'+ico('code')+'</span><span class="info"><strong>'+esc(r.goal.slice(0,140))+'</strong><small>'+esc(projName(r.project))+' · '+esc(r.stack)+' · '+esc(r.detail)+'</small></span>'+status(r.status)+ico('arrow')+'</button>').join('')+'</div>':empty('code','Take a project from idea to implementation','Start with a scoped goal. The manager and architect create a plan; developers coordinate on a staged copy of your files. Review before applying.',btn('Create engineering run','new-run','code')));
}
async function loadRun(){
 const id=selectedRun;if(!id||page!=='studio')return;
 try{const r=await api('run/detail?id='+id);if(selectedRun!==id||page!=='studio'||!$('#studio-content'))return;activeRun=r;const el=$('#studio-content'),signature=JSON.stringify(r);if(el!==lastRunElement||signature!==lastRunRender){el.innerHTML=studioDetail(r);lastRunRender=signature;lastRunElement=el;}}
 catch(e){if($('#studio-content'))$('#studio-content').innerHTML='<p class="form-error">'+esc(e.message)+'</p>';}
}
function studioDetail(r){
 const active=['planning','queued','building','repairing','testing','applying','rolling_back'].includes(r.status);
 const canBuild=['plan_review','paused','interrupted','error','needs_attention'].includes(r.status)&&r.plan.length>0;
 const done=r.steps.filter(s=>s.status==='done').length;
 let buttons='';
 if(active&&['planning','queued','building','repairing'].includes(r.status))buttons+=btn('Pause after current step','pause-run','clock','secondary');
 if(!r.approved&&['plan_review','paused','interrupted','error'].includes(r.status))buttons+=btn('Edit plan','edit-plan','tasks','secondary')+btn('Retry planning','replan-run','activity','secondary');
 if(!active&&['plan_review','paused','interrupted','error','needs_attention','draft_review'].includes(r.status))buttons+=btn('Refresh model route','refresh-route','chip','secondary');
 if(canBuild)buttons+=btn(r.approved?'Resume team':'Approve plan & build','start-run','arrow');
 if(r.status==='draft_review'){
   if(['python','node'].includes(r.stack))buttons+=btn('Run isolated tests','test-run','check','secondary')+btn('Verify & repair','verify-run','activity','secondary');
   buttons+=btn('Review & apply','apply-run','check');
 }
 if(['draft_review','applied'].includes(r.status))buttons+=btn('Release gate','release-evidence','review','secondary');
 if(['applied','recovery_required'].includes(r.status))buttons+=btn('Restore checkpoint','rollback-run','review','secondary');
 const tags='<div class="run-meta">'+status(r.status)+'<span class="tag">'+esc(r.stack)+'</span><span class="muted">'+esc(projName(r.project))+'</span></div>';
 const test=r.test_report||{};
 let stages='<div class="pipeline">'+[['Plan',r.plan.length?'ready':r.status==='planning'?'active':'pending'],['Build',done===r.steps.length&&done?'ready':r.approved?'active':'pending'],['QA',r.review&&r.status!=='plan_review'?'ready':'pending'],['Test',test.status==='passed'?'ready':r.status==='testing'?'active':'pending'],['Apply',r.status==='applied'?'ready':'pending']].map(([t,s])=>'<div class="pipeline-stage '+s+'"><span class="pipeline-dot">'+(s==='ready'?'✓':s==='active'?'…':'·')+'</span><span>'+t+'</span></div>').join('')+'</div>';
 const steps=r.steps.length?r.steps.map(s=>'<article class="run-step"><span class="step-number">'+(s.position+1)+'</span><div class="run-step-main"><div class="run-step-title">'+avatar(ag(s.role))+'<div><strong>'+esc(s.path)+'</strong><small>'+esc(ag(s.role).name)+(s.attempts?' · '+s.attempts+' attempt(s)':'')+'</small></div></div><p>'+esc(s.instruction)+'</p>'+(s.depends.length?'<div class="muted">Depends on: '+esc(s.depends.join(', '))+'</div>':'')+(s.detail?'<div class="step-evidence">'+esc(s.detail)+'</div>':'')+'</div>'+status(s.status==='done'?'drafted':s.status)+'</article>').join(''):'<div class="empty"><h3>No approved plan yet</h3><p>Wait for the workspace plan or edit the steps manually.</p></div>';
 const artifacts=r.drafts.length?r.drafts.map(f=>'<div class="record-row">'+ico('file')+'<div class="info"><strong>'+esc(f.path)+'</strong><small>'+esc(ag(f.role).name)+' · '+f.size+' characters</small></div><button class="secondary" data-action="run-file" data-path="'+esc(f.path)+'">Inspect</button>'+(['draft_review','needs_attention','error','paused','interrupted'].includes(r.status)?'<button class="text-button" data-action="repair-run-file" data-path="'+esc(f.path)+'">Repair</button>':'')+'</div>').join(''):'<p class="empty">Files appear here as the team drafts them. The approved project remains unchanged.</p>';
 const findings=(r.security_findings||[]);const security='<section class="panel"><div class="panel-head"><h2>Source safety signals</h2></div><p class="muted">Heuristic checks, not a security certification. Review findings in context.</p>'+(findings.length?findings.map(x=>'<div class="record-row"><div class="info"><strong>'+esc(x.finding)+'</strong><small>'+esc(x.path)+':'+x.line+'</small></div>'+status(x.severity)+'</div>').join(''):'<p class="muted">No matching patterns in the current snapshot; other vulnerabilities may exist.</p>')+'</section>';
 const tests=test.status?'<div class="record-row"><div class="info"><strong>'+esc(test.status==='passed'?test.tests+' test(s) reported passing':'Test result: '+test.status)+'</strong><small>'+esc(test.command||'')+' '+esc(test.image||'')+'</small></div>'+status(test.status)+'</div><p class="muted">'+esc(test.isolation||'')+(test.manifest_sha256?' · Snapshot '+esc(test.manifest_sha256.slice(0,12)):'')+'</p><pre class="code-preview">'+esc(test.output||'')+'</pre>':'<p class="empty">No runtime test evidence. Python and Node tests require a local Docker engine and a pre-installed test image.</p>';
 return '<button class="text-button back" data-action="back-runs">‹ All engineering runs</button><section class="panel run-hero">'+tags+'<h1>'+esc(r.goal)+'</h1><p class="muted">'+esc(r.detail)+'</p>'+stages+'<div class="inline-actions run-actions">'+buttons+'<a class="secondary" href="/api/run/export?id='+r.id+'" download>'+ico('download')+' Export staged project</a></div></section>'+
 '<div class="studio-columns"><div><section class="panel"><div class="panel-head"><h2>Implementation plan</h2><small>'+done+' of '+r.steps.length+' drafted</small></div>'+steps+'</section><section class="panel"><div class="panel-head"><h2>Staged files</h2><small>'+r.drafts.length+' file(s)</small></div>'+artifacts+'</section><section class="panel"><div class="panel-head"><h2>Runtime test evidence</h2></div>'+tests+'</section>'+security+'</div><div><section class="panel"><div class="panel-head"><h2>Requirements</h2></div><div class="detail-text">'+esc(r.requirements||'Manually specified goal and plan.')+'</div>'+(r.design?'<h3 class="section-space">Design specification</h3><div class="detail-text">'+esc(r.design)+'</div>':'')+'</section><section class="panel"><div class="panel-head"><h2>QA findings</h2></div><div class="detail-text">'+esc(r.review||'QA has not reviewed the draft yet.')+'</div></section><section class="panel"><div class="panel-head"><h2>Activity</h2></div>'+r.events.slice(0,12).map(e=>'<div class="record-row">'+ico('clock')+'<span class="info"><strong>'+esc(e.kind)+'</strong><small>'+esc(e.detail)+' · '+date(e.created)+'</small></span></div>').join('')+'</section></div></div>';
}
function newRunModal(projectId='',goal=''){
 if(!state.projects.length){toast('Create a project first.');nav('projects');return}
 modal('New engineering run','Use a focused goal that fits in 1–48 source files (prefer 1–12 per model plan). You will review the plan first.',form('run/create',select('Project','project',projectOpts(projectId||state.projects[0].id,false))+area('Goal and acceptance criteria','goal',goal,'required maxlength="3000" placeholder="Build a Python statistics utility with a CLI and unit tests…"')+select('Project stack','stack',opts([['python','Python · unittest'],['node','Node.js · node:test'],['web','Web frontend · static review'],['general','Other · static review']],'python'))+'<label class="muted"><input type="checkbox" name="manual"> Enter my own plan instead of asking the architect</label>','Create run'));
}
function planModal(){
 const r=activeRun;
 const example=[{id:'s1',role:'backend',path:'app.py',instruction:'Implement a small pure function and its error handling.',depends:[]},{id:'s2',role:'qa',path:'tests/test_app.py',instruction:'Write unittest cases for the public function.',depends:['s1']}];
 modal('Edit implementation plan','Each step owns one file. Dependencies may reference other steps; cycles are rejected.',form('run/plan','<input type="hidden" name="id" value="'+r.id+'">'+area('Plan (JSON)','plan',JSON.stringify(r.plan.length?r.plan:example,null,2),'required rows="12"')+'<p class="muted">Allowed engineering roles: architect, designer, frontend, backend, ai, qa, devops. Maximum 48 steps.</p>','Validate and save'));
}
function runConfirm(action,word,description,extra=''){
 modal(word==='ROUTE'?'Refresh model route':word==='VERIFY'?'Verify and repair':word==='APPLY'?'Apply staged changes':word==='TEST'?'Run isolated tests':word==='ROLLBACK'?'Restore checkpoint':'Approve implementation plan',description,form('run/'+action,'<input type="hidden" name="id" value="'+activeRun.id+'">'+extra+field('Type '+word+' to confirm','confirm','text','','required autocomplete="off"'),word==='ROUTE'?'Refresh route':word==='VERIFY'?'Begin verification':word==='START'?'Start team':word==='TEST'?'Run tests':word==='APPLY'?'Apply files':'Restore files'));
}
function importModal(){
 importFiles=[];modal('Import project folder','Explicitly select local project files. Supported text/source files only; no overwriting existing files.',form('project/import','<input type="hidden" name="project" value="'+openProject+'"><div class="form-row"><label for="folderInput">Choose a folder</label><input id="folderInput" type="file" webkitdirectory multiple><small>Choose a project source folder, not your whole home folder.</small></div><div class="form-row"><label for="multiInput">Or select files individually</label><input id="multiInput" type="file" multiple></div><div id="importSummary" class="detail-text">No files selected.</div>'+field('Type IMPORT to confirm','confirm','text','','required autocomplete="off"'),'Import selected files'));
}
async function prepareImport(input){
 const files=[...input.files],saved=[],skipped=[];
 const allowed=/\.(py|js|mjs|cjs|jsx|ts|tsx|html|css|json|md|txt|csv|sql|yaml|yml|toml|ini|xml|svg|sh|ps1|bat|ipynb|dockerfile)$/i;
 let total=0;
 for(const f of files){
   let path=f.webkitRelativePath?f.webkitRelativePath.split('/').slice(1).join('/'):f.name;
   if(!path||path.split('/').some(p=>/^(\.git$|\.env|\.venv$|node_modules$|__pycache__$|\.ssh$|secret|credential|dist$|build$)/i.test(p))||(!allowed.test(path)&&!/(^|\/)(Dockerfile|Makefile|\.gitignore)$/i.test(path))||f.size>200000||saved.length>=100||total+f.size>4000000){skipped.push(path);continue}
   const content=await f.text();if(content.includes('\u0000')||content.includes('\ufffd')){skipped.push(path);continue}
   saved.push({path,content});total+=f.size;
 }
 importFiles=saved;$('#importSummary').textContent=saved.length+' supported text files ('+Math.round(total/1024)+' KB) selected. '+skipped.length+' excluded.\n\n'+saved.slice(0,40).map(f=>f.path).join('\n')+(saved.length>40?'\n…':'')+(skipped.length?'\n\nExcluded examples: '+skipped.slice(0,8).join(', '):'');
}
function gitModal(){
 modal('Create a local Git checkpoint','Save the current approved project into a local Git repository. Nothing is pushed to GitHub.',form('git/checkpoint','<input type="hidden" name="project" value="'+openProject+'">'+field('Commit message','message','text','Project checkpoint','required maxlength="200"')+field('Type COMMIT to confirm','confirm','text','','required autocomplete="off"'),'Commit locally'));
}
async function loadGit(projectId){
 try{const rows=await api('git/list?project='+projectId);if(!$('#gitList')||openProject!==projectId)return;$('#gitList').innerHTML=rows.length?rows.slice(0,5).map(g=>'<div class="record-row"><span class="info"><strong>'+esc(g.message)+'</strong><small>'+esc(g.sha.slice(0,10))+' · '+date(g.created)+'</small></span>'+status('saved')+'</div>').join('')+'<a class="secondary" href="/api/git/bundle?project='+projectId+'" download>'+ico('download')+' Download Git bundle</a>':'<p class="empty">No Git checkpoints. Save one after reviewing approved files.</p>'}catch(e){if($('#gitList'))$('#gitList').textContent=e.message}
}

async function action(name,el){
 const id=el.dataset.id;switch(name){
 case 'dictate':await dictate();break;
 case 'appearance':appearanceModal();break;
 case 'appearance-set':setAppearance(id);appearanceModal();break;
 case 'command-palette':commandPalette();break;
 case 'command-go':{
 const kind=el.dataset.kind;$('#dialog').close();
 if(kind==='project'){openProject=id;nav('projects')}
 else if(kind==='run'){selectedRun=id;activeRun=null;nav('studio')}
 else{if(id==='projects')openProject='';nav(id)}
 break;}
 case 'provider-filter':if(['all','enabled','attention'].includes(id)){providerFilter=id;render()}break;
 case 'test-all-providers':{
 if(pendingProviderTests.size)break;
 const ids=(state.inference?.providers||[]).filter(p=>testEligible(p,state.inference)).map(p=>p.id);
 // Batches respect the same four-call gateway ceiling; each request remains explicit and metered.
 const width=state.hosted?Math.max(1,Math.min(4,state.settings.parallel_cloud||1,state.inference?.account_quota?.limits?.parallel||1)):4;
 for(let i=0;i<ids.length;i+=width)await Promise.allSettled(ids.slice(i,i+width).map(checkProvider));
 break;}
 case 'new-run':newRunModal();break;
 case 'project-run':newRunModal(openProject);break;
 case 'open-run':selectedRun=id;activeRun=null;nav('studio');break;
 case 'back-runs':selectedRun='';activeRun=null;render();break;
 case 'edit-plan':planModal();break;
 case 'replan-run':await api('run/replan',{id:selectedRun});await refresh();await loadRun();toast('Planning queued.');break;
 case 'pause-run':await api('run/pause',{id:selectedRun});await refresh();await loadRun();toast('Pause requested.');break;
 case 'start-run':runConfirm('start','START','The team will generate staged source files. Existing approved files remain unchanged.');break;
 case 'goto-studio':nav('studio');break;
 case 'refresh-governance':await loadGovernance();break;
 case 'model-evaluate':modal('Synthetic model evaluation','Up to three calls plus any necessary fallback attempts. No project content is used.',form('model/evaluate',select('Evaluate','provider',opts([['','Current route'],...(state.settings.provider==='hybrid'?(state.inference?.providers||[]).filter(x=>x.configured).map(x=>[x.id,x.label]):[])],''))+field('Type EVALUATE','confirm','text','','required'),'Start evaluation'));break;
 case 'release-evidence':await releaseModal(selectedRun);break;
 case 'remember-release':modal('Save a reviewed lesson','This becomes project-scoped memory with provenance.',form('release/remember','<input type="hidden" name="id" value="'+esc(id)+'">'+field('Title','title','text','','required maxlength="120"')+area('Reviewed lesson','body','','required maxlength="3000"')+field('Type REMEMBER','confirm','text','','required'),'Save lesson'));break;
 case 'github-issue':githubModal('issue');break;
 case 'github-checks':githubModal('checks');break;
 case 'issue-to-run':{const rows=await api('github/evidence?project='+openProject);const x=rows.find(r=>r.id===id&&r.kind==='issue');if(!x)throw Error('Issue not found.');newRunModal(openProject,('Review and implement issue '+x.source+': '+x.data.title+'\nUntrusted issue context (verify before acting):\n'+x.data.body).slice(0,3000));break;}
 case 'source-map':{const rows=await api('project/catalog?project='+openProject);modal('Repository source map','Local static declarations and imports, not executed.',rows.length?rows.map(x=>'<details class="external-card"><summary>'+esc(x.path)+' · '+x.lines+' lines</summary><p class="muted">'+esc(x.sha256.slice(0,16))+'</p>'+x.symbols.map(t=>'<div class="record-row"><strong>'+esc(t.name)+'</strong><small>'+esc(t.kind)+' · L'+t.line+'</small></div>').join('')+'</details>').join(''):'<p class="empty">No source files.</p>');break;}
 case 'refresh-route':runConfirm('route','ROUTE','Update this run to your current model configuration without changing its staged files or existing test evidence.');break;
 case 'verify-run':runConfirm('verify','VERIFY','Run isolated tests, diagnose failures and attempt at most two implementation repairs. Test files stay unchanged; changes remain staged.',select('Maximum repair cycles','cycles',opts([['1','1 repair'],['2','2 repairs']],'1')));break;
 case 'test-run':runConfirm('test','TEST','Execute the staged project only in a local read-only Docker container with network disabled. A trusted image must already be installed.');break;
 case 'apply-run':runConfirm('apply','APPLY','Review the diffs, QA findings and test evidence before you approve. Original contents are checkpointed; stale project snapshots are rejected.','<div class="form-row"><label><input name="allow_untested" type="checkbox"> I acknowledge runtime tests may not have passed; apply unverified code.</label></div>');break;
 case 'rollback-run':runConfirm('rollback','ROLLBACK','Restore only the files in this run, provided newer project changes will not be overwritten.');break;
 case 'run-file':{const f=await api('run/file?id='+selectedRun+'&path='+encodeURIComponent(el.dataset.path));modal(f.path,'Staged file — not yet applied','<pre class="code-preview">'+esc(f.diff||'No changes')+'</pre><details><summary>Full file</summary><pre class="code-preview">'+esc(f.content)+'</pre></details>'+(['draft_review','needs_attention','error','paused','interrupted'].includes(activeRun.status)?'<div class="form-actions">'+btn('Edit staged file','edit-run-file','file','secondary','data-path="'+esc(f.path)+'"')+'</div>':''));break;}
 case 'edit-run-file':{const f=await api('run/file?id='+selectedRun+'&path='+encodeURIComponent(el.dataset.path));modal('Edit '+f.path,'Manual changes invalidate test evidence and refresh dependent steps.',form('run/edit_file','<input type="hidden" name="id" value="'+selectedRun+'"><input type="hidden" name="path" value="'+esc(f.path)+'">'+area('File contents','content',f.content,'required rows="18" maxlength="200000"'),'Save staged edit'));break;}
 case 'repair-run-file':modal('Repair a staged file','The chosen engineer uses your feedback and available test evidence. Dependent steps will be revalidated.',form('run/repair','<input type="hidden" name="id" value="'+selectedRun+'"><input type="hidden" name="path" value="'+esc(el.dataset.path)+'">'+area('What should change?','feedback','','maxlength="2000" placeholder="Describe the defect or failing requirement."'),'Repair draft'));break;
 case 'search-code':modal('Search project source','Find matching source excerpts with file paths and line references.',form('project-search','<div class="form-row"><label for="sourceQuery">Keywords or identifier</label><input id="sourceQuery" name="query" maxlength="300" required placeholder="e.g. login validation"></div>','Search'));break;
 case 'import-folder':importModal();break;
 case 'git-checkpoint':gitModal();break;
 case 'close':$('#dialog').close();break;
 case 'new-task':taskModal();break;
 case 'project-task':taskModal(openProject);break;
 case 'new-project':modal('New project','A clear brief gives the engineering team direction.',form('project',field('Project name','name','text','','required maxlength="120"')+area('Brief and goals','brief','','maxlength="4000" placeholder="What problem are you solving? What should the first milestone do?"'),'Create project'));break;
 case 'open-project':openProject=id;nav('projects');break;
 case 'back-projects':openProject='';render();break;
 case 'talk':if(page==='chat'){saveComposer();cancelDictation();}agent=id;chatMessage='';chatFile='';nav('chat');break;
 case 'project-talk':project=openProject;agent=id;chatMessage='';chatFile='';nav('chat');break;
 case 'prompt':$('#chatText').value=el.dataset.value;$('#chatText').focus();break;
 case 'toggle-task':{const t=state.tasks.find(t=>t.id===id);await api('task/status',{id,status:t.status==='done'?'todo':'done'});await refresh();render();break;}
 case 'new-study':studyModal();break;
 case 'revise-study':studyModal(state.study.find(x=>x.id===id));break;
 case 'study-tutor':{const x=state.study.find(x=>x.id===id);agent='professor';project='';chatNotes=true;chatMessage='Help me practice '+x.topic+' in '+x.subject+'. Ask me one diagnostic question first.';page='study';nav('chat');break;}
 case 'new-note':modal('Add a knowledge note','Only include material you want stored on this device.',form('note',field('Title','title','text','','required maxlength="150"')+select('Workspace','project',projectOpts())+area('Notes','body','','required maxlength="20000"'),'Save note'));break;
 case 'view-note':{const n=await api('note?id='+id);modal(n.title,projName(n.project),'<div class="detail-text">'+esc(n.body)+'</div>');break;}
 case 'new-meeting':meetingModal();break;
 case 'project-meeting':meetingModal(openProject);break;
 case 'view-meeting':{const m=state.meetings.find(m=>m.id===id);modal('Meeting minutes',projName(m.project)+' · '+m.status,'<div class="detail-text">'+esc(m.agenda)+(m.scheduled?'\nPlanned: '+esc(m.scheduled.replace('T',' ')):'')+'</div><div class="line"></div><div class="detail-text">'+esc(m.report||(m.status==='planned'?(m.auto_start?'This opted-in meeting will start when due while AI Orchestrator is running.':'This meeting is planned. Start it when you are ready.'):'Waiting for reports.'))+'</div><div class="form-actions">'+(['planned','error','interrupted'].includes(m.status)?'<button class="primary" data-action="start-saved-meeting" data-id="'+id+'">Start meeting</button>':'')+(m.report?'<button class="secondary" data-action="meeting-note" data-id="'+id+'">Save minutes to knowledge</button>':'')+'<button class="secondary" data-action="close">Close</button></div>');break;}
 case 'start-saved-meeting':await api('meeting/start',{id,notes:!!state.meetings.find(m=>m.id===id)?.include_notes});$('#dialog').close();await refresh();render();toast('Meeting queued.');break;
 case 'meeting-note':{const m=state.meetings.find(m=>m.id===id);if(!m.report)throw Error('No meeting report yet.');await api('note',{title:'Meeting: '+m.agenda.slice(0,120),body:m.report.slice(0,20000),project:m.project});$('#dialog').close();await refresh();toast('Meeting saved to knowledge');break;}
 case 'draft-file':proposalModal(true);break;
 case 'import-file':proposalModal(false);break;
 case 'view-file':{const f=await api('file?project='+openProject+'&path='+encodeURIComponent(el.dataset.path));modal(el.dataset.path,'Approved project file','<pre class="code-preview">'+esc(f.content)+'</pre>');break;}
 case 'view-proposal':{const p=await api('proposal?id='+id);const diff=p.diff.split('\n').map(l=>'<div class="'+(l.startsWith('+')?'diff-line-add':l.startsWith('-')?'diff-line-remove':'')+'">'+esc(l)+'</div>').join('');modal(p.path,ag(p.agent).name+' · '+p.status+(p.stale?' · file changed since draft':''),'<div class="field-label">Proposed changes</div><pre class="code-preview">'+(p.diff?diff:'No differences')+'</pre><details><summary>Full proposed file</summary><pre class="code-preview">'+esc(p.content)+'</pre></details>'+(p.status==='pending'?'<div class="line"></div><p class="muted">Approval writes this file inside the selected project. Review the complete contents first. Generated code is not run by AI Orchestrator.</p><div class="form-row"><label for="confirmApply">Type APPLY to confirm</label><input id="confirmApply" autocomplete="off"></div><div class="form-actions"><button class="secondary danger" data-action="reject-proposal" data-id="'+id+'">Reject</button><button class="primary" data-action="approve-proposal" data-id="'+id+'" '+(p.stale?'disabled':'')+'>Apply file</button></div>':''));break;}
 case 'approve-proposal':case 'reject-proposal':await api('proposal/decision',{id,decision:name==='approve-proposal'?'approve':'reject',confirm:$('#confirmApply')?.value||''});$('#dialog').close();await refresh();render();toast(name==='approve-proposal'?'File applied.':'Draft rejected.');break;
 case 'test-provider':await checkProvider(id);break;
 case 'test-model':{const j=await api('model/test',{});await refresh();toast('Test queued. View Activity for the result.');nav('activity');break;}
 case 'speak':{if(!('speechSynthesis' in window))throw Error('Speech output is unavailable in this browser.');const voice=speechSynthesis.getVoices().find(v=>v.localService&&v.lang.toLowerCase().startsWith('en'));if(!voice)throw Error('No local English speech voice installed.');const m=chatHistory.find(x=>x.id===id);if(!m)return;const utterance=new SpeechSynthesisUtterance(m.body);utterance.voice=voice;speechSynthesis.cancel();speechSynthesis.speak(utterance);break;}
 }}
document.addEventListener('click',async e=>{const el=e.target.closest('[data-action],[data-nav]');if(!el)return;e.preventDefault();try{if(el.dataset.nav){if(el.dataset.nav==='projects')openProject='';nav(el.dataset.nav)}else await action(el.dataset.action,el)}catch(err){toast(err.message)}});
document.addEventListener('input',e=>{if(e.target.id==='commandQuery'&&$('#commandResults'))$('#commandResults').innerHTML=commandResults(e.target.value)});
document.addEventListener('change',async e=>{try{
 if(e.target.id==='chatProject'){saveComposer();cancelDictation();project=e.target.value;chatFile='';chatMessage='';render()}
 if(e.target.id==='provider'){if($('#ollamaFields'))$('#ollamaFields').hidden=!['ollama','hybrid'].includes(e.target.value);if($('#ovFields'))$('#ovFields').hidden=!['openvino','hybrid'].includes(e.target.value);$('#hybridFields').hidden=e.target.value!=='hybrid'}
 if(e.target.dataset.taskStatus){await api('task/status',{id:e.target.dataset.taskStatus,status:e.target.value});await refresh();render()}
 if(['folderInput','multiInput'].includes(e.target.id))await prepareImport(e.target);
 if(e.target.id==='localFile'&&e.target.files.length){const file=e.target.files[0];if(file.size>200000)throw Error('Maximum file size is 200 KB.');$('#f_path').value=file.name;$('#f_content').value=await file.text()}
 }catch(err){toast(err.message)}});
document.addEventListener('submit',async e=>{
 e.preventDefault();const f=e.target,send=f.querySelector('button[type=submit]');if(send)send.disabled=true;
 try{
 if(f.id==='chatForm'){
 const a=agent,p=project,key=chatKey(a,p),msg=$('#chatText').value.trim();if(!msg)return;
 if(chatBusy(a,p))return;
 const notes=$('#chatNotes').checked,attached=$('#chatFile').value;
 chatSubmissions.add(key);
 try{const j=await api('chat',{agent:a,project:p,message:msg,notes,files:attached?[attached]:[]});lastChatJobs.set(key,j.job);
 if(page==='chat'&&agent===a&&project===p){chatMessage='';$('#chatText').value=''}
 await refresh();if(page==='chat'&&agent===a&&project===p)await loadChat();
 const job=getJob(j.job);toast(job?.status==='queued'?'Waiting for an available worker.':'Request submitted.');}
 finally{chatSubmissions.delete(key);if(page==='chat'){const b=$('#chatForm button[type=submit]');if(b)b.disabled=chatBusy()}}
 }
 else if(f.id==='settingsForm'){const d=Object.fromEntries(new FormData(f));d.max_tokens=Number(d.max_tokens);d.cloud_output_tokens=Number(d.cloud_output_tokens??8192);d.cloud_timeout=Number(d.cloud_timeout??180);d.cloud_retries=Number(d.cloud_retries??1);d.cloud_preflight=!!d.cloud_preflight;d.parallel_cloud=Number(d.parallel_cloud||1);d.cloud_daily_limit=Number(d.cloud_daily_limit);d.cloud_consent=!!d.cloud_consent;d.local_ollama=!!d.local_ollama;await api('settings',d);await refresh();render();toast('Preferences saved.')}
 else if(f.dataset.form){const k=f.dataset.form,d=Object.fromEntries(new FormData(f));if(k==='meeting'){d.participants=new FormData(f).getAll('participants');if(d.participants.length<1||d.participants.length>4)throw Error('Select 1–4 participants, then try again.');d.notes=!!d.notes;d.auto_start=!!d.auto_start}if(k==='proposal/draft'){d.files=new FormData(f).getAll('files');d.notes=!!d.notes}if(k==='project-search'){const hits=await api('project/search?project='+openProject+'&query='+encodeURIComponent(d.query));const html=hits.length?hits.map(x=>'<div class="line"></div><h3>'+esc(x.path)+':'+x.start_line+'–'+x.end_line+'</h3><pre class="code-preview">'+esc(x.snippet)+'</pre>').join(''):'<p class="empty">No matching source found.</p>';modal('Search results','Matches inside this approved project only.',html+'<div class="form-actions"><button class="secondary" data-action="search-code">Search again</button></div>');return}if(k==='run/create')d.manual=!!d.manual;if(k==='run/plan')d.plan=JSON.parse(d.plan);if(k==='run/apply')d.allow_untested=!!d.allow_untested;if(k==='run/verify')d.cycles=Number(d.cycles);if(k==='github/issue')d.number=Number(d.number);if(k==='project/import')d.files=importFiles;const r=await api(k,d);$('#dialog').close();await refresh();
 if(k==='release/approve'){await loadRun();await releaseModal(selectedRun);toast('Release approval recorded.')}else if(k==='release/remember'){toast('Reviewed lesson saved.')}else if(k==='model/evaluate'){nav('governance');toast('Evaluation queued.')}else if(k.startsWith('github/')){render();toast('Read-only evidence saved.')}else if(k==='run/create'){selectedRun=r.id;nav('studio');toast('Engineering run created.')}else if(k.startsWith('run/')){await loadRun();toast('Run updated.')}else if(k==='git/checkpoint'||k==='project/import'){render();toast(k==='git/checkpoint'?'Local commit saved: '+r.sha.slice(0,10):'Imported '+r.count+' files.')}else if(k==='project'){openProject=r.id;nav('projects')}else if(k==='meeting'){nav('meetings');toast(r.planned?'Meeting planned. Open it when ready to start.':'Meeting submitted. Reports will appear here.')}else if(k.startsWith('proposal')){nav('review');toast(k.endsWith('draft')?'Draft submitted; watch Activity.':'Proposal created for review.')}else{render();toast('Saved.')}
 }
 }catch(err){if($('#formError')&&$('#dialog').open)$('#formError').textContent=err.message;else toast(err.message)}finally{if(send)send.disabled=!!(f.id==='chatForm'&&chatBusy())}
});
$('#mobileMenu').onclick=()=>$('#sidebar').classList.toggle('open');
window.addEventListener('hashchange',()=>{const p=location.hash.slice(1);if(p&&p!==page&&['home','team','chat','projects','tasks','notes','meetings','review','activity','settings','study','studio','providers','governance'].includes(p)){if(page==='chat'&&p!=='chat')cancelDictation();page=p;render()}});
window.addEventListener('keydown',e=>{if((e.key==='k'||e.key==='K')&&(e.ctrlKey||e.metaKey)&&state){e.preventDefault();if(!$('#dialog').open)commandPalette();return}if(e.key==='Enter'&&e.target.id==='commandQuery'){e.preventDefault();$('#commandResults')?.querySelector('.command-row')?.click();return}if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&page==='chat'&&$('#chatForm')){$('#chatForm').requestSubmit();e.preventDefault()}});
async function boot(){
 loadAppearance();setAppearance(appearanceId);
 $('#settingsIcon').innerHTML=ico('settings');$('#activityIcon').innerHTML=ico('activity');$('#plusIcon').innerHTML=ico('plus');
 try{await refresh();const initial=location.hash.slice(1);if(['home','team','chat','projects','tasks','notes','meetings','review','activity','settings','study','studio','providers','governance'].includes(initial))page=initial;render();}
 catch(e){$('#main').innerHTML='<div class="empty-center"><h2>Could not open the local workspace</h2><p>'+esc(e.message)+'</p></div>';return}
 scheduleWorkspacePoll();
}
function scheduleWorkspacePoll(){
 // Wait AFTER completion; don't hammer Neon with full-state polling while idle.
 const interval=document.hidden?30000:state?.hosted?(pending().length?3000:12000):1800;
 setTimeout(pollWorkspace,interval);
}
async function pollWorkspace(){
 if(loading||refreshFlight||document.hidden){scheduleWorkspacePoll();return;}
 loading=true;
 try{
  const before=JSON.stringify(state.jobs.map(j=>[j.id,j.status,j.detail])),beforeRuns=JSON.stringify(state.runs);
  await refresh(false);
  if(page==='studio'&&!$('#dialog').open){if(selectedRun)await loadRun();else if(beforeRuns!==JSON.stringify(state.runs))$('#main').innerHTML=studio();}
  const after=JSON.stringify(state.jobs.map(j=>[j.id,j.status,j.detail]));
  if(before!==after){if(page==='chat'){await loadChat();const send=$('#chatForm button[type=submit]');if(send)send.disabled=!!chatBusy();}else if(['home','activity','meetings','review','projects','providers','governance'].includes(page)&&!$('#dialog').open)render();}
 }catch(e){}finally{loading=false;scheduleWorkspacePoll();}

}
boot();
