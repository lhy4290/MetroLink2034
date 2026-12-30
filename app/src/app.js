"use strict";
const D = JSON.parse(document.getElementById("data").textContent), G = D.gap, P = D.plans, M = D.map, E = D.evidence;
const AREAS = ["all", "gangshan_luzhu", "yellow_east", "xiaogang_linyuan"], TAUS = [10, 15, 20, 30], BUILD = ["N0", "N1", "N2", "N3", "N4"];
const HOLD = ["H01", "H02", "H03", "H05"], MODELS = ["M1", "M2_am", "M2_pm"], BUDGETS = ["low", "mid", "high"], METHODS = ["B4", "P2", "B3", "P2-M"];
const COLOR = { B4: "--b4", P2: "--p2", B3: "--b3", "P2-M": "--p2m" };
const T = {
  tabs: { gap: ["路網與缺口", "Network and gaps"], plans: ["接駁方案與穩健性", "Feeder plans and robustness"], evidence: ["研究證據", "Research evidence"] },
  area: { all: ["九區合計", "All nine districts"], gangshan_luzhu: ["岡山路竹", "Gangshan–Luzhu"], yellow_east: ["黃線東側（低可信度）", "Yellow Line east (low confidence)"], xiaogang_linyuan: ["小港林園（驗證樣本不足）", "Xiaogang–Linyuan (too few validation trips)"] },
  sc: { N0: ["N0 現況", "N0 Today"], N1: ["N1 完整建設", "N1 Full build-out"], N2: ["N2 黃線延後", "N2 Yellow Line delayed"], N3: ["N3 岡山路竹線 2B 延後", "N3 Gangshan–Luzhu phase 2B delayed"], N4: ["N4 小港林園線延後", "N4 Xiaogang–Linyuan Line delayed"], H01: ["H01 2A、2B 都延後", "H01 Phases 2A and 2B delayed"], H02: ["H02 公車班距拉長 25%", "H02 Bus headways 25% longer"], H03: ["H03 黃線、小港林園線延後", "H03 Yellow and Xiaogang–Linyuan delayed"], H05: ["H05 只有 2A 通車", "H05 Only phase 2A opens"] },
  model: { M1: ["只算步行", "Walking only"], M2_am: ["步行加公車，上午 7–9 時", "Walking and bus, 7–9 am"], M2_pm: ["步行加公車，下午 1–3 時", "Walking and bus, 1–3 pm"] },
  group: { all: ["所有居民", "All residents"], under65: ["未滿 65 歲", "Under 65"], "65plus": ["65 歲以上", "65 and over"] },
  method: { B0: ["無介入", "No new service"], B1: ["人口優先", "Population first"], B2: ["缺口優先", "Gap first"], B3: ["貪婪法", "Greedy"], B4: ["只針對完整建設最佳化", "Optimised for full build-out only"], P2: ["針對黃線延後的保險", "Insurance against a Yellow Line delay"], "P2-M": ["對照：最差效益最大", "Comparison: best worst-case gain"], P1_x2: ["65 歲以上權重 2 倍", "Weight 2 for age 65+"], P1_x4: ["65 歲以上權重 4 倍", "Weight 4 for age 65+"], P1_x8: ["65 歲以上權重 8 倍", "Weight 8 for age 65+"] },
  budget: { low: ["低", "Low"], mid: ["中", "Medium"], high: ["高", "High"] },
  type: { I1_full: ["加密既有路線（全線）", "More trips on an existing route"], I1_section: ["加密既有路線（區間）", "More trips on part of a route"], I2: ["延伸既有路線", "Extended existing route"], I3: ["新接駁", "New feeder"] },
  town: { "岡山區": "Gangshan", "路竹區": "Luzhu", "阿蓮區": "Alian", "湖內區": "Hunei", "鳥松區": "Niaosong", "仁武區": "Renwu", "鳳山區": "Fengshan", "小港區": "Xiaogang", "林園區": "Linyuan" },
  sev: { "高": "High", "中": "Medium", "低": "Low" }
};
const S = { policy:"N1", view: "gap", lang: "zh", sc: "N1", tau: 15, model: "M2_am", area: "all", group: "all", map: "scenario", budget: "mid", ptau: 15, extra: "", plan: "P2" };
const ALLOWED = { policy:[...BUILD.slice(1),...HOLD], view: Object.keys(T.tabs), lang: ["zh", "en"], sc: [...BUILD, ...HOLD], tau: TAUS, model: MODELS, area: AREAS, group: Object.keys(T.group), map: ["scenario", "class"], budget: BUDGETS, ptau: TAUS, extra: ["", "B3", "P2-M", "B3,P2-M"], plan: Object.keys(T.method).filter(m => m !== "B0") };
const L = (zh, en) => S.lang === "zh" ? zh : en, N = (k, v) => T[k][v][S.lang === "zh" ? 0 : 1];
const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
// Halves go to the even number, as in the reports.
const round = x => { const f = Math.floor(x), d = x - f; return d > .5 || (d === .5 && f % 2) ? f + 1 : f; }, n0 = x => round(x).toLocaleString("en-US").replace("-", "−"), sg = x => (round(x) > 0 ? "+" : "") + n0(x);
const pc = (a, b) => (100 * a / b).toFixed(1) + "%", span = r => L(`${n0(r[0])} 至 ${n0(r[1])}`, `${n0(r[0])} to ${n0(r[1])}`);
// Every number that comes from a source table carries its key, so scripts/check_p07.py can compare the page with the tables.
const v = (key, x, f = n0) => `<span data-v="${esc(key)}">${f(x)}</span>`;
const src = run => `<a class="src" href="#run-${run}" data-run="${run}">${L("研究依據", "Evidence")} ↗ ${run.split("_")[0]}</a>`;
const runOf = file => D.sources[file];
const empty = (what, have) => `<div class="empty" data-empty="1"><b>${L("沒有計算這個組合。", "This combination was not computed.")}</b> ${what} ${have}</div>`;
const select = (key, label, options) => `<label>${label}<select data-key="${key}">${options.map(([k, t]) => `<option value="${k}"${String(S[key]) === String(k) ? " selected" : ""}>${esc(t)}</option>`).join("")}</select></label>`;
const seg = (key, label, options) => `<div class="field"><span>${label}</span><div class="seg" role="group" aria-label="${esc(label)}">${options.map(([k, t]) => `<button type="button" data-key="${key}" data-value="${k}" aria-pressed="${String(S[key]) === String(k)}">${esc(t)}</button>`).join("")}</div></div>`;
const taus = () => TAUS.map(t => [t, L(`${t} 分鐘`, `${t} min`)]);
const table = (head, rows, left = 1) => `<div class="scroll"><table><thead><tr>${head.map((h, i) => `<th scope="col"${i < left ? ' class="l"' : ""}>${h}</th>`).join("")}</tr></thead><tbody>${rows.map(r => `<tr>${r.map((c, i) => `<td${i < left ? ' class="l"' : ""}>${c}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;

/* ---------- screen 1 ---------- */
function gapView() {
  const key = `${S.sc}|${S.tau}|${S.model}|${S.area}|${S.group}`, hit = G.reached[key], pop = G.population[`${S.area}|${S.group}`], hold = HOLD.includes(S.sc);
  const kind = S.model === "M1" ? "M1" : "M2", rg = G.range[`${S.sc}|${kind}|${S.area}|${S.group}`];
  const only = L("留出情境只有 15 分鐘、步行加公車的人數。", "Holdout scenarios only have counts for 15 minutes, walking and bus.");
  let h = `<h2 class="question">${L("哪些地方到不了車站？", "Where is a station out of reach?")}</h2><p class="sub">${L("達標：在門檻時間內能到最近的營運捷運或輕軌站。缺口：到不了。", "Reached: the nearest operating metro or light-rail station is within the time limit. Gap: it is not.")}</p>
  <div class="filters">${select("sc", L("情境", "Scenario"), [...BUILD, ...HOLD].map(k => [k, N("sc", k) + (HOLD.includes(k) ? L("（留出）", " (holdout)") : "")]))}${seg("tau", L("時間門檻", "Time limit"), taus())}${select("model", L("交通方式", "Travel"), MODELS.map(k => [k, N("model", k)]))}${select("area", L("廊帶", "Corridor"), AREAS.map(k => [k, N("area", k)]))}${select("group", L("年齡", "Age"), Object.keys(T.group).map(k => [k, N("group", k)]))}</div>`;
  h += `<div class="two"><section class="card"><h2>${S.map === "class" ? L("缺口類別", "Gap classes") : esc(N("sc", S.sc))}</h2>${seg("map", L("地圖內容", "Map shows"), [["scenario", L("所選情境", "Selected scenario")], ["class", L("缺口類別（N1–N4）", "Gap classes (N1–N4)")]])}${mapPart(hold)}</section>`;
  h += `<div><section class="card"><h2>${L("人數", "People")}</h2><p class="sub">${esc(N("sc", S.sc))}｜${esc(N("area", S.area))}｜${esc(N("group", S.group))}｜${esc(N("model", S.model))}｜${S.tau} ${L("分鐘", "min")}</p>`;
  if (hit === undefined) h += empty(only, "");
  else {
    h += `<div class="stats"><div><div class="big">${v("reached|" + key, hit)}</div>${L("人達標", "people reached")}（${pc(hit, pop)}）</div><div><div class="big">${v("gap|" + key, pop - hit)}</div>${L("人有缺口", "people in the gap")}（${pc(pop - hit, pop)}）</div></div>`;
    h += S.tau === 15 && rg ? `<p>${L("達標人數檢查範圍", "Range of people reached")}：${v(`range|${S.sc}|${kind}|${S.area}|${S.group}`, rg, span)}<br><span class="sub">${L("行車時間 ±10% 與未來站址平移 100、250 公尺，共 11 種設定", "11 settings: running times ±10% and future stations shifted by 100 or 250 m")}${kind === "M2" ? L("，含上午與下午。", ", morning and afternoon.") : L("。", ".")}</span></p>` : `<p class="sub">${L("檢查範圍只算過 15 分鐘門檻。", "The range was only computed for the 15-minute limit.")}</p>`;
    h += src(hold ? runOf("P06_E04H_metrics.csv") : runOf("P04_E02_metrics.csv"));
  }
  h += `</section></div></div>${persistence()}`;
  return h + `<div class="note"><p>${L("<b>黃線東側</b>的公車結果可信度低：行程驗證未達門檻，模型偏快。<b>小港林園</b>的驗證樣本太少。兩區請對照「只算步行」。", "<b>Yellow Line east</b>: bus results have low confidence because trip validation missed its limit and the model runs fast. <b>Xiaogang–Linyuan</b> has too few validation trips. Compare both with walking only.")}</p><p>${L("沒有週六班表的公車路線不計入，因此部分缺口居民實際上可能有公車可搭。", "Bus routes without a Saturday timetable are not counted, so some residents in the gap may in fact have a bus.")}</p></div>`;
}
function mapPart(hold) {
  if (!M) return `<div class="empty" data-empty="map"><b>${L("缺少地圖資料。", "Map data are missing.")}</b> ${L("地圖需要 E02 執行的輸出與原始界線檔，這些檔案不在 Git 裡。放回 <code>runs/</code> 與 <code>data/</code> 後，執行 <code>python -m metrolink.app</code> 重新產生頁面。其他數字不受影響。", "The map needs the output of the E02 run and the raw boundary file, which are not in Git. Restore <code>runs/</code> and <code>data/</code>, then run <code>python -m metrolink.app</code>. The other figures are not affected.")}</div>`;
  if (S.map === "scenario" && hold) return empty(L("留出情境只有總人數，沒有地圖。", "Holdout scenarios have totals only, no map."), L("可選 N0–N4。", "Choose N0–N4."));
  const items = S.map === "class" ? [["--gap", L("完整建設後仍有缺口", "Gap even with full build-out")], ["--some", L("只在某條線延後時有缺口", "Gap only if a line is delayed")], ["--none", L("N1–N4 都沒有缺口", "No gap in N1–N4")]] : [["--gap", L("有缺口", "Gap")], ["--none", L("達標", "Reached")]];
  return `<div class="legend">${items.map(([c, t]) => `<span><i class="k" style="background:var(${c})"></i>${t}</span>`).join("")}<span><i class="k hatch"></i>${L("資料不足：附近只有無週六班表的公車", "Insufficient data: only buses without a Saturday timetable nearby")}</span><span><i class="k dot"></i>${L("營運中車站", "Open station")}</span><span><i class="k ring"></i>${L("本情境未通車", "Not open in this scenario")}</span></div>
  <div id="mapbox"><canvas id="map" role="img" aria-label="${L("統計區達標地圖，人數見右側表格", "Map of statistical zones; see the tables for counts")}"></canvas><div class="zoom"><button type="button" data-zoom="1.5" aria-label="${L("放大", "Zoom in")}">+</button><button type="button" data-zoom="0.667" aria-label="${L("縮小", "Zoom out")}">−</button></div></div>
  <p class="sub">${L("點選統計區可聚焦廊帶。面積不代表人口。未來站址為推估，誤差約 100–300 公尺。依 DEC008，不提供單一統計區的分鐘數。年齡選項不影響地圖。", "Select a zone to focus its corridor. Area does not represent population. Future station locations are estimates (about 100–300 m). Minutes for single zones are not provided (DEC008). The age filter does not change the map.")}${S.map === "class" ? L("車站以完整建設（N1）顯示。", " Stations are shown as in full build-out (N1).") : ""}</p>${src(runOf("P04_E02_metrics.csv"))}`;
}
function corridorPart() {
  const rows = AREAS.map(a => {
    const c = G.classes[`${S.tau}|${S.model}|${a}|${S.group}`], pop = G.population[`${a}|${S.group}`], w = c.slice(0, 3).map(x => 100 * x / pop);
    return `<button data-key="area" data-value="${a}" aria-pressed="${a===S.area}" class="rowlab">${esc(N("area", a))}</button><button data-key="area" data-value="${a}" aria-label="${N("area",a)}" class="stack">${["gap", "some", "none"].map((k, i) => c[i] ? `<div class="${k}" style="flex:${c[i]} 0 0;background:var(--${k})${k === "none" ? ";color:var(--ink)" : ""}" data-tip="${esc(className(i) + "：" + n0(c[i]) + "（" + w[i].toFixed(1) + "%）")}">${w[i] > 8 ? w[i].toFixed(0) + "%" : ""}</div>` : "").join("")}</button>`;
  }).join("");
  const body = AREAS.map(a => { const k = `${S.tau}|${S.model}|${a}|${S.group}`, k1 = `${S.tau}|M1|${a}|${S.group}`; return [esc(N("area", a)), ...[0, 1, 2].map(i => v(`class|${k}|${i}`, G.classes[k][i])), v(`class|${k1}|0`, G.classes[k1][0])]; });
  const short = G.insufficient_always_gap[`${S.model}|all|${S.group}`];
  return `<section class="card"><h2>${L("缺口會不會留下來？", "Which gaps remain?")}</h2><p class="sub">${L("比較 N1–N4，不隨上方情境改變。", "Compares N1–N4; does not change with the scenario above.")}</p><div class="legend">${["gap", "some", "none"].map((k, i) => `<span><i class="k" style="background:var(--${k})"></i>${className(i)}</span>`).join("")}</div>${rows}
  <details><summary>${L("人數與只算步行的對照", "Counts and walking-only comparison")}</summary>${table([L("廊帶", "Corridor"), className(0), className(1), className(2), L("只算步行：完整建設後仍有缺口", "Walking only: gap even with full build-out")], body)}</details>${S.tau === 15 ? `<p class="sub">${L("「完整建設後仍有缺口」的人之中，", "Of those with a gap even with full build-out, ")}${v(`short|${S.model}|all|${S.group}`, short)}${L(" 人附近只有無班表的公車，資料不足。", " have only buses without a timetable nearby (insufficient data).")}</p>` : ""}</section>`;
}
const className = i => [L("完整建設後仍有缺口", "Gap even with full build-out"), L("只在某條線延後時有缺口", "Gap only if a line is delayed"), L("N1–N4 都沒有缺口", "No gap in N1–N4")][i];
function delayPart() {
  const own = { N2: "yellow_east", N3: "gangshan_luzhu", N4: "xiaogang_linyuan" }, k = `${S.tau}|${S.model}|all|${S.group}`, k1 = `${S.tau}|M1|all|${S.group}`, kind = S.model === "M1" ? "M1" : "M2";
  const rows = Object.keys(own).map((s, i) => [esc(N("sc", s)), esc(N("area", own[s])), v(`class|${k}|${i + 3}`, G.classes[k][i + 3]), S.tau === 15 ? v(`crange|${kind}|all|${S.group}|${i + 3}`, G.class_range[`${kind}|all|${S.group}`][i + 3], span) : L("只有 15 分鐘", "15 min only"), v(`class|${k1}|${i + 3}`, G.classes[k1][i + 3])]);
  return `<section class="card"><h2>${L("某條線延後時，多少人會失去達標？", "How many people lose access if a line is delayed?")}</h2><p class="sub">${L("完整建設時達標，該線延後就不達標的人數，九區合計。差異主要反映廊帶人口與站數，不是建設優先順序。", "People reached with full build-out but not if that line is delayed, all nine districts. Differences mainly reflect corridor population and station count, not construction priority.")}</p>${table([L("情境", "Scenario"), L("對應廊帶", "Corridor concerned"), L("人數", "People"), L("檢查範圍", "Range"), L("只算步行", "Walking only")], rows, 2)}${src(runOf("P04_E02_metrics.csv"))}</section>`;
}

/* ---------- screen 2 ---------- */
const shown = () => ["B4", "P2", ...S.extra.split(",").filter(Boolean)];
const gainKey = (m, c, variant = "base") => `${S.ptau === 15 || variant !== "base" ? variant : "threshold_" + S.ptau}|${S.budget}|${m}|${c}`;
const bar = (m, x, max, key) => `<div class="hb"><span class="m">${m}</span><span class="t"><span class="b" style="width:${.82 * 100 * Math.max(x, 0) / max}%;background:var(${COLOR[m] || "--b4"})"></span>${v(key, x)}</span></div>`;
function plansView() {
  const B = S.budget, max = Math.max(...Object.entries(P.gain).filter(([k]) => k.split("|")[1] === B && !k.startsWith("without")).map(([, x]) => x));
  let h = `<h2 class="question">${L("同樣的車輛小時，不同選法差多少？", "Same vehicle-hours, different plans: what changes?")}</h2><p class="sub">${L("新增達標：加入接駁後，多少人能在門檻時間內到站（相對於同情境無新接駁，上午與下午平均）。這是可達性，不是搭乘量，也不是可施工方案。", "Newly reached: people brought within the time limit by the feeders, relative to the same scenario without them (mean of morning and afternoon). This is accessibility, not ridership, and not an engineering plan.")}</p>
  <div class="filters">${seg("budget", L("預算（車輛小時）", "Budget (vehicle-hours)"), BUDGETS.map(b => [b, `${N("budget", b)} ${P.budgets[b]}`]))}${seg("ptau", L("時間門檻", "Time limit"), taus())}${select("extra", L("加入比較", "Add to comparison"), [["", L("只看 B4 與 P2", "B4 and P2 only")], ["B3", "B3 " + N("method", "B3")], ["P2-M", "P2-M " + N("method", "P2-M")], ["B3,P2-M", "B3 + P2-M"]])}</div>
  <div class="note"><p><b>${L("怎麼讀這一頁：", "How to read this page: ")}</b>${L("P2 是<b>針對黃線延後的保險</b>，不是全面較穩健。<b>以 15 分鐘門檻計算</b>，黃線不通車時較好，其他情境較少或相同；換成其他門檻不一定如此。這項優勢依賴低可信度的黃線東側；車輛若能全部改派，優勢大多消失。", "P2 is <b>insurance against a Yellow Line delay</b>, not a plan that is more robust in general. <b>At the 15-minute limit</b> it does better when the Yellow Line is not open and worse or equal otherwise; at other limits this does not always hold. The advantage depends on Yellow Line east, where confidence is low, and mostly disappears if all vehicles can be reassigned.")}</p></div>`;
  h += focusPolicy();
  const row = c => {
    const key = gainKey("B4", c);
    const body = P.gain[key] === undefined ? empty(L("留出情境只算過 15 分鐘。", "Holdout scenarios were only computed for 15 minutes."), "") : shown().map(m => bar(m, P.gain[gainKey(m, c)], max, "gain|" + gainKey(m, c))).join("");
    return `<div class="group ${c===S.policy?"active":""}"><div class="name">${esc(N("sc", c))}${c === "H01" ? `<small>${L("唯一全新的情境", "The only entirely new scenario")}</small>` : ""}</div><div>${body}</div></div>`;
  };
  h += `<section class="card"><h2>${L("各情境新增達標人數", "People newly reached in each scenario")}</h2><div class="legend">${shown().map(m => `<span><i class="k" style="background:var(${COLOR[m]})"></i>${m} ${esc(N("method", m))}</span>`).join("")}</div>${S.ptau !== 15 ? `<p class="sub">${L("方案仍以 15 分鐘選出，這裡只改變計算效果的門檻。門檻改變時，P2 對黃線延後的保護不一定成立。", "Plans were still chosen at 15 minutes; only the limit used to count the effect changes. At other limits P2 does not always protect against a Yellow Line delay.")}</p>` : ""}
  <div class="split">${L("訓練情境：P2 用這些情境選出，不能當作 P2 較穩健的證據", "Training scenarios: P2 was chosen with them, so they are not evidence that it is more robust")}</div>${["N1", "N2", "N3", "N4"].map(row).join("")}
  <div class="split">${L("留出情境：方案先提交，之後才計算", "Holdout scenarios: computed only after the plans were committed")}</div>${HOLD.map(row).join("")}
  <p class="sub">${L("H02 的軌道與 N1 相同，H03、H05 的各廊帶狀態都在訓練情境出現過。15 分鐘門檻下，B3 與 B4 不分優劣；其他門檻只算過主設定，不據此下結論。", "H02 has the rail network of N1, and every corridor state in H03 and H05 already appears in training. At the 15-minute limit neither B3 nor B4 is better; other limits were computed for the main setting only, so no conclusion is drawn from them.")}</p>${detail()}${src(S.ptau === 15 ? runOf("P06_E04_regret.csv") : runOf("P06_E06_metrics.csv"))} ${S.ptau === 15 ? src(runOf("P06_E04H_regret.csv")) : ""}</section>`;
  h += `<details><summary>${L("深入比較改派、排除黃線與最差效益","Explore reassignment, area exclusion and worst-case gains")}</summary><h2 style="margin-top:28px">${L("P2 的代價與限制", "Costs and limits of P2")}</h2><p class="sub">${L("以下固定顯示，都是 15 分鐘門檻，只隨預算改變。負值代表 P2 較少。差值由未進位的數字計算，可能和畫面上兩數相減差 1。", "Always shown, at the 15-minute limit; only the budget changes them. Negative means P2 reaches fewer people. Differences use unrounded figures and may differ by 1 from the rounded figures shown.")}</p><div class="half">${costCard()}${p2mCard()}${yellowCard()}${respondCard()}</div></details>`;
  return h + h4Card() + `<details><summary>${L("比較完整建設下的全部方法","Compare all methods under full build-out")}</summary>${n1Card()}</details>`;
}
function detail() {
  if (S.ptau !== 15) return "";
  const cases = ["N1", "N2", "N3", "N4", ...HOLD, ...Object.keys(P.gain).filter(k => k.startsWith(`base|${S.budget}|B4|H04`)).map(k => k.split("|")[3])];
  const name = c => c.startsWith("H04") ? `H04 ${N("area", c.slice(4, -4))} ${L("人口", "population")} ×${c.slice(-3)}` : N("sc", c);
  return `<details><summary>${L("完整數字、檢查範圍與後悔值（含人口權重 ±10% 的 H04）", "Full figures, ranges and regret (with H04, population weights ±10%)")}</summary><p class="sub">${L("後悔值：和同情境最佳方案的差距，越小越好。閒置：接到未通車車站的車輛小時。", "Regret: shortfall from the best plan for that scenario; smaller is better. Idle: vehicle-hours serving stations that are not open.")}</p>${table([L("情境", "Scenario"), L("方法", "Plan"), L("新增達標", "Newly reached"), L("11 種設定的範圍", "Range over 11 settings"), L("後悔值", "Regret"), L("閒置", "Idle")], cases.flatMap(c => shown().map((m, i) => { const k = `base|${S.budget}|${m}|${c}`; return [i ? "" : esc(name(c)), m, v("gain|" + k, P.gain[k]), v("prange|" + k, P.range[k], span), v("regret|" + k, P.regret[k]), v("idle|" + k, P.idle[k])]; })), 2)}</details>`;
}
const mv = (variant, c, i = 0) => { const k = `${variant}|${S.budget}|${c}`; return i ? v(`mrange|${k}`, P.margin[k].slice(1), r => L(`${sg(r[0])} 至 ${sg(r[1])}`, `${sg(r[0])} to ${sg(r[1])}`)) : v(`margin|${k}`, P.margin[k][0], sg); };
function costCard() {
  return `<section class="card"><h2>${L("完整建設與 H01：P2 較少", "Full build-out and H01: P2 reaches fewer")}</h2>${table([L("情境", "Scenario"), L("P2 − B4", "P2 − B4"), L("11 種設定的範圍", "Range over 11 settings")], ["N1", "H01"].map(c => [esc(N("sc", c)), mv("base", c), mv("base", c, 1)]))}<p class="sub">${L("N1 的差距是買這份保險的代價。", "The N1 difference is the price of the insurance.")}</p>${src(runOf("P06_E04_regret.csv"))} ${src(runOf("P06_E04H_regret.csv"))}</section>`;
}
function yellowCard() {
  return `<section class="card"><h2>${L("排除黃線東側：不分優劣", "Without Yellow Line east: neither is better")}</h2><p class="sub">${L("候選與居民都排除黃線東側，同樣預算重選。方向隨情境而異，合看留出情境時不分優劣。", "Candidates and residents of Yellow Line east are excluded and plans re-selected with the same budget. The sign differs by scenario; neither plan is better over the holdouts together.")}</p>${table([L("情境", "Scenario"), "B4", "P2", "P2 − B4", L("11 種設定的範圍", "Range over 11 settings")], ["N1", "N2", "N3", "N4", ...HOLD].map(c => [esc(N("sc", c)), ...["B4", "P2"].map(m => v(`gain|${gainKey(m, c, "without_yellow")}`, P.gain[gainKey(m, c, "without_yellow")])), mv("without_yellow", c), mv("without_yellow", c, 1)]))}${src(runOf("P06_E06_regret.csv"))} ${src(runOf("P06_E04H_regret.csv"))}</section>`;
}
function respondCard() {
  const R = [["as_planned", L("車輛閒置（主設定）", "Vehicles idle (main setting)")], ["other_station", L("改接備用車站", "Sent to another station")], ["hours_spent_again", L("全部重新分配", "All reassigned")]];
  return `<section class="card"><h2>${L("黃線不通車時，車輛怎麼應對？", "If the Yellow Line is not open, what do the vehicles do?")}</h2>${table([L("情境", "Scenario"), L("應對", "Response"), "B4", "P2", "P2 − B4"], ["N2", "H03", "H05"].flatMap(c => R.map(([r, t], i) => { const k = m => `${S.budget}|${m}|${c}|${r}`; return [i ? "" : c, t, v("respond|" + k("B4"), P.responses[k("B4")]), v("respond|" + k("P2"), P.responses[k("P2")]), sg(round(P.responses[k("P2")]) - round(P.responses[k("B4")]))]; })), 2)}<p class="sub">${L("「全部重新分配」假設事先知道哪條線延後且能立刻改派，是樂觀上限，只算過主設定。實際合約與調度彈性未查證。", "“All reassigned” assumes the delay is known in advance and vehicles can move at once: an optimistic upper bound, computed for the main setting only. Real contracts and flexibility were not checked.")}</p>${src(runOf("P06_E04_responses.csv"))} ${src(runOf("P06_E04H_responses.csv"))}</section>`;
}
function p2mCard() {
  return `<section class="card"><h2>${L("對照方案 P2-M：P2 沒有全面較好", "Comparison plan P2-M: P2 is not better throughout")}</h2><p class="sub">${L("合看全部留出情境，含 H04。", "All holdout scenarios together, including H04.")}</p>${table([L("方法", "Plan"), L("最差效益（大者佳）", "Worst gain (larger is better)"), L("最大後悔值（小者佳）", "Largest regret (smaller is better)")], METHODS.map(m => { const k = `base|${S.budget}|${m}`; return [`${m} ${esc(N("method", m))}`, v(`worst|${k}|0`, P.holdout[k][0]), v(`worst|${k}|1`, P.holdout[k][1])]; }))}${src(runOf("P06_E04H_regret.csv"))}</section>`;
}
function h4Card() {
  const rows = BUDGETS.flatMap(b => ["worst_gain", "max_regret"].map((k, i) => { const x = P.h4[b][k], id = `h4|${b}|${k}|`, y = P.holdout_without_yellow_checks[b][k]; return [i ? "" : `${N("budget", b)} ${P.budgets[b]}`, k === "worst_gain" ? L("最差效益", "Worst gain") : L("最大後悔值", "Largest regret"), v(id + "P2_better_by", x.P2_better_by, sg), v(id + "smallest_over_11_settings", x.smallest_over_11_settings, sg), v(id + "yellow_1.25", x["yellow_1.25"], sg), v(id + "without_yellow", x.without_yellow, sg), v(`h4yellow|${b}|${k}`, y, r => L(`${sg(r[0])} 至 ${sg(r[1])}`, `${sg(r[0])} to ${sg(r[1])}`)), v(id + "H01_only", x.H01_only, sg)]; }));
  return `<section class="card"><h2>${L("H4 判定：合看留出情境時獲得支持，但依賴低可信度的黃線東側，不列為主要結論", "H4: supported when the holdout scenarios are taken together, but dependent on Yellow Line east, where confidence is low, so not a main conclusion")}</h2><p class="sub">${L("H4 假設 P2 在留出情境的最差效益較高、最大後悔值較低。數字是 P2 優於 B4 的人數，負值代表 P2 較差。規則在計算前訂好；標「事後」的欄位是看過結果後才加的檢查。", "H4 states that P2 has a higher worst gain and a lower largest regret in the holdouts. Figures are the people by which P2 beats B4; negative means P2 is worse. The rule was fixed before the results; the column marked post hoc was added afterwards.")}</p>${table([L("預算", "Budget"), L("指標", "Measure"), L("主設定", "Main setting"), L("11 種設定最小值", "Lowest of 11 settings"), L("黃線東側調慢 25%", "Yellow east 25% slower"), L("排除黃線東側", "Without Yellow east"), L("排除黃線東側，11 種設定（事後）", "Without Yellow east, 11 settings (post hoc)"), L("只看 H01", "H01 only")], rows, 2)}${src(runOf("P06_E04H_h4.json"))}</section>`;
}
function n1Card() {
  const ms = ["B0", "B1", "B2", "B3", "B4", "P1_x2", "P1_x4", "P1_x8"], max = Math.max(...ms.map(m => P.n1[`${S.budget}|${m}`]));
  return `<section class="card"><h2>${L("完整建設（N1）下的全部方法", "All methods under full build-out (N1)")}</h2><p class="sub">${L("15 分鐘。B1、B2 固定 10 分鐘班距且不看成本，所以差距混合了成本與班距的影響；排序若也考慮成本、班距全用 10 分鐘，差距會明顯縮小（倍數見主張 C006）。B3 與 B4 不分優劣。", "15 minutes. B1 and B2 use a fixed 10-minute headway and ignore cost, so the difference mixes cost and headway: it shrinks markedly if rankings also consider cost and all headways are 10 minutes (ratios in claim C006). Neither B3 nor B4 is better.")}</p>${ms.map(m => `<div class="group"><div class="name">${m} ${esc(N("method", m))}</div><div class="hb"><span class="t"><span class="b" style="width:${82 * P.n1[`${S.budget}|${m}`] / max}%;background:var(--b4)"></span>${v(`n1|${S.budget}|${m}`, P.n1[`${S.budget}|${m}`])}</span></div></div>`).join("")}${src(runOf("P05_E03_plans.csv"))}</section>`;
}
function contentsCard() {
  const c = P.contents[`${S.budget}|${S.plan}`], total = P.budgets[S.budget], pick = `pick|${S.budget}|${S.plan}|`;
  return `<section class="card"><h2>${L("方案內容", "What a plan contains")}</h2>${table([L("廊帶", "Corridor"), L("車輛小時", "Vehicle-hours"), L("占預算", "Share of budget")], AREAS.slice(1).map(a => [esc(N("area", a)), v(`hours|${S.budget}|${S.plan}|${a}`, c.hours[a]), (100 * c.hours[a] / total).toFixed(0) + "%"]))}
  <details><summary>${L(`入選的 ${v(pick + "count", c.lines.length)} 項服務`, `${v(pick + "count", c.lines.length)} services chosen`)}</summary><p class="sub">${L("依編號排列，不代表優先順序。路線未經現勘，也未檢查載客量，因此不畫在地圖上。", "Listed by number, not by priority. Routes were not surveyed on site and capacity was not checked, so they are not drawn on a map.")}</p>${table([L("編號", "Option"), L("類型", "Type"), L("所接車站", "Station"), L("廊帶", "Corridor"), L("班距（分）", "Headway (min)"), L("車輛小時", "Vehicle-hours")], [...c.lines].sort((a, b) => a[0] < b[0] ? -1 : 1).map(x => [`<code>${esc(x[0])}</code>`, esc(N("type", x[1])), v(pick + x[0] + "|station", x[2], esc), esc(N("area", x[3])), v(pick + x[0] + "|headway", x[4], String), v(pick + x[0] + "|hours", x[5])]), 4)}</details>${src(runOf(["B4", "P2", "B3", "P2-M"].includes(S.plan) ? "P06_E04_plans.csv" : "P05_E03_plans.csv"))}</section>`;
}

/* ---------- screen 3 ---------- */
function evidenceView() {
  const i = S.lang === "zh" ? 0 : 1, file = p => `<a href="../${esc(p)}">${esc(p)}</a>`, used = r => Object.entries(D.sources).filter(([, x]) => x === r).map(([f]) => f);
  const state = r => r.validation === "VALIDATED" ? L("✓ 已驗證", "✓ Validated") : r.status === "FAILED" ? L("✕ 失敗，未使用", "✕ Failed, not used") : esc(r.validation);
  return `<h1>${L("這些數字從哪裡來？", "Where do these figures come from?")}</h2><p class="sub">${L("平台只讀已驗證的執行。檔案連結在專案資料夾內開啟時有效。", "The platform reads validated runs only. File links work when the page is opened inside the project folder.")}</p>
  <section class="card"><h2>${L("研究主張", "Claims")}</h2><p class="sub">${L("引用時須連同限制一起引用。", "Quote a claim only together with its limits.")}</p>${E.claims.map(c => `<article class="claim" id="claim-${c.id}"><h3>${c.id}　✓ ${L("已驗證", "Validated")}</h3><p>${esc(c.claim[i])}</p><p class="sub"><b>${L("限制：", "Limits: ")}</b>${esc(c.limits[i])}</p><p class="sub">${src(c.run)}　${L("證據", "Evidence")}：${file(c.artifact)}　${L("報告", "Report")}：${file(c.where.split(" ")[0])}${i ? "" : " " + esc(c.where.split(" ").slice(1).join(" "))}</p></article>`).join("")}</section>
  <section class="card"><h2>${L("執行紀錄", "Runs")}</h2>${E.runs.map(r => `<article class="claim" id="run-${r.id}"><h3>${r.id}　${state(r)}</h3><p class="sub">${L("設定", "Configuration")}：${file(`configs/${r.config}.json`)}　${L("程式版本", "Code version")}：<code>${r.commit}</code>　${L("完成日期", "Finished")}：${r.ended}</p><p class="sub">${L("輸入資料版本", "Input data versions")}：${r.inputs.map(x => `<code>${x}</code>`).join("、")}</p>${used(r.id).length ? `<p class="sub">${L("本平台使用", "Used on this page")}：${used(r.id).map(x => `<code>${x}</code>`).join("、")}</p>` : ""}</article>`).join("")}
  <p>${L("沒有執行：", "Not run: ")}${E.not_run.map(x => x === "E05" ? L("E05（醫療可及性，選配）", "E05 (access to health care, optional)") : x).join("、")}</p></section>
  <section class="card"><h2>${L("未解問題", "Open issues")}</h2>${table(["ID", L("嚴重度", "Severity"), L("內容", "Issue")], E.issues.map(x => [x.id, i ? T.sev[x.severity] : x.severity, esc(x.text[i])]), 3)}</section>
  <section class="card"><h2>${L("階段審核（Gate）", "Stage reviews (gates)")}</h2>${table(["Gate", L("狀態", "Status"), L("審核者", "Reviewer"), L("日期", "Date")], E.gates.map(g => [g.id, g.status === "PASS" ? L("✓ 通過", "✓ Passed") : L("待審", "Pending"), esc(i && g.reviewer.startsWith("Agent") ? "Agent self-assessment, authorised by Iris" : g.reviewer || "—"), g.reviewed || "—"]), 4)}<p class="sub">${L("G3 附 DEC008 限制；G5、G6 各附兩項限制，已反映在各圖。", "G3 passed with the limits of DEC008; G5 and G6 each passed with two limits, which the figures show.")}</p></section>`;
}

/* ---------- map ---------- */
const view = { k: 1, x: 0, y: 0, fit: "" };
let paths, towns, offs;
const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
function decode(z) {
  const p = new Path2D(); let box = [1e9, 1e9, -1e9, -1e9];
  for (const r of z) {
    let x = 0, y = 0;
    for (let i = 0; i < r.length; i += 2) { x += r[i]; y += r[i + 1]; i ? p.lineTo(x, y) : p.moveTo(x, y); box = [Math.min(box[0], x), Math.min(box[1], y), Math.max(box[2], x), Math.max(box[3], y)]; }
    p.closePath();
  }
  return [p, box];
}
const bit = (z, s, t, m) => { const i = BUILD.indexOf(s) * 12 + TAUS.indexOf(t) * 3 + MODELS.indexOf(m); return parseInt(M.bits[z][i >> 2], 16) >> (3 - i % 4) & 1; };
function zoneState(z) {
  if (S.map === "scenario") return bit(z, S.sc, S.tau, S.model) ? 2 : 0;
  return classOf(z);
}
function classOf(z){
  const hits = ["N1", "N2", "N3", "N4"].reduce((a, s) => a + bit(z, s, S.tau, S.model), 0);
  return hits === 0 ? 0 : hits === 4 ? 2 : 1;
}
function draw() {
  const c = document.getElementById("map"); if (!c) return;
  const r = devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight, g = c.getContext("2d");
  if (!paths) { offs = []; paths = M.zones.map(z => { const [p, b] = decode(z); offs.push(b); return p; }); towns = M.town_lines.map(z => decode(z)[0]); }
  c.width = w * r; c.height = h * r;
  if (view.fit !== S.area + w) {
    let b = [1e9, 1e9, -1e9, -1e9];
    offs.forEach((o, i) => { if (S.area === "all" || AREAS[M.corridor[i] + 1] === S.area) b = [Math.min(b[0], o[0]), Math.min(b[1], o[1]), Math.max(b[2], o[2]), Math.max(b[3], o[3])]; });
    view.k = .94 * Math.min(w / (b[2] - b[0]), h / (b[3] - b[1])); view.x = w / 2 - view.k * (b[0] + b[2]) / 2; view.y = h / 2 - view.k * (b[1] + b[3]) / 2; view.fit = S.area + w;
  }
  g.fillStyle = css("--surface"); g.fillRect(0, 0, c.width, c.height);
  const base = () => g.setTransform(r * view.k, 0, 0, r * view.k, r * view.x, r * view.y); base();
  const fill = [css("--gap"), css("--some"), css("--none")], tile = document.createElement("canvas"); tile.width = tile.height = 6 * r;
  const q = tile.getContext("2d"); q.strokeStyle = css("--hatch"); q.lineWidth = 1.2 * r; q.beginPath(); for (const d of [-6, 0, 6]) { q.moveTo(d * r, 6 * r); q.lineTo((d + 6) * r, 0); } q.stroke();
  const hatch = g.createPattern(tile, "repeat"); hatch.setTransform(new DOMMatrix().scale(1 / (r * view.k)));
  paths.forEach((p, i) => { g.globalAlpha = S.area === "all" || AREAS[M.corridor[i] + 1] === S.area ? 1 : .25; g.fillStyle = fill[zoneState(i)]; g.fill(p, "evenodd"); if (M.insufficient[i]) { g.fillStyle = hatch; g.fill(p, "evenodd"); } });
  g.globalAlpha = 1; g.strokeStyle = css("--ink2"); g.lineWidth = 1 / view.k; towns.forEach(p => g.stroke(p));
  g.setTransform(r, 0, 0, r, 0, 0);
  const sc = S.map === "class" ? 1 : BUILD.indexOf(S.sc), ink = css("--ink"), paper = css("--surface"), names = view.k > .035;
  g.font = "12px system-ui,'Microsoft JhengHei',sans-serif"; g.textAlign = "center"; g.lineJoin = "round";
  const text = (t, x, y) => { g.strokeStyle = paper; g.lineWidth = 3.5; g.strokeText(t, x, y); g.fillStyle = ink; g.fillText(t, x, y); };
  for (const [id, x, y, future, open] of M.stations) {
    const X = x * view.k + view.x, Y = y * view.k + view.y, on = open[sc] === "1"; if (X < 0 || Y < 0 || X > w || Y > h) continue;
    g.beginPath(); g.arc(X, Y, 4, 0, 7); g.fillStyle = on ? ink : paper; g.fill(); g.strokeStyle = on ? paper : ink; g.lineWidth = 1.5; g.stroke();
    if (future && view.k > .12) text(id, X, Y - 7);
  }
  if (names) M.town_label.forEach(([x, y], i) => text(L(M.towns[i], T.town[M.towns[i]]), x * view.k + view.x, y * view.k + view.y));
}
function wireMap() {
  const c = document.getElementById("map"); if (!c) return;
  const tip = document.getElementById("tip"), g = c.getContext("2d"); let drag;
  const zoom = (f, x, y) => { view.x = x - f * (x - view.x); view.y = y - f * (y - view.y); view.k *= f; draw(); };
  let origin;
  c.onclick=e=>{
    if(!origin||Math.hypot(e.clientX-origin[0],e.clientY-origin[1])>5)return;
    const x=(e.offsetX-view.x)/view.k,y=(e.offsetY-view.y)/view.k;
    g.save();g.resetTransform();
    const i=offs.findIndex(([a,b,u,v],j)=>x>=a&&x<=u&&y>=b&&y<=v&&g.isPointInPath(paths[j],x,y,"evenodd"));
    g.restore();
    if(i>=0){tip.hidden=true;const menu=document.querySelector('select[data-key="area"]');change("area",AREAS[M.corridor[i]+1],menu)}
  };
  c.onpointerdown = e => { origin=[e.clientX,e.clientY];drag = [e.clientX, e.clientY]; c.setPointerCapture(e.pointerId); };
  c.onpointerup = c.onpointercancel = () => { drag = null; };
  c.onpointerleave = () => { tip.hidden = true; };
  c.onwheel = e => { if(!e.ctrlKey)return; e.preventDefault(); const b = c.getBoundingClientRect(); zoom(e.deltaY < 0 ? 1.2 : 1 / 1.2, e.clientX - b.left, e.clientY - b.top); };
  c.onpointermove = e => {
    if (drag) { view.x += e.clientX - drag[0]; view.y += e.clientY - drag[1]; drag = [e.clientX, e.clientY]; tip.hidden = true; return draw(); }
    const b = c.getBoundingClientRect(), x = (e.clientX - b.left - view.x) / view.k, y = (e.clientY - b.top - view.y) / view.k;
    const st = M.stations.find(s => Math.hypot(s[1] - x, s[2] - y) * view.k < 9);
    if (st) return showTip(e, `${st[0]}<br>${st[4][S.map === "class" ? 1 : BUILD.indexOf(S.sc)] === "1" ? L("營運中", "Open") : L("本情境未通車", "Not open in this scenario")}${st[3] ? L("｜推估站址", " | estimated location") : ""}`);
    g.save(); g.setTransform(1, 0, 0, 1, 0, 0);
    const i = offs.findIndex((o, j) => x >= o[0] && x <= o[2] && y >= o[1] && y <= o[3] && g.isPointInPath(paths[j], x, y, "evenodd")); g.restore();
    if (i < 0) { tip.hidden = true; return; }
    const s = zoneState(i), t = M.towns[M.town[i]];
    showTip(e, `${L(t, T.town[t])}｜${esc(N("area", AREAS[M.corridor[i] + 1]))}<br>${S.map === "class" ? className(s) : s ? L("達標", "Reached") : L("有缺口", "Gap")}${M.insufficient[i] ? "<br>" + L("資料不足：附近只有無週六班表的公車", "Insufficient data: only buses without a Saturday timetable nearby") : ""}`);
  };
  document.querySelectorAll("[data-zoom]").forEach(b => b.onclick = () => zoom(+b.dataset.zoom, c.clientWidth / 2, c.clientHeight / 2));
}
function showTip(e, html) { const t = document.getElementById("tip"); t.innerHTML = half(html); t.hidden = false; t.style.left = Math.min(e.clientX + 14, innerWidth - t.offsetWidth - 8) + "px"; t.style.top = Math.min(e.clientY + 14, innerHeight - t.offsetHeight - 8) + "px"; }

/* ---------- page ---------- */
// English pages use half-width punctuation.
const half = h => S.lang === "zh" ? h : h.replace(/：\s*/g, ": ").replace(/\s*（/g, " (").replace(/）/g, ")").replace(/、/g, ", ").replace(/\s*｜\s*/g, " | ").replace(/　/g, " &nbsp; ");
/*POSTER*/
function render() {
  document.documentElement.lang = S.lang === "zh" ? "zh-Hant" : "en";
  document.title = `MetroLink 2034｜${N("tabs", S.view)}`;
  document.getElementById("tabs").innerHTML=chapters.map(([id,z,en])=>`<a href="#${id}">${L(z,en)}</a>`).join("");
  document.getElementById("lang").textContent = L("English", "中文");
  document.getElementById("main").innerHTML=half(intro()+
    (S.lang==="en"&&!E.english_reviewed?'<p id="unreviewed" class="sub">Draft English translation awaiting author review. The Chinese text is authoritative.</p>':"")+
    chapter("access","04","ACCESSIBILITY",L("服務缺口","Accessibility gaps"))+gapView()+feeder()+
    chapter("policy","07","POLICY SIMULATION",L("政策模擬","Policy simulation"))+plansView()+findings());
  const tau = S.tau;
  document.getElementById("foot").innerHTML = `<p><b>${L(`週六｜步速 1.0 公尺/秒｜缺口門檻 ${tau} 分鐘｜假設情境的模型估計，不是預測、搭乘量或政府計畫`, `Saturday | walking speed 1.0 m/s | gap limit ${tau} min | model estimates for assumed scenarios, not forecasts, ridership or government plans`)}</b></p><p>${L(`人口為 2024 年 12 月，九區 ${n0(G.population["all|all"])} 人，各情境固定不變。資料來源：交通部運輸資料流通服務平臺（TDX）；© OpenStreetMap contributors（ODbL）；高雄市政府捷運工程局、都市發展局；內政部統計資料。`, `Population is from December 2024 (${n0(G.population["all|all"])} people in nine districts) and is the same in every scenario. Sources: Transport Data eXchange (TDX), Ministry of Transportation and Communications; © OpenStreetMap contributors (ODbL); Kaohsiung City Mass Rapid Transit Bureau and Urban Development Bureau; Ministry of the Interior.`)}</p>`;
  if(M){draw();wireMap()} wirePoster();
}
function set(key, value) {
  const x = typeof S[key] === "number" ? +value : value; if (!ALLOWED[key].includes(x)) return;
  S[key] = x;
  const section=[...document.querySelectorAll(".chapter,#overview")].filter(e=>e.getBoundingClientRect().top<140).pop()?.id||"overview";
  history.replaceState(null,"","#"+new URLSearchParams({...S,section})); 
}
function readHash() { if (location.hash.includes("=")) for (const [k, x] of new URLSearchParams(location.hash.slice(1))) if (k in ALLOWED) { const y = typeof S[k] === "number" ? +x : x; if (ALLOWED[k].includes(y)) S[k] = y; } }
function change(key, value, from) {
  const top=from.getBoundingClientRect().top;
  const idx=[...document.querySelectorAll(`[data-key="${key}"]`)].indexOf(from);
  const open=[...document.querySelectorAll("main details")].map(e=>e.open);
  set(key,value);render();
  document.querySelectorAll("main details").forEach((e,i)=>e.open=!!open[i]);
  const after=document.querySelectorAll(`[data-key="${key}"]`)[idx];
  if(after){scrollBy(0,after.getBoundingClientRect().top-top);after.focus({preventScroll:true})}
}
document.addEventListener("click", e => {
  const b = e.target.closest("button[data-key]"); if (b) return change(b.dataset.key, b.dataset.value, b);
  if (e.target.closest("#lang")) { const section=[...document.querySelectorAll("main [id].chapter,#overview")].filter(e=>e.getBoundingClientRect().top<140).pop();
    const offset=section?.getBoundingClientRect().top, open=[...document.querySelectorAll("main details")].map(e=>e.open);
    set("lang", S.lang === "zh" ? "en" : "zh"); render();document.querySelectorAll("main details").forEach((e,i)=>e.open=open[i]);
    if(section)scrollBy(0,document.getElementById(section.id).getBoundingClientRect().top-offset);return; }
  const a=e.target.closest("a[data-run]");if(a){e.preventDefault();openEvidence("run-"+a.dataset.run)}
});
document.addEventListener("change", e => { if (e.target.matches("select[data-key]")) change(e.target.dataset.key, e.target.value, e.target); });
document.addEventListener("pointermove", e => { const t = e.target.closest && e.target.closest("[data-tip]"); if (t) showTip(e, esc(t.dataset.tip)); else if (e.target.id !== "map") document.getElementById("tip").hidden = true; });
addEventListener("resize", () => { if (M) draw(); });
addEventListener("hashchange", () => { readHash(); render(); restoreLocation(); });
matchMedia("(prefers-color-scheme:dark)").addEventListener("change", render);
readHash(); render();
function restoreLocation(){
 const query=new URLSearchParams(location.hash.slice(1));
 const id=query.get("section")||({gap:"access",plans:"policy",evidence:"transparency"})[query.get("view")];
 if(id)document.getElementById(id)?.scrollIntoView();
 if(!query.has("section")&&query.get("view")==="evidence")openEvidence("claim-C001");
}
restoreLocation();