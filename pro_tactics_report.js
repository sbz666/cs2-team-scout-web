const $ = id => document.getElementById(id);
let data = JSON.parse($("research").textContent);
const params = new URLSearchParams(location.search);
let language = data.language === "en" ? "en" : "zh";
const tr = (zh, en) => language === "zh" ? zh : en;
const storeKey = "cs2bz-pro-tactics-playbook-v1";
const kinds = {
  default:["默认控图","Default map control"], execute:["爆弹进攻","Utility execute"],
  fast:["快攻","Fast hit"], slow:["慢速进攻","Slow attack"],
  mid_split:["中路夹击","Mid split"], multiple:["多路进攻","Multi-lane attack"],
  rotate:["转点候选","Rotation candidate"], late_rotate:["后期转点候选","Late rotation candidate"],
  site:["包点进攻","Site attack"], stack:["重区防守","Site stack"], hold:["默认防守","Default defence"],
  mid_control:["中路控制","Mid control"], retake:["回防","Retake"], unclassified:["证据不足","Insufficient evidence"],
};
const buys = {pistol:["手枪局","Pistol"], full:["全起","Full buy"], eco:["ECO","Eco"],
  force:["强起","Force buy"], half:["半起","Half buy"], unknown:["未知","Unknown"]};
const grades = {smoke:["烟雾","Smoke"],flash:["闪光","Flash"],fire:["燃烧弹","Incendiary"],he:["高爆","HE"]};
const signals = {postplant:["下包后仍有存活方位样本","Live positions sampled after plant"],
  lurk:["单人分离候选","Isolated player candidate"], push:["双人或多人前压候选","Forward pressure candidate"],
  crossfire:["双人交叉接触候选","Crossfire candidate"], save:["保枪候选","Save candidate"]};
const objectiveNames = {
  bomb_begindefuse:["开始拆包","Defuse started"],bomb_defused:["拆包成功","Bomb defused"],
  bomb_exploded:["炸弹爆炸","Bomb exploded"],round_end:["回合结束","Round ended"],
};
let saved = [];
try {
  const value = JSON.parse(localStorage.getItem(storeKey) || "[]");
  if (Array.isArray(value)) saved = value.filter(item => Array.isArray(item?.rows)).slice(0, 60);
} catch {}
const requestedView = data.view || params.get("view");
let view = ["ranking","attack","defence","pistol","economy","replay","playbook"].includes(requestedView) ? requestedView : "ranking";
let filters = {map:"", match:"", lineup:"", economy:"", from:"", to:"", order:"wins"};
let detail = null;
let stopPlayback = () => {};
const words = (dictionary, value) => dictionary[value] ? tr(...dictionary[value]) : value || "—";
const mapName = value => value.replace(/^de_/, "").replace(/^./, first => first.toUpperCase());
const mapPlace = value => language === "zh" && value ? data.places?.[value.toLowerCase().replace(/[^a-z0-9]/g, "")] || value : value || "—";
const seconds = value => Number.isFinite(value) ? value.toFixed(1).replace(/\.0$/, "") + "s" : "—";
const cellKey = row => JSON.stringify([row.map,row.side,row.economy,row.enemy_economy,row.kind,row.site]);
const matchOf = id => data.matches.find(entry => entry.id === id);
const indexOf = id => data.matches.findIndex(entry => entry.id === id) + 1;
const matchLabel = match => tr("比赛", "Match") + " " + indexOf(match.id) + " · " + mapName(match.map) + (match.date ? " · " + match.date : "");
const result = row => row.won === null ? tr("结果未确认","Result unconfirmed") : row.won ? tr("胜","Won") : tr("负","Lost");

function node(tag, text = "", cls = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  if (cls) element.className = cls;
  return element;
}

function button(text, listener) {
  const element = node("button",text);
  element.type = "button";
  element.addEventListener("click", listener);
  return element;
}

function selector(label, choices, value, change) {
  const field = node("label", label);
  const select = node("select");
  for (const [id, text] of choices) {
    const option = node("option", text);
    option.value = id;
    select.append(option);
  }
  select.value = value;
  select.addEventListener("change", () => change(select.value));
  field.append(select);
  return field;
}

function checkbox(label, checked, change) {
  const field = node("label");
  const input = node("input");
  input.type = "checkbox";
  input.checked = checked;
  input.onchange = () => change(input.checked);
  field.append(input, label);
  return field;
}

function dateFilter(label, key, change) {
  const field = node("label", label);
  const input = node("input");
  input.type = "date";
  input.value = filters[key];
  input.onchange = () => change(key, input.value);
  field.append(input);
  return field;
}

function table(headers, rows) {
  const wrap = node("div", "", "table-wrap");
  const element = node("table");
  const thead = node("thead");
  const heading = node("tr");
  for (const label of headers) heading.append(node("th",label));
  thead.append(heading);
  element.append(thead);
  const body = node("tbody");
  for (const record of rows) {
    const row = node("tr");
    for (const content of record) {
      const td = node("td");
      if (content instanceof Node) td.append(content);
      else td.textContent = content ?? "—";
      row.append(td);
    }
    body.append(row);
  }
  element.append(body);
  wrap.append(element);
  return wrap;
}

function subheading(title, panel) { panel.append(node("h3",title)); }
function setStatus(text) { $("status").textContent = text; }
function download(filename, text, media) {
  const objectUrl = URL.createObjectURL(new Blob([text],{type:media}));
  const link = node("a");
  link.href = objectUrl;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
}

function titleOf(row) {
  const zone = {Mid: tr("中路","Mid"), Spread:tr("分散站位","Spread")}[row.site] || row.site;
  return words(kinds,row.kind) + (zone ? " · " + zone : "");
}

function measure(rows) {
  const wins = rows.filter(row => row.won === true).length;
  const losses = rows.filter(row => row.won === false).length;
  const timed = rows.map(row => row.execute).filter(Number.isFinite);
  return {wins,losses,n:wins+losses,rate: wins+losses ? wins/(wins+losses) : 0,
    mean:timed.length ? timed.reduce((a,b) => a+b,0)/timed.length : null};
}

function buyLabel(row) { return words(buys,row.economy) + " / " + words(buys,row.enemy_economy); }

function filteredRows() {
  const eligibleDates = new Set(data.matches.filter(m =>
    (!filters.from || (m.date && m.date >= filters.from)) &&
    (!filters.to || (m.date && m.date <= filters.to))).map(m => m.id));
  return data.rounds.filter(r => eligibleDates.has(r.match) &&
    (!filters.map || r.map === filters.map) && (!filters.match || r.match === filters.match) &&
    (!filters.lineup || r.lineup === filters.lineup) &&
    (!filters.economy || (filters.economy === "antieco" ? r.economy === "full" && r.enemy_economy === "eco"
      : filters.economy === "underdog" ? Number.isFinite(r.own_value) && Number.isFinite(r.enemy_value) && r.enemy_value-r.own_value >= 1200
      : r.economy === filters.economy)) &&
    (view !== "attack" || r.side === "T") && (view !== "defence" || r.side === "CT") &&
    (view !== "pistol" || r.economy === "pistol") && (view !== "economy" || r.economy !== "pistol"));
}

function renderFilters() {
  const all = tr("全部","All");
  const pairs = new Map();
  for (const row of data.rounds) {
    if (row.lineup && !pairs.has(row.lineup)) pairs.set(row.lineup, row.players.map(player => player.name).join(" / "));
  }
  const byKey = (key, val) => { filters[key] = val; detail = null; render(); };
  $("filters").replaceChildren(
    selector(tr("地图","Map"), [["",all], ...Object.keys(data.maps).map(name => [name,mapName(name)])], filters.map, value => byKey("map",value)),
    selector(tr("比赛 / 日期","Match / date"), [["",all], ...data.matches.map(m => [m.id,matchLabel(m)])], filters.match, value => byKey("match",value)),
    selector(tr("五人阵容","Lineup"), [["",all], ...pairs], filters.lineup, value => byKey("lineup",value)),
    selector(tr("经济","Buy"), [["",all], ...Object.keys(buys).map(name => [name,words(buys,name)]),
      ["antieco",tr("反 ECO 条件","Anti-eco matchup")],["underdog",tr("装备劣势 ≥ $1,200 / 人","Equipment deficit ≥ $1,200/player")]], filters.economy, value => byKey("economy",value)),
    selector(tr("排序","Sort"), [["wins",tr("获胜次数","Wins")],["n",tr("使用次数","Uses")],
      ["rate",tr("样本内胜率","Sample win rate")]], filters.order, value => byKey("order",value)));
  if (data.matches.some(match => match.date)) {
    $("filters").append(dateFilter(tr("起始日期","From"),"from",byKey),dateFilter(tr("截止日期","To"),"to",byKey));
  }
}

function render() {
  stopPlayback();
  document.documentElement.lang = language === "zh" ? "zh-Hans" : "en";
  $("language").textContent = tr("English","中文");
  $("title").textContent = data.team || tr("战术研究","Tactical research");
  const counted = data.rounds.filter(r => r.valid);
  $("sample").textContent = tr(
    `${data.matches.length} 场地图记录 · ${counted.length} 个有确认结果的有效回合 · ${counted.filter(r => r.won).length} 胜`,
    `${data.matches.length} map records · ${counted.length} valid rounds with known results · ${counted.filter(r => r.won).length} wins`);
  const views = {ranking:["拿分战术","Tactic ranking"],attack:["T 方进攻","T attack"],defence:["CT 方防守","CT defence"],
    pistol:["手枪局","Pistols"],economy:["经济局","Economy"],replay:["逐回合回放","Round replay"],playbook:["我的战术手册","My playbook"]};
  $("views").replaceChildren(...Object.entries(views).map(([key, labels]) => {
    const item = button(tr(...labels), () => { view = key; detail = null; render(); });
    item.setAttribute("aria-pressed", key === view);
    return item;
  }));
  renderFilters();
  $("actions").replaceChildren(
    button(tr("导出研究 JSON","Export research JSON"), () => download("cs2bz-research.json",JSON.stringify(data),"application/json")),
    button(tr("导入研究 JSON","Import research JSON"), () => $("import").click()),
    button(tr("导出个人手册","Export playbook"), exportPlaybook)
  );
  const root = $("results");
  root.replaceChildren();
  $("details").replaceChildren();
  const rows = filteredRows();
  if (view === "playbook") renderSaved(root);
  else if (view === "replay") renderRoundIndex(root, rows);
  else renderRanking(root, rows);
  if (detail) renderDetail(detail.rows,detail.index);
}

function renderRanking(root, rows) {
  const clusters = new Map();
  const eligible = rows.filter(r => r.valid && r.won !== null);
  for (const row of eligible) {
    if (row.kind === "unclassified") continue;
    const key = cellKey(row);
    if (!clusters.has(key)) clusters.set(key,[]);
    clusters.get(key).push(row);
  }
  const grouped = [...clusters.values()].map(samples => ({samples,...measure(samples)}));
  grouped.sort((a,b) => b[filters.order]-a[filters.order] || b.n-a.n);
  root.append(node("p", tr(
    `筛选后 ${eligible.length} 个有效回合，${eligible.length - grouped.reduce((sum,g) => sum+g.n,0)} 个未归类。分组包括同条件下的成功及失败样本。`,
    `${eligible.length} eligible rounds, ${eligible.length - grouped.reduce((sum,g) => sum+g.n,0)} unclassified. Groups include wins and losses under the same conditions.`),"muted"));
  if (!grouped.length) {
    root.append(node("p",tr("当前筛选没有可归类战术。仍可查看逐回合回放。","No classifiable tactics under these filters. Round replays remain available."),"notice"));
    return;
  }
  const output = grouped.map(group => {
    const first = group.samples[0];
    const open = button(titleOf(first), () => openDetail(group.samples,0));
    const context = node("div",mapName(first.map)+" · "+first.side+" · "+buyLabel(first));
    const variants = [...new Set(group.samples.map(r => r.routes.join(" / ")).filter(Boolean))];
    if (variants.length) context.append(node("div",variants.join(" · "),"muted"));
    return [open,context,group.n,group.wins,group.losses,
      `${Math.round(group.rate*100)}%` + (group.n < 3 ? tr(" · 小样本"," · Small sample") : ""),
      seconds(group.mean)];
  });
  root.append(table(
    [tr("战术","Tactic"),tr("地图 / 阵营 / 双方经济","Map / side / buys"),tr("使用","Uses"),
      tr("胜","W"),tr("负","L"),tr("样本内胜率","Sample win rate"),tr("平均识别时点","Mean signature time")], output));
}

function renderRoundIndex(root, rows) {
  if (!rows.length) {
    root.append(node("p",tr("当前筛选没有回合。","No rounds under these filters."),"notice"));
    return;
  }
  root.append(table([tr("比赛","Match"),tr("回合","Round"),tr("战术","Tactic"),tr("阵营 / 经济","Side / buys"),tr("结果","Result")],
    rows.map(r => [matchLabel(matchOf(r.match)),button("R"+r.round, () => openDetail([r],0)),titleOf(r),r.side+" · "+buyLabel(r),result(r)])));
}

function save(rows) {
  const key = JSON.stringify([data.team,cellKey(rows[0]),rows.map(r => [r.match,r.round])]);
  if (saved.some(entry => entry.key === key)) { setStatus(tr("已收藏","Already saved")); return; }
  const next = [...saved,{key,team:data.team,rows,matches:data.matches.filter(m => rows.some(r => r.match === m.id)),
    maps:{[rows[0].map]:data.maps[rows[0].map]}}].slice(-60);
  try { localStorage.setItem(storeKey,JSON.stringify(next)); saved=next; setStatus(tr("已收藏到本浏览器","Saved to this browser")); }
  catch { setStatus(tr("浏览器存储不可用或已满，可先导出报告。","Storage is unavailable or full. Export the report to keep a copy.")); }
}

function renderSaved(root) {
  if (!saved.length) {
    root.append(node("p",tr("在战术详情中收藏，便可在这里按地图查看。","Save a tactic from its detail view to find it here by map."),"notice"));
    return;
  }
  const maps = [...new Set(saved.map(entry => entry.rows[0]?.map).filter(Boolean))].sort();
  for (const map of maps) {
    root.append(node("h3",mapName(map)));
    for (const entry of saved.filter(item => item.rows[0].map === map)) {
      root.append(button(entry.team+" · "+titleOf(entry.rows[0]), () => {
        data = {...data,matches:[...new Map([...data.matches,...entry.matches].map(match => [match.id,match])).values()],
          maps:{...data.maps,...entry.maps}};
        openDetail(entry.rows,0);
      }));
    }
  }
}

function exportPlaybook() {
  if (!saved.length) { setStatus(tr("战术手册为空","The playbook is empty")); return; }
  const contents = saved.map(item => item.rows.map(r => notes(r,item.team)).join("\n\n")).join("\n\n");
  download("cs2bz-playbook.md",contents,"text/markdown");
}

function evidence(row) {
  const list = [];
  row.utility.forEach(u => list.push([u.t,words(grades,u.kind)+" · "+(u.phase === "throw" ? tr("投掷","Throw") : tr("生效","Effect")),
    u.player || "—",u.place ? mapPlace(u.place) : u.xy ? tr("见回放","See replay") : tr("位置未记录","Position unavailable")]));
  row.kills.forEach(k => list.push([k.t,tr("击杀","Kill"),k.a+" → "+k.v,mapPlace(k.vt)]));
  row.trades.forEach(k => list.push([k.t,tr("补枪候选","Trade candidate"),k.a+" → "+k.v,""]));
  row.objective.forEach(e => list.push([e.t,words(objectiveNames,e.kind),e.player || "—",""]));
  if (row.plant) list.push([row.plant[0],tr("下包","Plant"),row.plant[2] || "—",row.plant[1] || "—"]);
  return list.sort((a,b) => a[0]-b[0]);
}

function outcome(row) {
  const opener = row.kills[0];
  const trades = row.trades.filter(e => e.ours).length;
  const endInfo = row.objective.some(e => e.kind === "bomb_defused") ? tr("拆包成功","Bomb defused")
    : row.objective.some(e => e.kind === "bomb_exploded") ? tr("炸弹爆炸","Bomb exploded") : result(row);
  return [
    opener ? tr(`首次敌方交火击杀由 ${opener.a} 在 ${seconds(opener.t)} 取得，阵营${opener.ours ? "为研究队" : "为对手"}。`,
      `${opener.a} secured the opening kill at ${seconds(opener.t)} for the ${opener.ours ? "target team" : "opposition"}.`) :
      tr("缺少可归属的首杀记录。","No opening kill with confirmed team attribution."),
    tr(`研究队有 ${trades} 次可关联补枪（队友在 5 秒内击杀上一击杀的对方击杀者）。回合结果为${endInfo}。`,
      `The target team recorded ${trades} trade candidate(s), based on a teammate eliminating the previous opposing killer within 5s. Outcome: ${endInfo}.`),
  ];
}

function drill(row, player, index) {
  const first = player.route.slice(0,5).map(point => mapPlace(point[1])).join(" → ");
  const utility = [...new Set(row.utility.filter(u => u.phase === "throw" && u.pid === player.id).map(u => words(grades,u.kind)))].join(" / ");
  return tr(
    `${index+1}号位 ${player.name}。沿 ${first || "录像中可确认的路线"} 练习。${utility ? "准备 " + utility + "。" : ""}${player.trades ? "优先保持队友的补枪距离。" : "与队友同步报点及进入时机。"}`,
    `Role ${index+1} • ${player.name}. Rehearse ${first || "the observed route"}.${utility ? " Prepare " + utility + "." : ""}${player.trades ? " Stay in trading distance." : " Call locations and synchronize the entry."}`);
}

function notes(row, team = data.team) {
  return `# ${team} · ${titleOf(row)}\n\n${mapName(row.map)} · ${row.side} · R${row.round} · ${result(row)}\n\n`+
    outcome(row).join("\n\n")+"\n\n"+tr("## 五排演练建议","## Five-stack practice suggestions")+"\n"+
    row.players.map((p,i) => "- "+drill(row,p,i)).join("\n");
}

function openDetail(rows,index) { detail = {rows,index}; renderDetail(rows,index); $("details").scrollIntoView({block:"start"}); }

function renderDetail(rows,index) {
  stopPlayback();
  const row = rows[index];
  const panel = $("details");
  const match = matchOf(row.match);
  const stats = measure(rows);
  panel.replaceChildren(node("h2",titleOf(row)),
    node("p",matchLabel(match)+" · R"+row.round+" · "+row.side+" · "+buyLabel(row)+" · "+result(row)),
    node("p",tr(`${stats.wins} 胜 ${stats.losses} 负 / ${stats.n} 个确认结果 · 识别时点 ${seconds(row.execute)}`,
      `${stats.wins} W ${stats.losses} L / ${stats.n} confirmed outcomes · Signature time ${seconds(row.execute)}`),"muted"));
  if (stats.n < 3) panel.append(node("p",tr("样本过少，先作为案例练习。","Small sample. Treat as a practice case."),"notice"));
  if (row.routes.length) panel.append(node("p",tr("本回合路线或阵型 ","This round’s route or formation ") + row.routes.join(" / "),"muted"));
  const actions = node("div","","toolbar");
  actions.append(button(tr("收藏到手册","Save to playbook"), () => save(rows)),
    button(tr("导出教学 Markdown","Export lesson Markdown"), () => download("cs2bz-tactic.md",notes(row),"text/markdown")));
  panel.append(actions);
  const rounds = node("div","","toolbar");
  rows.forEach((r,i) => {
    const item = button(`${indexOf(r.match)} / R${r.round} · ${result(r)}`, () => openDetail(rows,i));
    item.className = "round-button "+(r.won === true ? "good" : r.won === false ? "loss" : "");
    item.setAttribute("aria-pressed", i===index);
    rounds.append(item);
  });
  panel.append(rounds);
  const columns = node("div","","panels");
  const playback = node("div","","panel");
  const teaching = node("div","","panel");
  columns.append(playback,teaching);
  panel.append(columns);
  const seek = renderReplay(row,playback);
  subheading(tr("阶段观察","Phase observations"),teaching);
  const validGroups = row.groups.slice(0,6).map(group => seconds(group[0])+" · "+mapPlace(group[1])+" × "+group[2]);
  const stageList = [
    tr("开局分布","Opening distribution") + " · " + Object.entries(row.opening).map(([name,count]) => name+" "+count).join(" / "),
    tr("控图与集结","Map control and grouping") + " · " + (validGroups.join(" / ") || "—"),
    tr("正式执行","Execution signature") + " · " + seconds(row.execute),
    tr("下包 / 回防","Plant / retake") + " · " + (row.plant ? seconds(row.plant[0])+" · "+(row.plant[1] || "—") : "—"),
    tr("回合结束","Round end") + " · " + seconds(row.end),
  ];
  const stages = node("ol","","steps");
  stages.append(...stageList.map(stage => node("li",stage)));
  teaching.append(stages);
  for (const observation of row.signals || []) {
    const players = observation.players.map(id => row.names[id] || id).join(" / ");
    teaching.append(node("p",[words(signals,observation.type),
      Number.isFinite(observation.time) ? seconds(observation.time) : "",
      players, observation.samples ? tr(observation.samples+" 个位置样本",observation.samples+" position samples") : ""]
      .filter(Boolean).join(" · "),"muted"));
  }
  subheading(row.won ? tr("拿分观察与推断","Win observations and inference") : tr("回合差异与推断","Round differences and inference"),teaching);
  teaching.append(...outcome(row).map(line => node("p",line)));
  const opposite = rows.find(r => r.won !== row.won && r.won !== null);
  if (opposite) {
    const matchRef = indexOf(opposite.match)+" / R"+opposite.round;
    const first = row.kills[0], otherFirst = opposite.kills[0];
    teaching.append(node("p",tr(
      `对照 ${matchRef}。执行识别时点 ${seconds(row.execute)} 与 ${seconds(opposite.execute)}，首杀 ${first?.a || "未知"} 与 ${otherFirst?.a || "未知"}，下包点 ${row.plant?.[1] || "—"} 与 ${opposite.plant?.[1] || "—"}。`,
      `Compare ${matchRef}. Signature times ${seconds(row.execute)} and ${seconds(opposite.execute)}, opening kills ${first?.a || "unknown"} and ${otherFirst?.a || "unknown"}, plant sites ${row.plant?.[1] || "—"} and ${opposite.plant?.[1] || "—"}.`)));
  }
  teaching.append(node("p",tr("可在复现时优先检验首杀后的补位与进入时机。队内指令、对手视野和战术意图无法从这些事件直接确定。","In practice, test the spacing and entry timing after the opening kill. These events do not establish team calls, opponent vision or intent."),"muted"));
  subheading(tr("五排复现建议","Five-stack practice guide"),teaching);
  const lesson = node("ol","","steps");
  lesson.append(...row.players.map((player,i) => node("li",drill(row,player,i))));
  teaching.append(lesson);
  const players = node("details");
  players.append(node("summary",tr("五人开局、路线与终点","Lineup, routes and final positions")),
    table([tr("选手","Player"),tr("开局","Start"),tr("移动路线","Route"),tr("末次记录","Last"),tr("投掷 / 补枪","Throws / trades")],
      row.players.map(p => [p.name,mapPlace(p.opening),p.route.map(point => seconds(point[0])+" "+mapPlace(point[1])).join(" → "),mapPlace(p.last),p.throws+" / "+p.trades])));
  panel.append(players);
  const events = node("details");
  const scroll = node("div","","scroll-evidence");
  scroll.append(table([tr("时间","Time"),tr("事件","Event"),tr("选手","Player"),tr("点位","Position")],
    evidence(row).map(item => [seek ? button(seconds(item[0]), () => seek(item[0])) : seconds(item[0]),...item.slice(1)])));
  events.append(node("summary",tr("展开真实回合证据和投掷顺序","Expand recorded evidence and utility order")),scroll);
  panel.append(events);
}

function renderReplay(row,panel) {
  subheading(tr("2D 回放","2D replay"),panel);
  const map = data.maps[row.map];
  if (!map?.radar || !row.frames.some(frame => frame[1].length)) {
    panel.append(node("p",tr("缺少获准底图、校准或实测坐标，暂不绘制此回合。","A licensed radar, calibration or position samples are missing for this round."),"notice"));
    return;
  }
  const canvas = node("canvas");
  canvas.width = canvas.height = 1024;
  canvas.setAttribute("aria-label",tr("战术回放地图","Tactical replay map"));
  canvas.setAttribute("role","img");
  const context = canvas.getContext("2d");
  const radar = new Image();
  if (/^data:image\/(?:png|jpeg|webp);base64,[a-z0-9+/=]+$/i.test(map.radar)) radar.src = map.radar;
  const controls = node("div","","toolbar");
  const phase = node("div","","toolbar");
  const slider = node("input","","scrubber");
  slider.type="range"; slider.min=0; slider.max=Math.max(1,row.end); slider.step=.1; slider.value=0;
  slider.setAttribute("aria-label",tr("回合进度","Round progress"));
  const status = node("p","","muted");
  let current=0, speed=1, zoom=1, opponent=false, names=true, trail="", timer=0, playing=false;
  const palette=["#ffbb5d","#ffe99b","#ff9ea2","#b9e694","#d8b9ff"];
  const playerColors = new Map(row.players.map((p,i) => [p.id,palette[i%palette.length]]));
  const color = (id,side) => side === row.side ? playerColors.get(id) || "#ffbb5d" : "#7ab6ef";
  function draw() {
    context.setTransform(1,0,0,1,0,0);
    context.clearRect(0,0,1024,1024);
    context.translate(512,512); context.scale(zoom,zoom); context.translate(-512,-512);
    if (radar.naturalWidth) context.drawImage(radar,0,0,1024,1024);
    const previous = row.frames.filter(f => f[0]<=current);
    const visible = player => (opponent || player[1] === row.side) && (!trail || trail === player[0] || player[1] !== row.side);
    for (const [identifier, targetColor] of playerColors) {
      if (trail && trail !== identifier) continue;
      context.strokeStyle = targetColor;context.lineWidth=3;
      let last=null;
      context.beginPath();
      for (const [t, ps] of previous) {
        const player=ps.find(p => p[0] === identifier);
        if (!player) { last=null; continue; }
        if (last !== null && t-last<=1.2) context.lineTo(player[2],player[3]);
        else context.moveTo(player[2],player[3]);
        last=t;
      }
      context.stroke();
    }
    for (const u of row.utility) {
      if (!u.xy || u.t>current || current-u.t>4 || (!opponent && !u.ours)) continue;
      const fill={smoke:"#dedede",flash:"#fff5a0",fire:"#ff8118",he:"#ff6565"}[u.kind] || "white";
      context.beginPath();context.arc(...u.xy,12,0,Math.PI*2);
      if (u.phase === "effect") { context.fillStyle=fill; context.fill(); }
      else { context.strokeStyle=fill; context.lineWidth=4; context.stroke(); }
    }
    for (const k of row.kills) {
      if (!k.xy || k.t>current || current-k.t>4) continue;
      context.fillStyle="#ff5454";context.fillRect(k.xy[0]-6,k.xy[1]-6,12,12);
    }
    const plantPosition = row.plant_xy?.[0];
    if (plantPosition && row.plant?.[0] <= current) {
      context.fillStyle = "#ffda75";
      context.fillRect(plantPosition[0]-6,plantPosition[1]-6,12,12);
    }
    const last = previous.at(-1);
    if (last && current-last[0]<1.3) {
      for (const p of last[1].filter(visible)) {
        if (row.kills.some(k => k.vid === p[0] && k.t<=current && k.t>=last[0])) continue;
        context.fillStyle=color(p[0],p[1]);context.beginPath();context.arc(p[2],p[3],9,0,Math.PI*2);context.fill();
        if (names) { context.font="20px system-ui"; context.strokeStyle="#101010";context.lineWidth=4;
          const name=row.names[p[0]] || p[0];context.strokeText(name,p[2]+12,p[3]);context.fillText(name,p[2]+12,p[3]); }
      }
    }
    slider.value=current;status.textContent=seconds(current)+" / "+seconds(row.end);
  }
  const play=button(tr("播放","Play"),() => {
    if (playing) { pause();return; }
    if (current>=row.end) current=0;
    playing=true;play.textContent=tr("暂停","Pause");let last=performance.now();
    function frame(now) {
      current=Math.min(row.end,current+(now-last)/1000*speed);
      last=now;draw();
      if (playing && current<row.end) timer=requestAnimationFrame(frame);
      else pause();
    }
    timer=requestAnimationFrame(frame);
  });
  function pause(){playing=false;cancelAnimationFrame(timer);play.textContent=tr("播放","Play");}
  stopPlayback=pause;
  controls.append(play,selector(tr("倍速","Speed"),[[.5,"0.5×"],[1,"1×"],[2,"2×"],[4,"4×"]],1,value=>speed=+value),
    checkbox(tr("显示对手","Opponents"),false,value=>{opponent=value;draw();}),
    checkbox(tr("显示昵称","Names"),true,value=>{names=value;draw();}),
    selector(tr("选手路线","Player route"),[["",tr("全队","All")],...row.players.map(p=>[p.id,p.name])],"",value=>{trail=value;draw();}),
    button("−",()=>{zoom=Math.max(1,zoom-.25);draw();}),button("+",()=>{zoom=Math.min(2.5,zoom+.25);draw();}));
  slider.oninput=()=>{current=Number(slider.value);draw();};
  for (const [label,t] of [[tr("开局","Open"),0],[tr("控图","Control"),15],[tr("执行","Execute"),row.execute],
    [tr("下包","Plant"),row.plant?.[0]],[tr("残局","Late round"),Math.max(0,row.end-10)]]) {
    if (Number.isFinite(t) && t<=row.end) phase.append(button(label,()=>{current=t;draw();}));
  }
  radar.onload=draw;
  panel.append(controls,canvas,slider,status,phase);
  const credit = node("a","setpos.gg");
  credit.href="https://setpos.gg";
  const license=node("a","CC BY 4.0");
  license.href="https://creativecommons.org/licenses/by/4.0/";
  const attribution=node("p","","map-credit muted");
  attribution.append(tr("雷达底图 ","Radar artwork by "),credit," · ",license,
    map.upperOnly ? tr(" · 仅显示有授权底图的上层"," · licensed upper floor only") : "");
  panel.append(attribution);
  draw();
  return second => {
    if (!Number.isFinite(second)) return;
    pause();
    current=Math.min(row.end, Math.max(0,second));
    draw();
  };
}

$("language").onclick = () => { language = language === "zh" ? "en" : "zh"; render(); };
$("import").onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  const original = data;
  try {
    if (file.size > 30*1024*1024) throw new Error("Size limit");
    const value = JSON.parse(await file.text());
    if (value.schema !== 1 || !Array.isArray(value.matches) || !Array.isArray(value.rounds) || !value.maps ||
        !value.matches.every(m => typeof m.id === "string" && typeof m.map === "string") ||
        !value.rounds.every(r => value.matches.some(m => m.id === r.match) && Array.isArray(r.players) &&
          Array.isArray(r.frames) && Array.isArray(r.utility) && Array.isArray(r.routes) &&
          Array.isArray(r.kills) && Array.isArray(r.trades) && Array.isArray(r.objective))) throw new Error("Invalid report");
    data = value; filters = {map:"",match:"",lineup:"",economy:"",from:"",to:"",order:"wins"}; detail = null; render();
    setStatus(tr("研究已导入","Research imported"));
  } catch {
    data = original; detail = null; render();
    setStatus(tr("无法读取该文件。请选择本站导出的研究 JSON。","Import failed. Choose a research JSON file exported by this site."));
  } finally { event.target.value = ""; }
};
render();
