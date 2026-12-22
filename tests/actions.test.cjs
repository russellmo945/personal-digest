const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const js=fs.readFileSync(__dirname+'/../src/personal_digest/actions.js','utf8');
const {movementHits,actionPlan}=vm.runInNewContext(js+'\n({movementHits,actionPlan})');
const post=(body,ocr='',transcript='',use_audio=1)=>{
  const p={body,ocr,transcript,use_audio,fit:{how:'Example'}};
  p.moves=movementHits(p);return p;
};
const a=post('深蹲 跳箱 深蹲','罚球'),b=post('box jumps, sprints','', 'deadlifts',0);
const plans=actionPlan('Fitness',[a,b]);
assert.equal(plans.length,4);
assert.equal(plans.find(x=>x.label==='Explosiveness').sources.length,2);
assert.match(plans.find(x=>x.label==='Explosiveness').tip,/Box jumps \(2 posts\)/);
assert.equal(plans.find(x=>x.label.includes('Strength')).sources.length,1);
assert(!plans.some(x=>x.tip.includes('Deadlifts')));
assert.equal(post('jump squats 深蹲跳').moves.length,1);
assert.equal(post('split squats').moves.length,1);
assert(actionPlan('Fitness',[post('健身穿搭')]).some(x=>x.label==='No named drills found'));
for(const topic of ['Film & TV','Everyday life','Finance','Cooking','Travel','Dining','Other','Technology','Outdoors']){
  const posts=[post('A'),post('B')];
  const groups=actionPlan(topic,posts);
  assert(posts.every(p=>groups.some(x=>x.sources.includes(p))));
}
console.log('Action and movement tests passed');
const mobility=post('#stretching #yoga','', 'Try a dynamic stretch');
const routine=actionPlan('Fitness',[mobility,post('Foam rolling for basketball')]);
assert.equal(routine[0].label,'Mobility & recovery');
assert.equal(routine[0].sources.length,2);
assert.match(routine[0].tip,/Dynamic stretching/);
assert.match(routine[0].tip,/Foam rolling/);

// Cached action features must preserve the plan for a whole group and subsets.
const {actionFacts}=vm.runInNewContext(js+'\n({actionFacts})');
for(const [topic,texts] of Object.entries({
  Fitness:["box jumps and deadlifts","workout outfit","shooting drills","practice"],
  Cooking:["steaming for 15 minutes","清炖 broth","knead dough","cook"],
  Outdoors:["七悬","seven hanging","hiking"],
  Travel:["Porto","lisbon","algarve","trip"],
  Music:["vocal processing","mashup","piano"],
  DJing:["record","mix"],
  Finance:["compound interest","budget"],
  "Everyday life":["winter driving","drive"]
})){
  const full=texts.map((body,id)=>({...post(body),id,topic,summary:body}));
  const cached=full.map(p=>({id:p.id,moves:p.moves,fit:p.fit,facts:actionFacts(p),
    summary:topic==="Cooking"?p.summary:undefined}));
  const plan=posts=>JSON.stringify(actionPlan(topic,posts).map(a=>[a.label,a.tip,a.sources.map(p=>p.id)]));
  for(let i=0;i<full.length;i++)assert.equal(plan(cached.slice(i)),plan(full.slice(i)),topic);
}

// Topic filters use the saved profile, including custom tags and overlapping matches.
const html=fs.readFileSync(__dirname+'/../src/personal_digest/report.html','utf8');
assert(!html.includes('id="goal"'));
const filtersJS=html.slice(html.indexOf('function interestFilters('),html.indexOf('let searchGeneration'));
const {interestFilters,matchesInterest}=vm.runInNewContext(filtersJS+'\n({interestFilters,matchesInterest})');
const saves=[
  {topic:'Travel',tags:[]},
  {topic:'Outdoors',tags:['Fitness']},
  {topic:'Fitness',tags:['Fitness','Basketball']},
  {topic:'Other',tags:['陶瓷']}
];
const filters=interestFilters(saves,['Basketball','Fitness','陶瓷','Music']);
assert.deepEqual(Array.from(filters,f=>[f.label,f.count]),[
  ['All topics',4],['Basketball',1],['Fitness',2],['陶瓷',1],['Music',0],['Other',1]
]);
for(const f of filters)assert.equal(saves.filter(p=>matchesInterest(p,f.key)).length,f.count);
assert.deepEqual(saves.filter(p=>matchesInterest(p,null)),[saves[0]]);
assert.deepEqual(Array.from(interestFilters([saves[0]],[]),f=>f.label),['All topics','Other']);
assert.equal(interestFilters([{tags:['Other']}],['Other'])[1].label,'Other (interest)');
console.log('Interest filter tests passed');

// Daily picks rotate by topic, preserve all sources, and respect filtered lists.
const {featuredIdeas}=vm.runInNewContext(
  html.slice(html.indexOf('function featuredIdeas('),html.indexOf('function showFeature('))+'\n({featuredIdeas})'
);
const direct={fit:{goal:'Music'}}, unrelated={fit:{}};
const groups=[
  {label:'Travel',plan:[{sources:[unrelated]}]},
  {label:'Music',plan:[{sources:[direct]},{sources:[direct]}]},
  {label:'DJing',plan:[{sources:[direct]}]}
];
const day1=featuredIdeas(groups,'2026-12-21'),day2=featuredIdeas(groups,'2026-12-22');
assert.notEqual(day1[0].topic,day2[0].topic);
assert.equal(day1.length,4);
assert.equal(day1.at(-1).topic,'Travel');
assert.equal(featuredIdeas(groups,null)[0].topic,'Music');
assert.equal(featuredIdeas(groups.slice(0,1),'2026-12-21')[0].action.sources[0],unrelated);
assert.equal(featuredIdeas([],null).length,0);
console.log('Daily suggestion tests passed');
