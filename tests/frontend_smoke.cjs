// Static view-generation smoke test. This does not replace a real browser render test.
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict'), path=require('node:path');
const code=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8').replace(/\nboot\(\);\s*$/,'\n');
const nodes=new Map();
const node=s=>{if(!nodes.has(s))nodes.set(s,{innerHTML:'',textContent:'',dataset:{},focus(){this.focused=true},classList:{add(){},remove(){},toggle(){}},showModal(){this.open=true}});return nodes.get(s)};
const local=new Map();
const ctx=vm.createContext({console,localStorage:{setItem(k,v){local.set(k,v)},getItem(k){return local.get(k)}},document:{querySelector:node,querySelectorAll:()=>[],addEventListener(){},body:node('body')},window:{addEventListener(){}},setTimeout(){},clearTimeout(){},setInterval(){},location:{hash:''}});
vm.runInContext(code,ctx);
vm.runInContext(`
state={settings:{name:'<Venkey>',theme:'light',provider:'none',model:'qwen3:4b',model_path:'',device:'CPU',max_tokens:768},agents:[
...['coordinator','professor','planner','career','organizer','researcher','manager','architect','designer','frontend','backend','ai','qa','devops'].map((id,i)=>({id,name:id,group:i<1?'Operations':i<6?'Learning':'Engineering',initials:id.slice(0,2),color:'#627c70'}))],
tasks:[{id:'1',title:'<script>danger</script>',owner:'professor',project:'p',status:'todo',priority:'normal',due:'',created:'2026-12-26'}],
projects:[{id:'p',name:'Data project',brief:'A project',created:'2026-12-26'}],notes:[],meetings:[],proposals:[],jobs:[],activity:[],study:[],runs:[{id:'r',project:'p',goal:'Build project',stack:'python',status:'draft_review',detail:'Staged'}]};
`,ctx);
for(const view of ['home','team','chat','projects','tasks','notes','meetings','review','activity','settings','study','studio','providers','governance']){
 const html=vm.runInContext(view+'()',ctx);
 assert.ok(html.includes('class='),view+' view failed');
 assert.ok(!html.includes('<script>danger</script>'),view+' did not escape user content');
}
vm.runInContext("openProject='p';",ctx);
assert.ok(vm.runInContext("projectDetail(state.projects[0])",ctx).includes('Project files'));
vm.runInContext("taskModal('p');meetingModal('p');studyModal();",ctx);
assert.ok(nodes.get('#dialogBody').innerHTML.includes('Save progress'));
const run={id:'r',project:'p',goal:'<script>run</script>',stack:'python',status:'draft_review',detail:'Review',requirements:'req',design:'design',plan:[{}],steps:[{position:0,role:'backend',path:'app.py',instruction:'Implement',depends:[],status:'done',attempts:1,detail:'parsed'}],drafts:[{path:'app.py',role:'backend',size:20}],events:[],review:'QA notes',test_report:{}};
ctx.fixture=run;
const studio=vm.runInContext('studioDetail(fixture)',ctx);
assert.ok(studio.includes('Review &amp; apply'));assert.ok(studio.includes('Run isolated tests'));assert.ok(studio.includes('drafted'));assert.ok(!studio.includes('<script>run</script>'));
vm.runInContext("activeRun=fixture;planModal();",ctx);assert.ok(nodes.get('#dialogBody').innerHTML.includes('Validate and save'));
vm.runInContext("importModal();gitModal();newRunModal('p')",ctx);assert.ok(nodes.get('#dialogBody').innerHTML.includes('Create run'));
// New interface: dynamic real state, local theme persistence, search/filter/connection feedback.
vm.runInContext("state.inference={providers:[{id:'groq',label:'Groq',model:'openai/gpt-oss-120b',configured:true,status:'configured',calls:2,limit:30},{id:'nvidia',label:'NVIDIA',configured:false,status:'disabled',calls:0,limit:30}],recent:[],used:2,limit:60,consent:true};state.settings.provider='hybrid';",ctx);
const hero=vm.runInContext('home()',ctx);
assert.ok(hero.includes('command-hero'));assert.ok(hero.includes('Configured providers'));assert.ok(hero.includes('Start engineering'));
const cards=vm.runInContext('providers()',ctx);
assert.ok(cards.includes('Test enabled providers'));assert.ok(cards.includes('openai/gpt-oss-120b'));
vm.runInContext("pendingProviderTests.add('groq')",ctx);
assert.ok(vm.runInContext('providers()',ctx).includes('Contacting provider…'));
vm.runInContext("pendingProviderTests.delete('groq');providerTestResults.set('groq',{status:'error',detail:'Rate limited <unsafe>'});providerFilter='enabled'",ctx);
const filtered=vm.runInContext('providers()',ctx);
assert.ok(filtered.includes('Rate limited &lt;unsafe&gt;'));assert.ok(!filtered.includes('provider-nvidia'));
assert.ok(vm.runInContext("commandResults('data project')",ctx).includes('data-kind="project"'));
assert.ok(vm.runInContext("commandResults('not-existing')",ctx).includes('No matching'));
vm.runInContext("setAppearance('mint');appearanceModal()",ctx);
assert.equal(local.get('nexus-appearance'),'mint');assert.equal(nodes.get('body').dataset.appearance,'mint');
assert.ok(nodes.get('#dialogBody').innerHTML.includes('Mint studio'));
vm.runInContext("setAppearance('invalid')",ctx);
assert.equal(local.get('nexus-appearance'),'mint');
vm.runInContext("state.chat_jobs=[{job:'busy-agent',agent:'professor',project:'',status:'running'}];state.jobs=[{id:'busy-agent',status:'running'}];agent='professor';project='';",ctx);
assert.ok(vm.runInContext("chatBusy()",ctx));
assert.ok(vm.runInContext("chat()",ctx).includes('chat-live running'));
vm.runInContext("agent='backend'",ctx);
assert.equal(vm.runInContext('chatBusy()',ctx),false);
assert.ok(vm.runInContext("hybridSettings(state.settings)",ctx).includes('Parallel cloud jobs and draft tasks'));
const recoverySettings=vm.runInContext("hybridSettings(state.settings)",ctx);
assert.ok(recoverySettings.includes('Cloud output token ceiling'));
assert.ok(recoverySettings.includes('Cloud timeout ceiling'));
assert.ok(recoverySettings.includes('Extra attempts per provider'));
assert.ok(recoverySettings.includes('cloud_preflight'));
vm.runInContext("state.inference.used=60;state.inference.limit=60;providerFilter='all'",ctx);
assert.ok(vm.runInContext("providers()",ctx).includes('Daily budget exhausted'));
assert.equal(vm.runInContext("testEligible(state.inference.providers[0],state.inference)",ctx),false);
console.log('36 frontend view/interaction checks passed (mock DOM; no visual validation).');
// Hosted OpenVINO: paths and device selectors must never be exposed to tenants.
vm.runInContext(`state.hosted=true;state.settings.provider='openvino';state.settings.provider_order='openvino,groq';
state.inference={providers:[{id:'openvino',label:'OpenVINO (server)',model:'Server OpenVINO · GPU',configured:true,status:'configured',source:'local',calls:0,limit:0}],recent:[],used:0,limit:0,consent:false};`,ctx);
const hosted=vm.runInContext('settings()',ctx);
assert.ok(hosted.includes('OpenVINO · server GPU / CPU / NPU'));
assert.ok(!hosted.includes('name="model_path"'));
assert.ok(!hosted.includes('name="device"'));
assert.ok(vm.runInContext('testEligible(state.inference.providers[0],state.inference)',ctx));
assert.ok(vm.runInContext('providers()',ctx).includes('AI attempts today'));
vm.runInContext('state.settings.provider="hybrid";state.settings.provider_order="groq"',ctx);
assert.equal(vm.runInContext('testEligible(state.inference.providers[0],state.inference)',ctx),false);
console.log('6 hosted OpenVINO frontend checks passed (mock DOM).');
// Hosted remote GPU: only usage/status is visible, not endpoint credentials.
vm.runInContext(`state.hosted=true;state.settings.provider='hybrid';state.settings.provider_order='remote,groq,openvino';
state.inference={providers:[{id:'remote',label:'Cloud GPU (server)',model:'fixture-model',configured:true,status:'configured',source:'remote',calls:2,limit:0,pool_used:3,pool_limit:100}],recent:[],used:2,limit:0,consent:true};providerFilter='all';`,ctx);
assert.ok(vm.runInContext('settings()',ctx).includes('Cloud GPU'));
assert.ok(!vm.runInContext('settings()',ctx).includes('name="remote_url"'));
assert.ok(vm.runInContext('providers()',ctx).includes('Global GPU attempts (UTC)'));
assert.ok(vm.runInContext('providers()',ctx).includes('3 / 100'));
assert.ok(vm.runInContext('testEligible(state.inference.providers[0],state.inference)',ctx));
vm.runInContext('state.inference.consent=false',ctx);
assert.equal(vm.runInContext('testEligible(state.inference.providers[0],state.inference)',ctx),false);
vm.runInContext('state.inference.consent=true;state.inference.providers[0].status="budget exhausted"',ctx);
assert.equal(vm.runInContext('testEligible(state.inference.providers[0],state.inference)',ctx),false);
console.log('7 hosted remote GPU frontend checks passed (mock DOM).');
