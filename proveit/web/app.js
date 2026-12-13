// Demo + evidence page. Dynamic text is always set through textContent.
const NS = 'http://www.w3.org/2000/svg';
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const sv = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; };
const short = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const f3 = (x) => x.toFixed(3);
const sign = (x) => (x > 0 ? '+' : '') + x.toFixed(3);

let META = { backend: 'unknown' };
let RESULTS = null;
// Where answers come from. Served by `proveit serve`: the same origin (API = ''). Static export (GitHub Pages):
// config.json holds recorded answers for the sample questions and the live server's URL, used only while it answers.
let API = '';        // base URL for live questions; null when no live server is reachable
let CFG = null;      // static export config, null when served live
const withTimeout = (ms) => { const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal; };

// ---------- demo ----------
function highlight(text, answer) {
  const frag = document.createDocumentFragment();
  const a = (answer || '').trim();
  const i = a.length < 2 ? -1 : text.toLowerCase().indexOf(a.toLowerCase());
  if (i < 0) { frag.append(text); return frag; }
  frag.append(text.slice(0, i), el('mark', '', text.slice(i, i + a.length)), text.slice(i + a.length));
  return frag;
}

function chain(d) {
  const added = new Set(d.path.map((s) => s.pid));
  const seeds = d.passages.filter((p) => !added.has(p.pid));
  const adds = d.passages.filter((p) => added.has(p.pid));
  const shown = new Set(d.passages.map((p) => p.pid));
  const ghosts = [...new Set(d.path.map((s) => s.seed_pid).filter((x) => !shown.has(x)))]; // seeds dropped by the token budget
  const rows = Math.max(seeds.length + ghosts.length, adds.length, 1);
  const H = 44 + rows * 54;
  const svg = sv('svg', { viewBox: '0 0 560 ' + H, class: 'graphsvg', role: 'img', 'aria-label': 'Passages found by similarity and passages added through shared entities' });
  const ink2 = css('--ink-2'), good = css('--good'), surface = css('--surface'), ink = css('--ink');
  const pos = {};
  seeds.forEach((p, i) => { pos[p.pid] = [110, 44 + i * 54]; });
  ghosts.forEach((g, i) => { pos[g] = [110, 44 + (seeds.length + i) * 54]; });
  adds.forEach((p, i) => { pos[p.pid] = [450, 44 + i * 54]; });
  svg.append(sv('text', { x: 110, y: 16, fill: ink2, 'font-size': 11, 'text-anchor': 'middle' }, 'found by similarity'));
  if (adds.length) svg.append(sv('text', { x: 450, y: 16, fill: ink2, 'font-size': 11, 'text-anchor': 'middle' }, 'added through the graph'));
  d.path.forEach((e) => {
    const a = pos[e.seed_pid], b = pos[e.pid];
    if (!a || !b) return;
    svg.append(sv('path', { d: `M${a[0] + 62},${a[1]} C300,${a[1]} 260,${b[1]} ${b[0] - 62},${b[1]}`, fill: 'none', stroke: good, 'stroke-width': 1.6, pathLength: 1, class: 'link' }));
    svg.append(sv('text', { x: 365, y: b[1] - 7, fill: good, 'font-size': 10, 'text-anchor': 'middle' }, short(e.entity.replace(/^[a-z]+:/, ''), 22)));
  });
  const node = (p, color) => {
    const [x, y] = pos[p.pid];
    svg.append(sv('rect', { x: x - 62, y: y - 16, width: 124, height: 32, rx: 7, fill: surface, stroke: color }));
    svg.append(sv('text', { x, y: y + 4, fill: ink, 'font-size': 11, 'text-anchor': 'middle' }, short(p.title || p.pid, 19)));
  };
  seeds.forEach((p) => node(p, ink2));
  ghosts.forEach((g) => {
    const [x, y] = pos[g];
    svg.append(sv('rect', { x: x - 62, y: y - 16, width: 124, height: 32, rx: 7, fill: surface, stroke: ink2, 'stroke-dasharray': '4 3' }));
    svg.append(sv('text', { x, y: y + 4, fill: ink2, 'font-size': 10.5, 'text-anchor': 'middle' }, 'seed over budget'));
  });
  adds.forEach((p) => node(p, good));
  return svg;
}

// Relation paths HydraDB found between the entities the packed passages share (display only, never used for ranking).
function relpaths(c) {
  const box = el('div', 'rels');
  const head = el('div', 'rels-h', 'How the passages connect: ' + c.paths.length + ' relation path' + (c.paths.length === 1 ? '' : 's') + ' from HydraDB (algo.MSpaths, ' + c.ms + ' ms)');
  const list = el('ol', 'rel-list');
  c.paths.slice(0, 5).forEach((p) => {
    const li = el('li');
    p.nodes.forEach((n, i) => {
      if (i) {
        const r = p.rels[i - 1], fwd = r.from === p.nodes[i - 1].sid;
        li.append(el('span', 'rel', (fwd ? '' : '← ') + r.type.toLowerCase().replace(/_/g, ' ') + (fwd ? ' →' : '')));
      }
      li.append(el('span', 'ent', n.name));
    });
    list.append(li);
  });
  box.append(head, list);
  if (c.paths.length > 5) box.append(el('div', 'rels-more', (c.paths.length - 5) + ' more not shown'));
  return box;
}

function paint(id, title, sub, d, isGraph) {
  const c = $(id);
  c.replaceChildren(el('h3', '', title), el('div', 'sub', sub));
  if (d.error) { c.append(el('div', 'empty', d.error)); return; }
  const added = new Set(d.path.map((s) => s.pid));
  const chips = el('div', 'chips');
  chips.append(el('span', 'chip', 'retrieval ' + d.retrieval_ms + ' ms'), el('span', 'chip', 'reader ' + d.reader_ms + ' ms'), el('span', 'chip', d.passages.length + ' passages'));
  if (isGraph && added.size) chips.append(el('span', 'chip add', added.size + ' added through the graph'));
  c.append(el('div', 'answer', d.answer), chips);
  if (d.passages.length) c.append(chain(d));
  if (isGraph && d.chain && d.chain.paths.length) c.append(relpaths(d.chain));
  d.passages.forEach((p) => {
    const row = el('div', 'p');
    const h = el('b', '', p.title || p.pid);
    h.append(el('span', 'badge ' + (added.has(p.pid) ? 'graph' : 'dense'), added.has(p.pid) ? 'graph' : 'similarity'));
    const t = el('div', 't'); t.append(highlight(p.text, d.answer));
    row.append(h, t); c.append(row);
  });
}

function show(j) {
  paint('rag', 'Vector RAG', 'Closest passages by meaning only', j.rag, false);
  paint('graph', 'Graph retrieval', $('graphsub').textContent, j.graph, true);
}

async function ask(question) {
  const st = $('status'), go = $('go');
  const rec = CFG && CFG.answers[question.trim()];
  if (rec && API === null) {
    st.className = ''; st.textContent = 'Recorded answer from the live demo (' + CFG.exported_at + ', commit ' + CFG.git_sha + '). Cost when recorded: $' + rec.cost_usd;
    show(rec); return;
  }
  if (API === null) {
    st.className = 'err'; st.textContent = 'Live questions are offline right now: the demo server runs on the author\'s machine. The sample questions above replay real recorded answers.';
    return;
  }
  st.className = ''; st.textContent = 'Finding passages and answering (both sides run at once)…'; go.disabled = true;
  try {
    const r = await fetch(API + '/api/ask', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ question }) });
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      st.className = 'err';
      st.textContent = typeof j.detail === 'string' ? j.detail : 'Could not answer (error ' + r.status + '). Try again in a moment.';
      return;
    }
    const j = await r.json();
    if (j.rag.error && j.graph.error) { st.className = 'err'; st.textContent = 'Both retrievers failed: ' + j.graph.error; return; }
    st.textContent = 'Cost of this question, both answers: $' + j.cost_usd + (j.cost_usd === 0 ? ' (served from cache)' : '');
    show(j);
  } catch (e) {
    st.className = 'err'; st.textContent = 'Could not reach the server. Check your connection and try again.';
  } finally { go.disabled = false; }
}

$('f').addEventListener('submit', (e) => { e.preventDefault(); ask($('q').value); });

// ---------- screening ----------
const skey = (n) => n.trim().toLowerCase();
const steptext = (st) => [st.from, st.type.toLowerCase().replace(/_/g, ' '), st.to];

function relcard(r) {
  const c = el('div', 'relcard');
  const h = el('div', 'relh');
  h.append(el('b', '', r.name), el('span', 'badge graph', r.role), el('span', 'badge dense', r.hops === 1 ? 'direct' : '2 steps'),
    el('span', 'badge ' + (r.confirmed ? 'ok' : 'warn'), r.confirmed ? 'source names both' : 'not confirmed: check the source'));
  const path = el('div', 'relpath');
  r.path.forEach((st, i) => { const [a, rel, b] = steptext(st); if (i) path.append(el('br')); path.append(a + ' ', el('span', 'rel', rel), ' ' + b); });
  c.append(h, path);
  r.sources.forEach((x) => {
    const d = el('details', 'src');
    d.append(el('summary', '', 'Source: ' + (x.title || x.pid)), el('div', 't', short(x.text || '', 420)));
    c.append(d);
  });
  if (!r.sources.length) c.append(el('div', 'muted small', 'No source paragraph found for this link.'));
  return c;
}

function showScreen(j) {
  const host = $('sres'); host.replaceChildren();
  if (!j.found) {
    host.append(el('div', 'empty', '"' + j.name + '" is not in this demo\'s graph.'));
    if (j.suggestions && j.suggestions.length) {
      const chips = el('div', 'chips'); chips.append(el('span', 'muted small', 'Did you mean: '));
      j.suggestions.forEach((x) => { const b = el('button', 'chip', x.name); b.type = 'button'; b.onclick = () => { $('sq').value = x.name; screen(x.name); }; chips.append(b); });
      host.append(chips);
    }
    return;
  }
  const n1 = j.relatives.filter((r) => r.hops === 1).length, n2 = j.relatives.length - n1;
  host.append(el('h3', '', j.person.name + ': ' + n1 + ' direct and ' + n2 + ' two-step relatives in the graph'));
  if (j.relatives.length) host.append(el('p', 'muted small', j.confirmed + ' of ' + j.relatives.length + ' links are confirmed by a source paragraph that names both people.'));
  if (j.ambiguous && j.ambiguous.length) host.append(el('p', 'muted small', 'Other people share this name; showing the first match.'));
  if (j.error) host.append(el('div', 'empty', 'The graph could not be read just now. Try again.'));
  else if (!j.relatives.length) host.append(el('div', 'empty', 'No family links for this person in the graph.'));
  const grid = el('div', 'relgrid'); j.relatives.forEach((r) => grid.append(relcard(r))); host.append(grid);
}

async function screen(name) {
  const st = $('sstatus'), go = $('sgo');
  const rec = CFG && CFG.screens && CFG.screens[skey(name)];
  if (rec && API === null) {
    st.className = 'status'; st.textContent = 'Recorded result from the live demo (' + CFG.exported_at + ', commit ' + CFG.git_sha + ').';
    showScreen(rec); return;
  }
  if (API === null) {
    st.className = 'status err'; st.textContent = 'Live screening is offline right now: the demo server runs on the author\'s machine. The example people above replay real recorded results.';
    return;
  }
  st.className = 'status'; st.textContent = 'Reading the graph in HydraDB…'; go.disabled = true;
  try {
    const r = await fetch(API + '/api/screen', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ name }) });
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      st.className = 'status err'; st.textContent = typeof j.detail === 'string' ? j.detail : 'Could not screen (error ' + r.status + '). Try again in a moment.';
      return;
    }
    const j = await r.json();
    st.textContent = j.found ? 'Read from HydraDB in ' + j.ms + ' ms. No model call, no cost.' : '';
    showScreen(j);
  } catch (e) {
    st.className = 'status err'; st.textContent = 'Could not reach the server. Check your connection and try again.';
  } finally { go.disabled = false; }
}

$('sf').addEventListener('submit', (e) => { e.preventDefault(); screen($('sq').value); });

function screenChips(names) {
  const host = $('sex'); host.replaceChildren();
  names.forEach((n) => { const b = el('button', 'chip', n); b.type = 'button'; b.onclick = () => { $('sq').value = n; screen(n); }; host.append(b); });
}

function examples(xs) {
  const host = $('examples');
  let group = null, box = host;
  xs.forEach((x) => {
    if (x.group && x.group !== group) {
      group = x.group;
      host.append(el('div', 'ex-label', 'Real outcomes from the frozen run, ' + x.group + ' (' + x.total + ' of 496 questions):'));
      box = el('div', 'chips'); host.append(box);
    }
    const b = el('button', 'chip', short(x.question, 84)); b.type = 'button';
    b.onclick = () => { $('q').value = x.question; ask(x.question); };
    box.append(b);
  });
}

function meta(m) {
  META = m;
  $('graphsub').textContent = m.backend === 'hydradb'
    ? 'Closest passages, then passages linked through shared entities read from HydraDB'
    : 'Closest passages, then passages linked through shared entities (local preview on plain dicts, same algorithm)';
  const sub = document.querySelector('#graph .sub'); if (sub) sub.textContent = $('graphsub').textContent;
  $('screen-box').hidden = !m.screen;
  screenChips(m.screen_examples || []);
}

// config.json exists only in the static export; on the live server it is a 404 and the page talks to its own origin.
fetch('config.json').then((r) => (r.ok ? r.json() : null)).catch(() => null).then(async (cfg) => {
  if (!cfg) {
    fetch('/api/examples').then((r) => r.json()).then(examples);
    fetch('/api/meta').then((r) => r.json()).then(meta);
    return;
  }
  CFG = cfg; API = null;
  examples(cfg.examples); meta(cfg.meta);
  if (!cfg.live_api) return;
  try {
    const r = await fetch(cfg.live_api + '/api/meta', { signal: withTimeout(4000) });
    if (r.ok) { API = cfg.live_api; meta(await r.json()); }
  } catch (e) { /* live server off: replay only */ }
  $('status').textContent = API === null ? 'Live server offline: sample questions replay recorded answers.' : 'Live server online: ask anything.';
});

// ---------- evidence ----------
function bars(host, arms, key) {
  host.replaceChildren();
  arms.forEach((a) => {
    const row = el('div', 'bar' + (a.hero ? ' hero' : '') + (a.id === 'dense' ? ' base' : ''));
    const track = el('div', 'track'); const fill = el('div', 'fill'); fill.style.width = Math.max(0, a[key]) * 100 + '%'; track.append(fill);
    row.append(el('span', '', a.label), track, el('span', 'v', f3(a[key])));
    host.append(row);
  });
}

function table(host, head, rows, heroRow) {
  host.replaceChildren();
  const tr = el('tr'); head.forEach((h) => tr.append(el('th', '', h))); host.append(tr);
  rows.forEach((r, i) => { const t = el('tr', heroRow === i ? 'hero' : ''); r.forEach((c) => t.append(el('td', '', c))); host.append(t); });
}

const ci = (v) => `${sign(v[0])} [${sign(v[1])}, ${sign(v[2])}]`;

function showBench(key) {
  const b = RESULTS.benchmarks[key];
  document.querySelectorAll('.tabs button').forEach((t) => t.setAttribute('aria-pressed', String(t.dataset.b === key)));
  bars($('bars-f1'), b.arms, 'f1'); bars($('bars-ag'), b.arms, 'allgold');
  table($('paired'), ['Arm', 'F1 difference', 'All-gold difference', 'Exact match, only-this vs only-baseline'],
    b.paired_vs_dense.map((p) => [p.label, ci(p.f1), ci(p.allgold), p.em || 'not reported']));
  const hasLat = b.arms[0].retr_ms !== undefined;
  table($('arms'), ['Arm', 'EM', 'F1', 'Evidence recall', 'All-gold', '$ / question'].concat(hasLat ? ['Retrieval p50 ms'] : []),
    b.arms.map((a) => [a.label, f3(a.em), f3(a.f1), f3(a.recall), f3(a.allgold), a.usd.toFixed(5)].concat(hasLat ? [a.retr_ms.toFixed(1)] : [])),
    b.arms.findIndex((a) => a.hero));
  $('hops-wrap').hidden = !b.hops.length;
  if (b.hops.length) table($('hops'), ['Hops', 'Questions', 'Vector F1 / all-gold', 'Graph F1 / all-gold'],
    b.hops.map((h) => [String(h.hops), String(h.n), h.dense.map(f3).join(' / '), h.dsge.map(f3).join(' / ')]));
  $('verdict').textContent = b.summary;
  $('evnote').textContent = b.questions + ' questions' + (b.paired !== b.questions ? ' (' + b.paired + ' paired; the rest hit a content filter)' : '') + ', one run. EM is exact match; all-gold counts a question only when every needed paragraph was retrieved.';
}

fetch('static/results.json').then((r) => r.json()).then((j) => {
  RESULTS = j;
  const w = j.benchmarks['2wiki'], d = w.arms.find((a) => a.id === 'dense'), g = w.arms.find((a) => a.hero);
  $('headline').textContent = `On ${w.title}, the graph retrieved every source a question needs for ${(g.allgold * 100).toFixed(1)}% of questions, against ${(d.allgold * 100).toFixed(1)}% for vector RAG (${w.paired} questions).`;
  showBench('2wiki');
  document.querySelectorAll('.tabs button').forEach((t) => t.addEventListener('click', () => showBench(t.dataset.b)));
});
