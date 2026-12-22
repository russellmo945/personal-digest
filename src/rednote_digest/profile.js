// Rules are evaluated locally so changing a goal never requires a new import.
const themes = {
  DJing:/\bdj(?:ing|s)?\b|打碟|混音|beatmatch/i,
  Music:/music|音乐|音樂|歌曲|歌曲制作/i,
  Cooking:/cook|recipes?|meal prep|kitchen|baking|烹饪|做菜|下厨|做饭|菜谱|厨艺/i,
  Fitness:/fitness|mobility|stretching|yoga|pilates|work ?out|basketball|sports?|strength|stamina|exercise|gym|jump|健身|运动|篮球|体能|训练|肌肉/i,
  Finance:/financ|budget|money|expenses?|spending|saving|invest|理财|省钱|预算|投资|储蓄/i,
  Travel:/travel|vacation|portugal|itinerary|旅行|旅游|葡萄牙/i,
  Outdoors:/hik(e|ing)|trail|outdoors|徒步|登山/i,
  Dining:/restaurant|dining|餐厅|美食/i,
  "Film & TV":/films?|movies?|cinema|\btv\b|电影|追剧/i,
  Technology:/programming|coding|\bai\b|python|machine learning|编程|人工智能/i,
};
function relevance(post,goals){
  const text=[post.title,post.gloss,post.summary].join(" ").toLowerCase();
  const find=topic=>goals.find(g=>themes[topic]?.test(g));
  const fit=(topic,how,indirect=false)=>({goal:find(topic),how,indirect});
  const general=how=>({how});
  const travel=/portugal|porto|南葡|葡萄牙|波尔图/i.test(text);
  if(post.evidence==="Link only")return general("Open the original post to check its contents. No caption was available to match.");
  if(post.topic==="DJing"){
    const tip=/record|录制|录音/.test(text)?
      "Record a short practice mix and listen back for volume jumps or rushed transitions. Check your controller’s outputs before choosing an interface.":
      "Pick one technique from the post and try it on two familiar tracks. Record a short take to compare attempts.";
    return fit(find("DJing")?"DJing":"Music",tip);
  }
  if(post.topic==="Music"){
    if(/\b(?:mix(?:ing)? vocals?|vocal (?:mix|chain|processing))\b/i.test(text))
      return fit("Music","Try one processing step on a short vocal recording and listen for what changes at the same playback level.");
    const pair=/\s[x×]\s|mashup|混搭/.test(text);
    const tip=pair?"Listen for where the two tracks meet. Mark the phrase change, then try a transition with tracks you own.":"Listen for the first strong beat and the next phrase change. Mark both as possible cue points.";
    if(find("Music"))return fit("Music",tip);
    return pair?fit("DJing",tip,true):general(tip);
  }
  if(post.evidence==="No text")return general("There isn’t enough text to suggest a use yet.");
  if(post.topic==="Cooking"){
    let how="Use this dish to practice one technique. Note the timing and what you would change next time.";
    if(/清蒸|steam/.test(text))how="Use this as a steaming reference. Note the fish size and steaming time so you can repeat the texture you like.";
    else if(/清炖|broth/.test(text))how="Practice timing ingredients separately. Add the vegetables later, then compare their texture with the meat when you serve the dish.";
    else if(/拌面|noodles/.test(text))how="Make a small test batch and compare how easily the dough stretches before and after resting. Record which texture makes pulling the noodles easier.";
    return fit("Cooking",how);
  }
  if(post.topic==="Fitness"){
    if(post.moves?.some(m=>m.area==="Mobility & recovery"))
      return fit("Fitness","Use the demonstration as a mobility reference. Record which areas it targets and compare how movements feel across sessions.");
    if(/穿什么|outfit|穿搭/.test(text))
      return fit("Fitness","This can help you plan what to pack for training. There’s no evidence here of a basketball drill or technique lesson.",true);
    if(/投篮|shooting|罚球/.test(text))
      return fit("Fitness","Pick one shooting cue to test during practice. Track makes out of the same number of attempts before and after.");
    if(/篮球|basketball|运球/.test(text))
      return fit("Fitness","Choose one skill from the clip to practice, then check whether you can use it in a game.");
    return fit("Fitness","Compare the movement cues with your current workout and record one difference to review at your next session.");
  }
  if(post.topic==="Finance")return fit("Finance","Identify the cost or financial concept discussed here. Compare it with your own budget and check the assumptions before acting.");
  if(post.topic==="Everyday life" && /💰|cost|省钱|费用/.test(text))
    return fit("Finance","Use this as a prompt to list seasonal driving expenses and check your winter budget for costs you may have missed.",true);
  if(post.topic==="Outdoors"){
    const how=/七悬谷/.test(text)?"Compare the standard and extended Seven Hanging Valleys routes for distance and elevation before choosing one.":"Check route length and elevation to see whether this walk fits your endurance plans.";
    if(find("Outdoors"))return fit("Outdoors",how);
    if(travel && find("Travel"))return fit("Travel",how);
    if(find("Fitness") && !/fitness|体能|endurance|stamina|运动|sports?|work ?out|健身/i.test(find("Fitness")))
      return general(how);
    return fit("Fitness",how+" It could be an outdoor conditioning option.",true);
  }
  if(post.topic==="Dining"){
    const how="Use this to shortlist places to eat in "+(/波尔图|porto/.test(text)?"Porto":"southern Portugal")+". Check current hours and prices before visiting.";
    return travel && find("Travel")?fit("Travel",how):fit("Dining",how);
  }
  if(post.topic==="Travel")return fit("Travel",/一日|one-day/.test(text)?"Group nearby stops to sketch a one-day itinerary with less backtracking.":"Save one place that interests you and check how it fits into a future trip.");
  if(post.topic==="Film & TV")return fit("Film & TV","Use the creator’s impressions to decide what to put on your watchlist.");
  if(post.topic==="Technology")return fit("Technology","Pick one example to reproduce and compare your result with the post.");
  for(const goal of goals){
    const terms=goal.toLowerCase().match(/[a-z]{4,}|[\u4e00-\u9fff]{2,}/g)||[];
    const overlap=terms.find(t=>!["learn","improve","better","more","with","want","about","skills","knowledge","personal"].includes(t)&&text.includes(t));
    if(overlap)return {goal,how:"The post mentions “"+overlap+"”. Review that passage for an example you could apply.",indirect:true};
  }
  return general("No clear connection to your goals yet. Keep this as a reference.");
}

function matchTags(post,tags){
  const evidence=[post.title,post.caption,post.body,post.ocr,post.use_audio===0?"":post.transcript,post.summary].join(" ").toLowerCase();
  const matches=[];
  let tokens;
  for(const tag of tags){
    if(post.evidence==="Link only"||post.evidence==="No text")continue;
    if(/^(basketball|篮球)$/i.test(tag)&&!(/basketball|篮球|投篮|运球|扣篮|上篮|罚球|layups?|dribbling|free throws?/.test(evidence)||post.moves.some(m=>m.area==="Basketball skills")))continue;
    const suggestion=relevance(post,[tag]);
    if(suggestion.goal)matches.push(suggestion);
    else {
      const keyword=tag.toLowerCase();
      const found=/^[a-z0-9]+$/.test(keyword)?(tokens ??= new Set(evidence.split(/[^a-z0-9]+/))).has(keyword):evidence.includes(keyword);
      if(found)matches.push({goal:tag,how:suggestion.how,indirect:true});
    }
  }
  return matches.sort((a,b)=>Number(a.indirect||false)-Number(b.indirect||false));
}


// Shared by the offline document and the live index builder.
function personalize(p, goals){
  p.moves=movementHits(p);
  if(p.moves.length && p.topic==="Other")p.topic="Fitness";
  const matches=matchTags(p,goals);
  p.tags=matches.map(m=>m.goal);
  p.fit=matches[0]||relevance(p,[]);
}

function searchText(p){
  return [p.topic,p.creator,p.caption,p.body,p.transcript,p.ocr,p.gloss,p.summary,
    ...p.moves.flatMap(m=>[m.name,m.area]),...p.tags,p.fit.how].join(" ").toLowerCase();
}
