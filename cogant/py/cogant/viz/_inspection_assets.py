"""Fixed, dependency-free styles and controls for a local run report."""

STYLE = """
:root{--ink:#152e42;--dim:#496174;--line:#d7e1e5;--teal:#007367;--frost:#eef4f5;
--mint:#cff6eb;--blue:#36689a;--rust:#963c24;--gold:#ffbe70;--paper:#fff}
*{box-sizing:border-box} [hidden],.js{display:none!important}
.enhanced .js:not([hidden]){display:flex!important}
html{scroll-padding-top:24px} body{margin:0;background:#f3f6f6;color:var(--ink);
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main,header>div,footer{max-width:1160px;margin:auto;padding:24px 32px}
header{background:#102e42;color:white;border-top:5px solid #44c9ab}
header>div{padding-block:30px 38px}
header p{color:#cee0e8;max-width:76ch;margin-bottom:0}
.corner,.row,nav,.filters,.tags{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.corner,.row{justify-content:space-between}
nav a{color:#d3f8ef;font-size:.93rem;text-underline-offset:5px}
.brand,.eyebrow,dt,th{font-size:.76rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase}
.brand{letter-spacing:.23em;color:#89ebd2}.eyebrow{color:var(--teal);margin:0 0 6px}
h1,h2,h3,p,dl{margin:0}h1,h2{letter-spacing:-.04em;line-height:1.13}
h1{font-size:clamp(2rem,5vw,3.5rem);margin:26px 0 12px}
h2{font-size:clamp(1.55rem,3vw,2rem)}h3,summary{font-size:1.1rem;font-weight:650}
small,.note,footer{font-size:.9rem;color:var(--dim)}.note{margin:6px 0 14px}
code,dd,.num,.tag,output{font: .88rem/1.55 ui-monospace,SFMono-Regular,Consolas,monospace}
code,td,dd,button,summary{overflow-wrap:anywhere}
.tag{font-size:.8rem;border-radius:5px;padding:4px 9px;display:inline-block;font-weight:650;
background:var(--frost);color:var(--ink)}
.good{background:var(--mint);color:#00564a}.warn{color:#774003;background:#ffebc9}
.bad{background:#ffe1d9;color:#8c311c}.headline .tag{font-size:1rem;padding:7px 13px}
section{margin:10px 0 24px}section+section{margin-top:36px}
.box,.tile,details{background:var(--paper);border:1px solid var(--line);border-radius:14px;
padding:22px;min-width:0}
.box,details{margin-top:14px}
.grid,.tiles,.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
.tiles{grid-template-columns:repeat(4,minmax(0,1fr));margin:16px 0}
.tile{padding:16px 18px}.big{font-size:2.15rem;letter-spacing:-.05em;line-height:1.4;
font-weight:650;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.sub{color:var(--dim);font-size:.9rem}.plus{color:var(--teal)}.minus{color:var(--rust)}
.split{grid-template-columns:1.15fr 1fr;align-items:center}
.plot{background:#102e42;color:#ecf7fa;border-radius:12px;padding:14px;min-width:0}
.plot .sub{color:#ccdde6;margin:6px;text-align:center}
svg{width:100%;max-height:435px;display:block}
.edge{stroke:#5f99ab;stroke-width:1.45;fill:none;opacity:.77}
.edge.hot{stroke:var(--gold);stroke-width:2.7;opacity:1;marker-end:url(#tip-hot)}
.faint{opacity:.15}.vertex{cursor:pointer}.vertex circle{fill:#89ebd2;stroke:#102e42;stroke-width:2}
.vertex.free circle{fill:white}.vertex text{font:bold 14px ui-monospace,monospace;fill:#102e42;text-anchor:middle}
.vertex.selected circle{fill:var(--gold);stroke:white;stroke-width:3}
.nodes{max-height:340px;overflow:auto;display:grid;gap:5px;padding:4px}
.nodes button{display:grid;grid-template-columns:34px 1fr;gap:5px;text-align:left;align-items:center}
.nodes small{display:block;font-size:.82rem;margin-top:2px}
button,input,select{max-width:100%;min-height:42px;font:inherit;border:1px solid #a9beca;border-radius:7px;
background:white;color:var(--ink);padding:8px 11px}
select{appearance:none;padding-right:32px;background:linear-gradient(45deg,transparent 50%,#152e42 50%) right 15px center / 6px 6px no-repeat,linear-gradient(135deg,#152e42 50%,transparent 50%) right 9px center / 6px 6px no-repeat}
button,summary,select{cursor:pointer}button:hover,button[aria-pressed=true]{background:#def7f0;border-color:#008575}
button[aria-pressed=true]{box-shadow:inset 4px 0 var(--teal)}
:focus-visible{outline:3px solid #d97908;outline-offset:2px}
.info{margin:10px 4px;padding:10px 0;border-top:1px solid var(--line);min-height:3em}
.info output{display:block;overflow-wrap:anywhere;max-height:9em;overflow:auto}
.filters{margin:14px 0;align-items:end}.filters label{display:grid;gap:5px;font-size:.92rem}
.filters input{width:100%;min-width:0}.filters label:first-child{flex:1;min-width:150px}.filters output{padding:10px 0}
.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;text-align:left;font-size:.94rem;
font-variant-numeric:tabular-nums}td,th{border-bottom:1px solid var(--line);padding:9px 7px}
th{color:var(--dim);font-size:.72rem}td:first-child,th:first-child{padding-left:0}
tr:last-child td{border-bottom:0}.change td:nth-child(2){width:44%}
meter{display:block;width:100%;height:15px;min-width:45px;accent-color:var(--teal)}
meter::-webkit-meter-bar{background:var(--frost);border:0}
meter::-webkit-meter-optimum-value{background:var(--teal)}
.meter{width:35%}.time{text-align:right;white-space:nowrap}
details[open]>summary{margin-bottom:15px}
dt{color:var(--dim)}dd{margin:2px 0 12px}.hash{font-size:.82rem}
.attention{padding:12px 16px;border-left:4px solid #b9630c;background:#fff4e1;margin-top:14px;
border-radius:4px;color:#6b3904}
footer{border-top:1px solid var(--line);padding-bottom:44px}footer a{color:var(--teal)}
@media(max-width:800px){.grid,.split{grid-template-columns:1fr}.tiles{grid-template-columns:1fr 1fr}
main,header>div,footer{padding:18px}.box,.tile,details{padding:15px}.grid{gap:0}
nav{gap:9px}.nodes{max-height:265px}.headline{gap:0}.headline .tag{margin:10px 0}}
@media(max-width:480px){.filters label:first-child{flex:1 0 100%}.filters label{min-width:0}.tiles{gap:8px}.tile{padding:11px}th{letter-spacing:0}td,th{padding:8px 4px}
.change table,.change tbody,.change tr,.change td{display:block}.change thead{position:absolute;clip-path:inset(100%)}
.change td,.change td:nth-child(2){width:100%;border:none;padding:3px 0}
.change td:nth-child(n+3)::before{content:attr(data-label) "  ";font-weight:600}
.change tr{padding:9px 0;border-bottom:1px solid var(--line)}
.meter{width:23%}.tag{font-size:.74rem}nav a{font-size:.88rem}}
@media print{body{background:white;font-size:10pt}main,header>div,footer{padding:5px}
header,header p,.brand{background:white;color:#102e42}nav,.enhanced .js:not([hidden]){display:none!important}
.tiles{grid-template-columns:repeat(4,1fr)}.nodes,.scroll,.info output{overflow:visible;max-height:none}
.split{display:block}button,td,tr,.tile,.plot{break-inside:avoid}svg{max-height:300px}
details{break-before:auto}header,.plot,.tag{print-color-adjust:exact}}
"""

SCRIPT = """
'use strict';
document.querySelectorAll('.explorer').forEach(panel => {
  const vertices = panel.querySelectorAll('[data-vertex]');
  const buttons = panel.querySelectorAll('[data-pick]');
  const edges = panel.querySelectorAll('.edge');
  const detail = panel.querySelector('output');
  function focusNode(id) {
    const related = new Set([id]);
    const links = [];
    for (const edge of edges) {
      const {from,to,label} = edge.dataset;
      const active = id === from || id === to;
      if (active) {
        related.add(from);
        related.add(to);
        links.push(label);
      }
      edge.classList.toggle('hot',active);
      edge.classList.toggle('faint',id !== null && !active);
    }
    for (const dot of vertices) {
      dot.classList.toggle('selected',dot.dataset.vertex === id);
      dot.classList.toggle('faint',id !== null && !related.has(dot.dataset.vertex));
    }
    for (const b of buttons) {
      b.setAttribute('aria-pressed',String(b.dataset.pick === id));
    }
    detail.textContent = id === null ? 'All preview relationships shown.' :
      buttons[Number(id)].dataset.label + ' · ' + (links.join(' / ') || 'No preview links');
  }
  for (const dot of vertices) {
    dot.addEventListener('click',() => {
      const id = dot.dataset.vertex;
      focusNode(id);
      buttons[Number(id)].scrollIntoView({block:'nearest'});
    });
  }
  for (const b of buttons) b.addEventListener('click',() => focusNode(b.dataset.pick));
  panel.querySelector('[data-reset]').addEventListener('click',() => focusNode(null));
});
document.querySelectorAll('.change').forEach(panel => {
  const search = panel.querySelector('input');
  const type = panel.querySelector('select');
  const rows = panel.querySelectorAll('tbody tr');
  const update = () => {
    const query = search.value.trim().toLowerCase();
    let count = 0;
    for (const row of rows) {
      row.hidden = (type.value !== 'all' && !row.dataset.kind.startsWith(type.value))
        || !row.textContent.toLowerCase().includes(query);
      if (!row.hidden) count++;
    }
    panel.querySelector('output').textContent = count + ' of ' + rows.length + ' rows';
  };
  search.addEventListener('input',update);
  type.addEventListener('change',update);
  update();
});
document.documentElement.classList.add('enhanced');
"""
