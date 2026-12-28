"use strict";
const $=id=>document.getElementById(id);
let csrf="";
const msg=(text,error=false)=>{$("message").textContent=text;$("message").classList.toggle("error",error)};
async function request(path,body){
  const response=await fetch(path,body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Nexus-Token":csrf},body:JSON.stringify(body)});
  const data=await response.json();
  if(response.status===401&&path!=="/auth/login"){location.assign("/login");throw Error("Login required.");}
  if(!response.ok)throw Error(data.error||"Request failed");
  return data;
}
if($("passwordToggle")){
  const toggle=$("passwordToggle"),password=$("loginPassword");
  toggle.addEventListener("click",()=>{
    const show=password.type==="password";
    password.type=show?"text":"password";
    toggle.textContent=show?"Hide":"Show";
    toggle.setAttribute("aria-pressed",String(show));
    toggle.setAttribute("aria-label",show?"Hide password":"Show password");
  });
}
if($("login"))$("login").addEventListener("submit",async e=>{
  e.preventDefault();
  const f=e.currentTarget,b=f.querySelector('button[type="submit"]'),label=$("signInLabel");
  if(b.disabled)return;
  b.disabled=true;
  b.setAttribute("aria-busy","true");
  if(label)label.textContent="Signing in…";
  msg("");
  try{
    await request("/auth/login",Object.fromEntries(new FormData(f)));
    location.assign("/");
  }catch(err){
    msg(err instanceof SyntaxError||err instanceof TypeError?"Unable to connect. Check that AI Orchestrator is running and try again.":err.message,true);
    b.disabled=false;
    b.removeAttribute("aria-busy");
    if(label)label.textContent="Sign in";
  }
});
async function load(){
  const data=await request("/api/account");csrf=data.token;$("accountName").textContent="Signed in as "+data.name;
  const q=data.quota;
  if(q&&$("quotaGrid")){
    $("adminLink").hidden=q.role!=="admin";
    $("accountName").textContent="Signed in as "+data.name+" · "+(q.role==="admin"?"Administrator":"Regular user");
    const grid=$("quotaGrid");grid.replaceChildren();
    for(const [k,label] of Object.entries({inference:"AI attempts",shared:"Shared attempts",project:"Projects",chat:"Chats",meeting:"Meetings"})){
      const e=document.createElement("div");e.className="account-metric";
      const title=document.createElement("span");title.textContent=label;
      const value=document.createElement("strong");const limit=q.limits[k];value.textContent=q.used[k]+" / "+(limit===null?"No cap":limit);
      const track=document.createElement("div");track.className="account-track";const fill=document.createElement("div");fill.style.width=(limit===null?0:limit===0?100:Math.min(100,q.used[k]/limit*100))+"%";track.append(fill);
      e.append(title,value,track);grid.append(e);
    }
    $("sharedOptin").elements.enabled.checked=q.use_shared;
    $("sharedStatus").textContent=(q.shared_enabled?"Shared pool enabled.":"The administrator has not enabled shared inference.")+" Your concurrent work limit: "+q.limits.parallel+".";
  }
  $("providers").replaceChildren();
  for(const p of data.providers){
    const f=document.createElement("form");f.className="provider";
    const h=document.createElement("h2");h.textContent=p.id.toUpperCase();f.append(h);
    function input(label,name,type,value){
      const l=document.createElement("label");l.textContent=label;
      const i=document.createElement("input");i.name=name;i.type=type;
      if(type==="checkbox")i.checked=value;else i.value=value;
      l.append(i);f.append(l);return i;
    }
    const key=input(p.has_key?"API key (saved; leave blank to retain)":"API key","key","password","");key.autocomplete="new-password";
    input("Model ID","model","text",p.model);
    const limit=input("Daily request limit (0 = no app cap)","daily_limit","number",p.daily_limit);limit.min=0;limit.max=100000;limit.required=true;
    input("Enabled","enabled","checkbox",p.enabled);
    const actions=document.createElement("div");actions.className="actions";
    const save=document.createElement("button");save.textContent="Save connection";
    const remove=document.createElement("button");remove.type="button";remove.textContent="Remove key";actions.append(save,remove);f.append(actions);
    async function update(config){
      save.disabled=remove.disabled=true;
      try{await request("/api/account",{provider:p.id,config});await load();msg("Provider settings saved.")}
      catch(e){msg(e.message,true)}finally{save.disabled=remove.disabled=false}
    }
    f.addEventListener("submit",e=>{e.preventDefault();const d=Object.fromEntries(new FormData(f));update({key:d.key,model:d.model,enabled:!!d.enabled,daily_limit:Number(d.daily_limit)})});
    remove.addEventListener("click",()=>update({remove:true}));$("providers").append(f);
  }
}
if($("providers")){load().catch(e=>msg(e.message,true));$("logout").addEventListener("click",async()=>{try{await request("/auth/logout",{});location.assign("/login")}catch(e){msg(e.message,true)}})}

if($("sharedOptin"))$("sharedOptin").addEventListener("submit",async e=>{
  e.preventDefault();const f=e.currentTarget;const b=f.querySelector("button");b.disabled=true;
  try{await request("/api/account",{use_shared:f.elements.enabled.checked});await load();msg("Sharing preference saved.")}catch(e){msg(e.message,true)}finally{b.disabled=false}
});

if($("passwordForm"))$("passwordForm").addEventListener("submit",async e=>{
  e.preventDefault();const f=e.currentTarget,b=f.querySelector("button");b.disabled=true;
  try{await request("/api/account/password",Object.fromEntries(new FormData(f)));location.assign("/login")}catch(e){msg(e.message,true)}finally{b.disabled=false}
});
