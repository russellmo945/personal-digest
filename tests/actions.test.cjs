const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const js=fs.readFileSync(__dirname+'/../src/rednote_digest/actions.js','utf8');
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
