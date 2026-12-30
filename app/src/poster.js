const chapters = [
 ["overview","研究概覽","Overview"],["method","研究方法","Methodology"],["access","服務缺口","Accessibility"],
 ["feeder","接駁選址","Feeder planning"],["policy","政策模擬","Policy simulation"],["findings","研究發現","Findings"]
];
const chapter=(id,num,name,title)=>`<div class="chapter" id="${id}"><small>${num} / ${name}</small><h2>${title}</h2></div>`;
const plate=(mode,title)=>M?`<figure><canvas data-plate="${mode}" width="480" height="620" role="img" aria-label="${title}"></canvas><figcaption>${title}</figcaption></figure>`:`<p>${L("無地圖資料","Map unavailable")}</p>`;
const e2=()=>src(runOf("P04_E02_metrics.csv"));
const hitAt=sc=>G.reached[sc+"|15|M2_am|all|all"];
const totalPop=G.population["all|all"];
function intro(){
 const hit=hitAt("N1"), gap=totalPop-hit;
 return `<section id="overview" class="hero"><div><small>KAOHSIUNG　/　URBAN MOBILITY</small>
 <h1>${L("捷運蓋好了，<br>城市就真的<br>連通了嗎？","Does a larger metro network make a city more accessible?")}</h1>
 <p>${L("高雄 2034 年目標捷運路網的服務缺口、接駁選址與政策模擬。","Accessibility gaps, feeder allocation and policy simulation for Kaohsiung’s 2034 target network.")}</p>
 <p class="by">${L("劉姮妤　Iris Liu","Iris Liu")}　/　${L("獨立研究","Independent research")}</p>
 <a class="go" href="#context">${L("進入研究","Explore the study")}　↓</a></div>
 <figure><div class="city" role="img" aria-label="${L("高雄住宅區、公車與高架捷運站","Homes, feeder bus and elevated metro in Kaohsiung")}">
 ${[["Rail Network","軌道",15,65],["Walking Access","步行",46,71],["Feeder Service","接駁",73,87],["Accessibility Gap","缺口",73,24]].map(([en,zh,x,y])=>`<span style="left:${x}%;top:${y}%">${L(zh+" · ","")}${en}</span>`).join("")}</div>
 <figcaption>${L("城市交通概念示意 · AI 繪圖","AI-generated")} / Conceptual Illustration</figcaption></figure></section>
 <div class="lead"><div><b>${L("完整建設後，誰仍到不了車站？","Who still cannot reach a station?")}</b>
 <p>N1 · ${L("高雄九區｜週六上午 7–9 時｜步行＋公車｜15 分鐘","Nine districts · Saturday 7–9 am · walk + bus · 15 min")}</p>
 <div class="stripe" style="--share:${pc(hit,totalPop)}"></div>${e2()}</div>
 ${[[n0(hit),L("人可達","people reached")],[n0(gap),L("人未達標","outside limit")],[pc(gap,totalPop),L("缺口比例","gap share")]].map(([v,t])=>`<div><strong>${v}</strong>${t}</div>`).join("")}</div>
 <p class="sub">${L("固定人口的模型估計。黃線東側公車估時偏快，小港林園驗證樣本不足。2034 是假設情境，並非完工承諾。","Fixed-population model estimates. Bus times are optimistic in Yellow Line east. Too few validation trips in Xiaogang–Linyuan. The 2034 scenario is hypothetical.")}</p>
 ${chapter("context","02","NETWORK",L("從家門到月台，還有一段路","The journey starts at home"))}
 <div class="duo"><div><h3>${L("同一座車站，兩種到站結果","One station, two outcomes")}</h3>
 ${[true,false].map(ok=>`<div class="route"><b>${L("住宅","Home")}</b><i class="${ok?"":"miss"}">${ok?L("步行或公車","Walk or bus"):L("超過門檻","Over limit")}</i>◎ ${L("車站","Station")} → ${L("軌道","Rail")}</div>`).join("")}
 <p>${L("沿路網計算居民到最近營運站的時間。新站拉近了距離，但繞路和等車仍會吃掉時間。","We time the trip to the nearest open station. A new stop can narrow the distance while detours and waiting still put it beyond reach.")}</p>
 <p class="sub">${L("北向上，同尺。灰色為九區，深藍為既有站，藍色空心為目標新增站。僅顯示站位，未推畫軌道線形。","North up, common scale. Grey study districts, dark current stops, blue rings for planned stops. Station locations only, no inferred alignments.")}</p>${e2()}</div>
 <div class="pair">${plate("now",N("sc","N0"))}${plate("future",N("sc","N1"))}</div></div>
 ${chapter("method","03","GRAPHICAL ABSTRACT",L("從一段旅程，到一組接駁方案","From individual trips to a feeder plan"))}
 <div class="flow">${diagrams().map(([name,svg,caption],i)=>`<figure><b>${"ABCDE"[i]}　${name}</b><svg viewBox="0 0 180 114" aria-hidden="true">${svg}</svg><p>${caption}</p></figure>`).join("")}</div>
 <details><summary>${L("路徑定義與資料限制","Paths and data limits")}</summary><p>${L("每個統計區比較路網步行與步行轉乘公車到站的時間。公車只納入有週六班表的服務。人口固定於 2024 年 12 月，主設定步速每秒一公尺。先選定方案，再用留出情境評估。","Compare walking with walking plus bus to a station for each statistical zone. Only Saturday timetabled buses enter the model. December 2024 population, base walking speed 1 m/s. Plans are locked before holdout evaluation.")}</p>${e2()}</details>`;
}
function diagrams(){
 const line=(d,c="ink",dash="")=>`<path d="${d}" fill="none" stroke="var(--${c})" stroke-width="3" stroke-dasharray="${dash||"none"}"/>`;
 const dot=(x,y,c="surface")=>`<circle cx="${x}" cy="${y}" r="6" fill="var(--${c})" stroke="var(--ink)"/>`;
 return [
 [L("疊合城市資料","Overlay"),[46,24,2].map((y,i)=>`<g transform="translate(0 ${y})"><path d="M16 34L94 6L164 31L85 61Z" fill="var(--${["line","pale","surface"][i]})" stroke="currentColor"/>${i===2?dot(75,25,"gap")+dot(100,37,"gap")+dot(55,34,"gap"):line("M43 38L96 22L132 34",i?"rail":"ink")}</g>`).join(""),L("人口、站點、公車、道路與九區界線","Population, stops, buses, streets and district boundaries")],
 [L("計算到站時間","Route"),line("M12 78L48 39L83 39","ink","3 4")+line("M83 39L115 81L165 43","rail")+dot(12,78)+dot(83,39,"some")+dot(115,81)+dot(165,43,"rail"),L("步行 → 等待 → 乘車 → 步行到站，與全程步行比較","Walk → wait → ride → walk to station, versus walking alone")],
 [L("辨識缺口","Classify"),Array.from({length:32},(_,i)=>`<rect x="${21+i%8*17}" y="${24+Math.floor(i/8)*17}" width="15" height="15" fill="var(--${i%8<2?"gap":i%8===2?"some":"none"})"/>`).join("")+line("M86 12V102")+dot(86,54),L("對照 N1–N4，區分持續缺口、延後才出現與皆可達","Persistent, delay-only and reached across N1–N4")],
 [L("同預算選線","Allocate"),line("M140 10V105","rail")+line("M18 30L140 76M18 90L140 32","ink","4 5")+line("M18 56H80L140 32","some")+dot(140,32)+dot(140,76)+dot(18,56,"some"),L("從加密、延伸與新接駁中選擇，受車輛小時限制","Select frequency increases, extensions or feeders within vehicle-hours")],
 [L("情境檢驗","Stress test"),[16,44,72,100].map((y,i)=>line("M18 56H60L124 "+y,i<2?"rail":"gap")+dot(124,y)+`<text x="136" y="${y+4}">${["N1","N2–4","H02","H03"][i]}</text>`).join("")+dot(18,56),L("完整建設、單線延後，再檢查留出公車減班與複合延誤等","Full build and delays, then holdouts including bus cuts and joint delays")]
 ];
}
function paintPlates(){
 if(!M)return;
 if(!paths){offs=[];paths=M.zones.map(z=>{const [p,b]=decode(z);offs.push(b);return p});towns=M.town_lines.map(z=>decode(z)[0])}
 const selected=P.contents[S.budget+"|"+S.plan].lines.map(x=>x[2]);
 document.querySelectorAll("[data-plate]").forEach(c=>{
  const g=c.getContext("2d"),mode=c.dataset.plate,local=BUILD.includes(mode)||mode==="persistent";
  let bounds=[0,0,M.width,M.height];
  if(local&&S.area!=="all"){
   const boxes=offs.filter((_,i)=>AREAS[M.corridor[i]+1]===S.area);
   bounds=bounds.map((_,i)=>(i<2?Math.min:Math.max)(...boxes.map(b=>b[i])));
  }
  const [x,y,u,v]=bounds,k=.94*Math.min(c.width/(u-x),c.height/(v-y));
  g.setTransform(k,0,0,k,(c.width-k*(u+x))/2,(c.height-k*(v+y))/2);
  const colors=["gap","some","none"].map(n=>css("--"+n)),grey=css("--line");
  const tile=document.createElement("canvas");tile.width=tile.height=8;
  let ctx=tile.getContext("2d");ctx.strokeStyle=css("--ink");ctx.lineWidth=2;
  ctx.moveTo(0,8);ctx.lineTo(8,0);ctx.stroke();
  const hatch=g.createPattern(tile,"repeat");hatch.setTransform(new DOMMatrix().scale(1/k));
  paths.forEach((p,i)=>{
   const active=local&&(S.area==="all"||AREAS[M.corridor[i]+1]===S.area);
   const z=active?(mode==="persistent"?classOf(i):bit(i,mode,S.tau,S.model)*2):0;
   g.fillStyle=active?colors[z]:grey;g.fill(p,"evenodd");
   if(active&&M.insufficient[i]){g.fillStyle=hatch;g.fill(p,"evenodd")}
  });
  g.strokeStyle=css("--ink");g.lineWidth=1.2/k;towns.forEach(p=>g.stroke(p));
  for(const [id,a,b,f,o] of M.stations){
   if(!+o[BUILD.includes(mode)?BUILD.indexOf(mode):mode==="now"?0:1])continue;
   const pick=mode==="selected"&&selected.includes(id),candidate=["selected","options"].includes(mode)&&P.candidates.includes(id);
   g.beginPath();g.arc(a,b,(pick?8:candidate?6:local?3:4)/k,0,7);
   g.fillStyle=pick?css("--some"):candidate||f?"white":css("--ink");
   g.fill();g.lineWidth=(candidate||f?2.6:1)/k;g.strokeStyle=candidate?css("--ink"):f?"#427993":"white";g.stroke();
  }
 });
}
function persistence(){
 return chapter("persistent","05","PERSISTENCE",L("延後才出現，還是一直存在？","Delay-specific or persistent?"))+
 `<p>${N("area",S.area)} · ${N("group",S.group)} · ${N("model",S.model)} · ${S.tau} min</p>
 <p class="sub">${L("點選廊帶名稱或比例條可聚焦。小圖以綠色標示可達、珊瑚色標示缺口，斜線為公車資料不足。年齡只影響人口統計。情境沒有發生機率。","Choose a corridor bar to focus. Green indicates access, coral a gap, hatching insufficient bus data. Age changes counts only. Scenarios carry no probabilities.")}</p>
 <div class="duo">${plate("persistent",L("N1–N4 缺口類別","N1–N4 gap classes"))}${corridorPart()}</div>
 <div class="atlas">${BUILD.slice(1).map(s=>plate(s,N("sc",s))).join("")}</div>${delayPart()}`;
}
const budgetControl=()=>seg("budget",L("預算（車輛小時）","Budget (vehicle-hours)"),BUDGETS.map(b=>[b,N("budget",b)+" "+P.budgets[b]]));
function feeder(){
 const key=S.budget+"|"+S.plan,plan=P.contents[key],used=Object.values(plan.hours).reduce((a,b)=>a+b,0);
 const gain=P.n1[key]??P.gain["base|"+key+"|N1"];
 return `${chapter("feeder","06","FEEDER PLANNING",L("有限的車輛小時，接到哪些站？","Which stations get feeder service?"))}
 <div class="filters">${budgetControl()}${select("plan",L("方法","Plan"),ALLOWED.plan.map(m=>[m,m+" "+N("method",m)]))}</div>
 <div class="duo"><div class="pair">${plate("options",L("配置前 · 空心黑圈為候選站","Before · black rings are candidates"))}${plate("selected",L("配置後 · 黃色為入選服務終點","After · yellow marks chosen stops"))}</div>
 <div><h3>N1 · 15 min · ${S.plan}</h3><p>${L("九區，週六步行加公車，上午與下午平均。與未加接駁相比，模型估計新增可達人數為","Nine districts, Saturday walking and bus, morning/afternoon mean. Estimated additional people reached over no intervention")}</p>
 <strong class="number">+${n0(gain)}</strong>
 <p>${["under65","65plus"].map(g=>N("group",g)+" +"+n0(P.ages[key+"|"+g])).join("　")}</p>
 <p>${L("入選服務／候選選項","Services chosen / options")}　${plan.lines.length} / ${P.option_count}<br>${L("使用車輛小時","Vehicle-hours used")}　${used} / ${P.budgets[S.budget]}<br>${L("每使用一車輛小時新增可達","Additional people per used vehicle-hour")}　${used?n0(gain/used):"—"}</p>
 <p class="sub">${L("地圖呈現接駁目的站。候選未現勘、未核定，未檢查容量，無逐區介入後覆蓋圖。","Maps show feeder destinations. Options lack field surveys, approval and capacity checks. No post-intervention zone coverage is inferred.")}</p>${src(runOf(S.plan.startsWith("P2")?"P06_E04_metrics.csv":"P05_E03_metrics.csv"))}</div></div>${contentsCard()}`;
}
function focusPolicy(){
 const sc=S.policy;
 return `<div class="filters">${select("policy",L("聚焦比較","Focus scenario"),[...BUILD.slice(1),...HOLD].map(k=>[k,N("sc",k)]))}</div>
 <p>${shown().map(m=>{const value=P.gain[gainKey(m,sc)],hours=Object.values(P.contents[S.budget+"|"+m].hours).reduce((a,b)=>a+b,0);return `<b>${m}</b>　${value==null?L("尚無實驗結果","Not computed"):sg(value)+"　("+n0(value/hours)+" "+L("人／配置車輛小時","people / allocated vehicle-hour")+")"}`}).join("　 · 　")}</p>`;
}
function findings(){
 const data=[
 ["C001",L("完整建設仍留下缺口","Gaps remain after build-out"),[["N1",totalPop-hitAt("N1")],["N0",totalPop-hitAt("N0")]],L("未達標人數。優先核對持續缺口區的班表與步行障礙。","People outside the limit. Check schedules and walking barriers in persistent gaps."),"gap"],
 ["C005",L("新增站點讓更多人可達","More residents reach rail"),[["AM",G.new_access.M2_am],["PM",G.new_access.M2_pm]],L("從 N0 到 N1 新達標人數。用到站時間檢視建設效益。","Newly reached from N0 to N1. Evaluate expansion through travel time to a station."),"none"],
 ["C007",L("增加預算，每小時效益下降","Lower returns at larger budgets"),BUDGETS.map(b=>[P.budgets[b],P.n1[b+"|B4"]/Object.values(P.contents[b+"|B4"].hours).reduce((a,x)=>a+x,0)]),L("B4 各預算每使用車輛小時新增可達人數，早午平均。先查容量再增班。","B4 additional people per used vehicle-hour by budget, AM/PM mean. Check capacity before adding trips."),"rail"]];
 return chapter("findings","08","FINDINGS",L("九區居民的到站機會","Access across nine districts"))+`<p>${L("週六 15 分鐘，步行＋公車。黃線東側估時偏快，小港林園樣本不足。首圖固定上午，第二圖比較早午，末圖固定完整建設。建議仍待現勘。","Saturday, 15 min, walk + bus. Optimistic bus times in Yellow Line east, limited samples in Xiaogang–Linyuan. Morning for the first plot, AM and PM for the second, full build-out for the last. Recommendations need field checks.")}</p>
 <div class="trio">${data.map(([id,title,rows,msg,c])=>`<figure><small>${id}</small><h3>${title}</h3><strong class="number">${n0(rows[0][1])}</strong>${rows.map(([s,x])=>`<div class="mini">${s}<i style="width:${pc(x,c!=="gap"?Math.max(...rows.map(r=>r[1])):totalPop)};background:var(--${c})"></i>${n0(x)}</div>`).join("")}<p>${msg}</p><button data-claim="${id}">${L("研究依據","Evidence")} ↗</button></figure>`).join("")}</div>
 ${chapter("contribution","09","IMPLICATIONS",L("接駁決策的三個檢查點","Three checks before deployment"))}
 <div class="trio">${diagrams().slice(2).map(([title,svg],i)=>`<div><svg viewBox="0 0 180 114">${svg}</svg><h3>${title}</h3>${[L("黃線東側先補旅行時間驗證，小港林園需增加樣本。","Validate travel times in Yellow Line east and sample more trips in Xiaogang–Linyuan."),L("用同預算比較方案，再現勘轉乘距離、道路與車輛容量。","Compare equal budgets, then survey transfers, streets and capacity."),L("先確認延後時能否改派。P2 優勢依賴低可信度地區，H4 僅有條件支持。","Check reassignment rules. P2 depends on low-confidence areas. Support for H4 is conditional.")][i]}</div>`).join("")}</div>
 ${chapter("transparency","10","TRANSPARENCY",L("研究資料與重現","Research materials"))}
 <div class="links"><button data-claim="C001">${L("主張、實驗與限制","Claims, runs and limits")} ↗</button>
 <a href="../docs/DATA_SPEC.md">${L("資料字典","Data dictionary")}</a><a href="../reports/P08_technical_report.md">${L("技術報告","Methods (Chinese)")}</a><a href="../reports/P08_research_brief_en.html">English brief</a><button id="download">${L("下載展示指標","Download metrics")} ↓</button></div>
 <p>${L("建議引用","Suggested citation")} · Iris Liu (2026). MetroLink 2034: From Rail Network Expansion to Seamless Connectivity — Identifying Accessibility Gaps, Feeder Service Allocation, and Policy Simulation for Kaohsiung's Target Metro Network. Independent study, v1.0.0.</p>`;
}

function openEvidence(id){
 const box=document.querySelector("dialog");
 const run=E.runs.find(r=>"run-"+r.id===id);
 const related=E.claims.filter(c=>c.run===run?.id||(run?.experiment==="E04"&&["C009","C010","C011"].includes(c.id))||"claim-"+c.id===id);
 box.innerHTML=half(`<div class="close"><button onclick="this.closest('dialog').close()">× ${L("關閉","Close")}</button>　${D.display_version} · ${L("研究依據","Evidence")}</div>
 <p>${L("目前缺口篩選","Current gap filters")} · ${N("sc",S.sc)} · ${N("area",S.area)} · ${N("model",S.model)} · ${N("group",S.group)} · ${S.tau} min<br>
 ${L("接駁與政策","Allocation and policy")} · N1 / ${S.plan} · ${S.policy} · ${P.budgets[S.budget]} vh · ${S.ptau} min</p>
 <p>${L("固定圖採圖旁條件。切片不另立主張。","Fixed figures use their captions. Slices carry no separate claim.")}</p>${evidenceView()}`);
 if(!box.open)box.showModal();
 const target=document.getElementById(id);
 if(target){
 const files=Object.entries(D.sources).filter(([,r])=>r===run?.id).map(([f])=>`<a href="../docs/evidence/${f}">${f}</a>`).join("<br>");
 const shortcuts=related.map(c=>`<button data-claim="${c.id}">${c.id}</button>`).join(" ");
 if(run)target.insertAdjacentHTML("afterbegin",`<b>${run.experiment}</b>　${shortcuts}<br>${files}<p>${L("相關主張請按編號，適用範圍以主張原文為準。","Select a claim ID for its scope and limitations.")}</p>`);
 target.scrollIntoView({block:"center"});target.classList.add("active");
 }
}
function wirePoster(){
 paintPlates();
 document.querySelector("#download").onclick=()=>{
 const a=document.createElement("a");a.href=URL.createObjectURL(new Blob([JSON.stringify(D.metrics)],{type:"application/json"}));a.download="MetroLink-ui-1.json";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)};
}
document.addEventListener("click",e=>{
 const b=e.target.closest("[data-claim]");if(b)openEvidence("claim-"+b.dataset.claim);
 const a=e.target.closest('a[href^="#"]:not([data-run])');
 if(a){e.preventDefault();const id=a.hash.slice(1);document.getElementById(id).scrollIntoView();history.replaceState(null,"","#"+new URLSearchParams({...S,section:id}))}
});

