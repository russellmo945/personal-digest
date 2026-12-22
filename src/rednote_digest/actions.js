// Bilingual patterns run against the imported evidence, never against generated advice.
const movementGroups=[
  ["Explosiveness","Compare jump height or distance across sessions to see whether you’re producing more power.",[
    ["Box jumps",/跳箱|箱跳|\bbox jumps?\b/i],["Depth jumps",/跳深|深度跳|\b(?:depth|drop) jumps?\b/i],
    ["Broad jumps",/立定跳远|立定跳遠|\b(?:standing long|broad) jumps?\b/i],
    ["Jump squats",/深蹲跳|蹲跳|\b(?:jump squats?|squat jumps?)\b/i],
    ["Pogo jumps",/踝跳|小跳弹跳|\bpogo (?:hops?|jumps?)\b/i],
    ["Bounds",/跨步跳|跨跳|\bbounding\b/i],["Vertical jumps",/纵跳|縱跳|原地起跳|\bvertical jumps?\b/i]
  ]],
  ["Strength & muscle growth","These lifts can support strength and muscle growth. Log the load and reps so you can compare similar sessions.",[
    ["Squats",/深蹲(?!跳)|\b(?<!jump )squats?\b(?! jumps?)/i],["Deadlifts",/硬拉|硬舉|\bdeadlifts?\b/i],
    ["Split squats",/分腿蹲|\bsplit squats?\b/i],["Lunges",/弓步蹲|箭步蹲|\blunges?\b/i],
    ["Hip thrusts",/臀推|臀桥|\b(?:hip thrusts?|glute bridges?)\b/i],["Calf raises",/提踵|\bcalf raises?\b/i],
    ["Bench press",/卧推|臥推|\bbench press(?:es)?\b/i],["Pull-ups",/引体向上|引體向上|\bpull[ -]?ups?\b/i],
    ["Push-ups",/俯卧撑|伏地挺身|\bpush[ -]?ups?\b/i],["Rows",/(?:杠铃|哑铃|坐姿|绳索)划船|\b(?:barbell|dumbbell|cable) rows?\b/i],
    ["Shoulder press",/推举|推舉|\b(?:overhead|shoulder) press(?:es)?\b/i],["Planks",/平板支撑|\bplanks?\b/i]
  ]],
  ["Acceleration & agility","Compare your first few steps or time the same short distance. This connects speed work to getting past a defender.",[
    ["Sprints",/短跑|冲刺|衝刺|\bsprint(?:s|ing)?\b/i],["Shuttle runs",/折返跑|\bshuttle runs?\b/i],
    ["Defensive slides",/防守滑步|横移滑步|\bdefensive slides?\b/i],["Changes of direction",/变向|變向|\bchanges? of direction\b/i]
  ]],
  ["Basketball skills","Pick one cue to test in practice. Count successful attempts out of ten and check whether it carries over to a game.",[
    ["Free throws",/罚球|罰球|\bfree throws?\b/i],["Jump shots",/跳投|\bjump shots?\b/i],
    ["Shooting",/投篮|投籃|\bshooting drills?\b/i],["Dribbling",/运球|運球|\bdribbl(?:e|ing)\b/i],
    ["Layups",/上篮|上籃|\blay[ -]?ups?\b/i],["Crossovers",/交叉步运球|\bcrossovers?\b/i]
  ]],
  ["Mobility & recovery","Compare one movement with your usual warm-up. Note the area it targets and how easily you can move before and afterward.",[
    ["Dynamic stretching",/\bdynamic\s*stretch(?:es|ing)?\b|动态拉伸/i],
    ["Foam rolling",/\bfoam[ -]?roll(?:ing|er)\b|泡沫轴/i],
    ["Stretching",/\bstretching\b|拉伸/i],
    ["Yoga",/\byoga\b|瑜伽/i],["Pilates",/\bpilates\b|普拉提/i]
  ]],
  ["Endurance","Compare time and perceived effort over the same route to track conditioning.",[
    ["Running",/跑步|慢跑|\b(?:jogging|distance running|running drills?)\b/i],
    ["Jump rope",/跳绳|跳繩|\b(?:jump rope|skipping rope)\b/i],["Cycling",/骑行|騎行|\bcycling\b/i]
  ]]
];

function movementHits(p){
  const text=[p.title,p.caption,p.body,p.transcript && p.use_audio!==0?p.transcript:"",p.ocr].join("\n");
  const hits=[];
  for(const [area,tip,moves] of movementGroups){
    for(const [name,pattern] of moves){
      if(!pattern.test(text))continue;
      if(name==="Stretching"&&hits.some(h=>h.name==="Dynamic stretching"))continue;
      if(name==="Squats" && !pattern.test(text.replace(/\bsplit squats?\b/gi,"")))continue;
      hits.push({area,tip,name});
    }
  }
  return hits;
}

// Record the same pattern matches for live filtering without sending raw evidence.
function actionFacts(post){
  const hits=[];
  actionPlan(post.topic,[post],rx=>hits.push(rx.source));
  return hits;
}

function actionPlan(topic,posts,onMatch){
  const out=[];
  const used=new Set();
  const rest=()=>posts.filter(p=>!used.has(p));
  const put=(label,tip,sources)=>{
    if(!sources.length)return;
    out.push({label,tip,sources});
    for(const p of sources)used.add(p);
  };
  const matches=rx=>posts.filter(p=>{
    if(p.facts)return p.facts.includes(rx.source);
    const found=rx.test([p.title,p.summary,p.body,p.ocr].join(" "));
    if(found && onMatch)onMatch(rx);
    return found;
  });
  if(topic==="DJing"){
    const recording=matches(/record|录制|录音/i);
    put("Record a practice set","Compare the sound from your phone mic with a short recording from the mixer. Listen for clipping and level changes before recording a full set.",recording);
    put("Practice one technique","Pick two familiar tracks. Repeat the transition and compare the timing of the incoming beat.",rest());
  }else if(topic==="Music"){
    const vocals=matches(/\b(?:mix(?:ing)? vocals?|vocal (?:mix|chain|processing))\b/i);
    put("Compare vocal processing","Loop one phrase. Toggle each effect separately at matched volume and listen for changes in clarity and dynamics.",vocals);
    const pairs=matches(/\s[x×]\s|mashup|混搭/i);
    put("Study the track pairing","Listen to the original, count the beats before the change, and note where the second track enters. Use that as a cue-point exercise.",pairs);
    put("Build a practice playlist","Group these tracks by energy. Try sequencing three that feel natural together.",rest());
  }else if(topic==="Links"){
    put("Review saved links","The captions were unavailable. Open the original posts or paste the links again later to retry.",posts);
  }else if(topic==="Fitness"){
    const groups=new Map();
    for(const p of posts){
      for(const hit of p.moves){
        if(!groups.has(hit.area))groups.set(hit.area,{names:new Map(),sources:new Set(),tip:hit.tip});
        const g=groups.get(hit.area);
        g.names.set(hit.name,(g.names.get(hit.name)||0)+1);g.sources.add(p);
      }
    }
    for(const [area,g] of groups){
      const names=[...g.names].map(([name,n])=>n>1?name+" ("+n+" posts)":name);
      put(area,names.join(" · ")+"\n"+g.tip,[...g.sources]);
    }
    const outfits=matches(/穿什么|穿搭|outfit/i);
    put("Training prep","Use the outfit ideas to pack for your next workout. Clothing alone doesn’t tell us what skills the session develops.",outfits);
    if(!groups.size)put("No named drills found","Save a post that names a specific lift, jump or basketball drill to compare how it supports your training goals.",posts);
    else put("Review the training context","Look for cues on form, rest or timing to go with the exercises above.",rest());
  }else if(topic==="Cooking"){
    const rules=[
      [/清蒸|steam/i,"Steaming","Compare the thickness of the fish with the cooking time. Note the texture you get before adding the finishing sauce."],
      [/清炖|broth/i,"Simmering","Separate the cooking times for meat and vegetables. Record when each reaches the texture you want."],
      [/拌面|手拉面|hand.pulled|knead/i,"Dough technique","Compare how easily the dough stretches before and after resting. Save the flour and water amounts with your result."]
    ];
    for(const [rx,label,tip] of rules){
      const found=matches(rx);
      const example=found.find(p=>/minutes|\d+ g of/.test(p.summary));
      const reference=example?.summary.match(/(?:marinates|steaming|simmers)[^.,]{0,50}?\d+(?:–\d+)? minutes|(?:last )?\d+(?:–\d+)? minutes|\d+ g of (?:flour|water)/gi);
      const note=reference?"\nFrom the saved recipe · "+reference.join(" / "):"";
      put(label,(found.length===1?found[0].fit.how:tip)+note,found);
    }
    put("Practice one technique","Pick one dish from these saves. Write down its ingredients, the order of steps and one adjustment to try next time.",rest());
  }else if(topic==="Outdoors"){
    const routes=matches(/七悬|seven hanging/i);
    if(routes.length>1)put("Compare route lengths","Check which Seven Hanging Valleys routes are one-way, extended or round trips. Compare total time and distance before picking a conditioning walk.",routes);
    put("Plan an endurance walk","Choose a route by distance and elevation. Log your walking time and effort so you can compare future outings.",rest());
  }else if(topic==="Travel"){
    const cities=[["Porto",/波尔图|\bporto\b/i],["Lisbon",/里斯本|lisbon/i],["the Algarve",/南葡|lagos|algarve|algar seco/i]];
    for(const [city,rx] of cities){
      const group=matches(rx);
      put("Plan a day in "+city,city==="Lisbon"?"Map the viewpoints first, then order the remaining stops downhill toward the waterfront.":city==="Porto"?"Group the old town and waterfront stops to avoid backtracking. Reserve time for the last stop.":"Pin coastal stops on one map and group nearby viewpoints into a single outing.",group);
    }
    put("Build an itinerary","Choose a starting point and group the closest stops into a half-day route.",rest());
  }else if(topic==="Dining"){
    put("Make a restaurant shortlist","Compare the dishes, prices and reservation notes. Save one first choice and one backup for each destination.",posts);
  }else if(topic==="Film & TV"){
    put("Pick your next watch","Separate films from series and choose one of each. Use the reviews to compare genre and time commitment.",posts);
  }else if(topic==="Finance"){
    const growth=matches(/\btfsa\b|compound interest|复利/i);
    put("Check the comparison","List the starting ages, monthly deposits, time horizons and assumed returns. Hold one input fixed at a time to see what explains the difference.",growth);
    put("Check your budget","List the expenses or concepts these posts discuss. Compare one with your last month of spending and verify assumptions before making changes.",rest());
  }else if(topic==="Technology"){
    put("Test a technique","Choose one example to reproduce. Keep a short note on what worked, what failed and what you would change.",posts);
  }else if(topic==="Everyday life"){
    put("Plan for winter driving","List seasonal costs such as tires and parking. Check current local notices before relying on a saved clip about winter parking.",matches(/冬季|大雪|winter driving/i));
    put("Make a checklist","Pick the most useful reminder from each post and add it to your weekly checklist.",rest());
  }
  if(!out.length)put("Next step",posts.length===1?posts[0].fit.how:"Choose one idea to try this week. Keep a short note on whether it helped and why.",posts);
  return out;
}
