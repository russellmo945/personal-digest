// Node entry point appended to profile.js and actions.js by catalog.derive.
const batch = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const projections = batch.posts.map(p=>{
  personalize(p,batch.goals);
  const {id,topic,kind,source,tags,fit,moves}=p;
  const features={id,topic,kind,source,tags,fit,moves,facts:actionFacts(p),
    app_link:p.app_link,evidence:p.evidence,videoText:Boolean(p.transcript||p.ocr)};
  if(topic==="Cooking")features.summary=p.summary;
  return [features,searchText(p)];
});
process.stdout.write(JSON.stringify(projections));
