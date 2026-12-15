// Demo + evidence page. Dynamic text is always set through textContent.
const NS = 'http://www.w3.org/2000/svg';
const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const sv = (tag, attrs, text) => { const e = document.createElementNS(NS, tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text !== undefined) e.textContent = text; return e; };
const short = (s, n) => (s.length > n ? s.slice(0, n - 1) + '…' : s);
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const f3 = (x) => x.toFixed(3);
const sign = (x) => (x > 0 ? '+' : '') + x.toFixed(3);
const appScript = document.currentScript;
const RELEASE = JSON.parse($('demo-release').textContent);

let META = { backend: 'unknown' };
let RESULTS = null;
// Where answers come from. Served by `proveit serve`: the same origin (API = ''). Static export (GitHub Pages):
// config.json holds recorded answers for the sample questions and the live server's URL, used only while it answers.
let API = '';        // base URL for live questions; null when no live server is reachable
let CFG = null;      // static export config, null when served live
const withTimeout = (ms) => { const c = new AbortController(); setTimeout(() => c.abort(), ms); return c.signal; };


const reviewVersions = {
  '8.0.0': {
    decision: 'The v8.0.0 docs describe a single curve. Verify list behavior on this exact release before approving the change.',
    source: 'review-source-earlier',
  },
  '8.6.0': {
    decision: 'The v8.6.0 docs explicitly describe a list. Cite this release in your upgrade review and test the configuration on the version you deploy.',
    source: 'review-source-later',
  },
};
const reviewButtons = document.querySelectorAll('[data-review-version]');
function updateReview(version) {
  reviewButtons.forEach((button) => button.setAttribute('aria-pressed', String(button.dataset.reviewVersion === version)));
  $('review-version').textContent = 'v' + version;
  $('review-decision').textContent = reviewVersions[version].decision;
  $('review-copy-status').textContent = '';
  $('review-copy-fallback').hidden = true;
}
reviewButtons.forEach((button) => button.addEventListener('click', () => updateReview(button.dataset.reviewVersion)));
$('copy-review').addEventListener('click', async () => {
  const version = $('review-version').textContent.slice(1);
  const review = reviewVersions[version];
  const note = 'Node.js TLS ecdhCurve · v' + version + '\n' + review.decision + '\nSource: ' + $(review.source).href;
  try {
    await navigator.clipboard.writeText(note);
    $('review-copy-status').textContent = 'Review note copied.';
  } catch {
    const field = $('review-copy-fallback');
    field.value = note;
    field.hidden = false;
    field.select();
    $('review-copy-status').textContent = 'Select and copy the review note below.';
  }
});
if (RELEASE?.cases.some((item) => item.id === 'node-tls-ecdhcurve')) {
  $('review-retrieval-link').hidden = false;
}

const caseURL = (id, source) => '#' + new URLSearchParams(source ? {case: id, source} : {case: id});

function renderCase() {
  const state = new URLSearchParams(location.hash.slice(1));
  const requested = state.get('case');
  const selected = RELEASE.cases.find((item) => item.id === requested);
  const item = selected || RELEASE.cases.find((entry) => entry.id === RELEASE.default_case_id);
  const requestedSource = selected ? state.get('source') : null;
  const sourceID = requestedSource || item.default_source;
  const source = Object.hasOwn(item.sources, sourceID) ? item.sources[sourceID] : null;
  $('release-state').textContent = requested && !selected ? 'That case is unavailable. Showing the featured case.' : '';
  if (requestedSource && !source) $('release-state').textContent = 'That source is unavailable in this case.';
  $('case-nav').replaceChildren(...RELEASE.cases.map((entry) => {
    const link = el('a', '', entry.label);
    link.href = caseURL(entry.id);
    if (entry === item) link.setAttribute('aria-current', 'true');
    return link;
  }));
  $('case-run').textContent = item.run_label || `Recorded · ${RELEASE.dataset} ${RELEASE.split} · ${RELEASE.budget_tokens.toLocaleString()} tokens`;
  $('case-question').textContent = item.question;
  $('case-note').textContent = item.note;
  const reviewerSelected = Boolean(item.run_label);
  $('case-source-heading').textContent = reviewerSelected ? 'Reviewer-selected change records' : 'Required sources';
  const methods = [['dense', 'Vector RAG'], ['dsge', 'HopGraph']];
  const coverage = (arm, pid) => item.arms[arm].pids.includes(pid);
  $('case-answers').replaceChildren(...methods.map(([arm, label]) => {
    const block = el('div', 'case-answer');
    const count = item.gold_pids.filter((pid) => coverage(arm, pid)).length;
    block.append(el('dt', '', label), el('dd', '', item.arms[arm].answer),
      el('dd', 'muted small', `${count} of ${item.gold_pids.length} ${reviewerSelected ? 'reviewed change records' : 'required sources'}`));
    return block;
  }));
  const sourceLabel = (arm, label, pid) => label + (coverage(arm, pid) ? ' retrieved' : ' missed');
  $('case-sources').replaceChildren(...item.gold_pids.map((pid) => {
    const link = el('a', 'source-row');
    link.href = caseURL(item.id, pid);
    if (pid === sourceID) link.setAttribute('aria-current', 'true');
    link.append(el('strong', '', item.sources[pid].title),
      el('span', '', methods.map(([arm, label]) => sourceLabel(arm, label, pid)).join(' · ')));
    return link;
  }));
  $('case-source').hidden = !source;
  if (source) {
    $('source-title').textContent = source.title;
    if (item.run_label && sourceID.startsWith('chg')) $('source-title').append(' (generated summary)');
    $('source-membership').textContent = methods.map(([arm, label]) => sourceLabel(arm, label, sourceID)).join(' · ');
    $('source-url').href = source.url;
    $('source-url').textContent = item.run_label ? 'Read the document version in the dataset' : 'Read source on Wikipedia';
    $('source-excerpt').hidden = !source.excerpt;
    $('source-excerpt').textContent = source.excerpt || '';
  }
  $('case-passage-lists').replaceChildren(...methods.map(([arm, label]) => {
    const block = el('div');
    const list = el('ol');
    for (const pid of item.arms[arm].pids) {
      const li = el('li');
      const link = el('a', '', item.sources[pid].title);
      link.href = caseURL(item.id, pid);
      li.append(link); list.append(li);
    }
    block.append(el('h3', '', label), list);
    return block;
  }));
  $('case-context').open = false;
  $('workbench').hidden = false;
}

if (RELEASE) {
  renderCase();
  addEventListener('hashchange', () => {
    renderCase();
    const state = new URLSearchParams(location.hash.slice(1));
    if (state.has('source') && !$('case-source').hidden) $('source-title').focus();
    else if (state.has('case')) {
      $('case-question').tabIndex = -1;
      $('case-question').focus();
    }
  });
}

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

// Scoped Q&A: the graph side has no hop edges. HydraDB's version entity picks the passages, so draw that link.
function scopeChain(d) {
  const read = d.scope.reads[0], rows = Math.max(d.passages.length, 1), H = 44 + rows * 54;
  const svg = sv('svg', { viewBox: '0 0 560 ' + H, class: 'graphsvg', role: 'img', 'aria-label': 'The version entity read from the graph store and the passages it scopes' });
  const ink2 = css('--ink-2'), good = css('--good'), surface = css('--surface'), ink = css('--ink');
  const mid = 44 + ((rows - 1) * 54) / 2;
  svg.append(sv('text', { x: 110, y: 16, fill: ink2, 'font-size': 11, 'text-anchor': 'middle' }, 'read from the graph'));
  svg.append(sv('text', { x: 450, y: 16, fill: ink2, 'font-size': 11, 'text-anchor': 'middle' }, 'passages in that scope'));
  svg.append(sv('rect', { x: 48, y: mid - 20, width: 124, height: 40, rx: 7, fill: surface, stroke: good }));
  svg.append(sv('text', { x: 110, y: mid + 4, fill: ink, 'font-size': 11, 'text-anchor': 'middle' }, short(read.entity.replace(/^[a-z]+:/, ''), 19)));
  d.passages.forEach((p, i) => {
    const y = 44 + i * 54;
    svg.append(sv('path', { d: `M172,${mid} C300,${mid} 260,${y} ${388},${y}`, fill: 'none', stroke: good, 'stroke-width': 1.6, pathLength: 1, class: 'link' }));
    svg.append(sv('rect', { x: 388, y: y - 16, width: 124, height: 32, rx: 7, fill: surface, stroke: good }));
    svg.append(sv('text', { x: 450, y: y + 4, fill: ink, 'font-size': 11, 'text-anchor': 'middle' }, short(p.title || p.pid, 19)));
  });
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
  if (d.refused) chips.append(el('span', 'chip add', 'refused: version not in corpus'));
  if (d.scope && d.scope.projects.length) chips.append(el('span', 'chip', 'scope: ' + d.scope.projects.join(', ') + (d.scope.versions.length ? ' ' + d.scope.versions.join(', ') : ' (all versions)')));
  if (d.scope && d.scope.reads && d.scope.reads.length) chips.append(el('span', 'chip add', 'scope read from ' + d.scope.store + ': ' + d.scope.reads.map((r) => r.entity + ' (' + (r.sources === null ? 'over cap' : r.sources + ' sources') + ')').join(', ') + ' in ' + Math.max(...d.scope.reads.map((r) => r.ms)) + ' ms'));
  if (d.scope && !d.refused) chips.append(el('span', 'chip', d.scope.change_records + ' change records · ' + d.scope.document_passages + ' document passages'));
  if (d.support) chips.append(el('span', 'chip' + (d.support.missing.length ? ' add' : ''), d.support.missing.length ? 'not in the passages: ' + d.support.missing.join(', ') : 'all ' + d.support.checked + ' specific terms appear in the passages'));
  if (d.citations) chips.append(el('span', 'chip' + (d.citations.ok ? '' : ' add'), d.citations.ok ? 'SelfGraph check_citations: every claim cites a passage that holds its terms' :
    'SelfGraph check_citations: ' + [d.citations.unknown.length ? 'cites passage ' + d.citations.unknown.join(', ') + ' that was not given' : '', d.citations.uncited ? d.citations.uncited + ' sentence(s) without a citation' : '',
      d.citations.unsupported.length ? d.citations.unsupported.map((u) => 'not in the cited passage: ' + u.missing.join(', ')).join('; ') : ''].filter(Boolean).join('; ')));
  c.append(el('div', 'answer', d.answer), chips);
  if (d.passages.length) c.append(isGraph && d.scope && d.scope.reads && d.scope.reads.length && !d.path.length ? scopeChain(d) : chain(d));
  if (isGraph && d.chain && d.chain.paths.length) c.append(relpaths(d.chain));
  d.passages.forEach((p) => {
    const row = el('div', 'p');
    const h = el('b', '', p.title || p.pid);
    h.append(el('span', 'badge ' + (added.has(p.pid) ? 'graph' : 'dense'), added.has(p.pid) ? 'graph' : (isGraph && META.backend === 'vqs' ? 'scoped' : 'similarity')));
    const t = el('div', 't'); t.append(highlight(p.text, d.answer));
    row.append(h, t); c.append(row);
  });
}

function graphSubtitle() {
  if (META.backend === 'vqs') return 'Scoped to the project and version the question names, read from graph entities (HydraDB once its load is verified, otherwise the same rows in memory; each answer says which); refuses versions the corpus lacks';
  return META.backend === 'dict'
    ? 'Closest passages, then passages linked through shared entities (in-memory graph)'
    : 'Closest passages, then passages linked through shared entities read from HydraDB';
}

function show(j) {
  paint('rag', 'Vector RAG', 'Closest passages by meaning only', j.rag, false);
  paint('graph', 'Graph retrieval', graphSubtitle(), j.graph, true);
}

let activeAsk = false;
async function ask(question) {
  const st = $('status'), go = $('go');
  if (activeAsk) return;
  const rec = CFG && CFG.answers[question.trim()];
  if (rec) {
    st.className = '';
    st.textContent = 'Recorded answer from the live demo (' + CFG.exported_at + ', commit ' + CFG.git_sha + ').';
    show(rec);
    return;
  }
  if (API === null) {
    st.className = 'err';
    st.textContent = 'Live retrieval is unavailable. Recorded cases are still available.';
    return;
  }
  const request = new AbortController();
  activeAsk = true;
  const timer = setTimeout(() => request.abort(), 50000);
  st.className = '';
  st.textContent = 'Finding passages and answering?';
  go.disabled = true;
  try {
    let response;
    try {
      response = await fetch(API + '/api/ask', {
        method: 'POST', headers: {'content-type': 'application/json'},
        body: JSON.stringify({question}), signal: request.signal,
      });
    } catch (error) {
      st.className = 'err';
      st.textContent = error.name === 'AbortError'
        ? 'The live request timed out and may still be finishing.'
        : 'The live connection failed. Recorded cases are still available.';
      return;
    }
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      const retry = Number(response.headers.get('Retry-After'));
      const reference = response.headers.get('X-Request-ID');
      const messages = {
        budget_exhausted: 'The live demo budget has been reached.',
        rate_limit: 'The question rate limit was reached.',
        busy: 'The live service is busy.',
        timeout: 'The live request timed out and may still be finishing.',
        dependency_unavailable: 'Live retrieval is unavailable.',
      };
      st.className = 'err';
      st.textContent = (messages[result?.code] || (response.status === 422 ? 'Enter a question of 3 to 300 characters.' :
        response.status === 429 ? 'The live service is limiting requests.' : 'Live request failed (HTTP ' + response.status + ').')) +
        (retry > 0 ? ' Try again in ' + retry + ' seconds.' : '') + (reference ? ' Reference ' + reference + '.' : '');
      return;
    }
    const validSide = (side) => side && (typeof side.error === 'string' ||
      (typeof side.answer === 'string' && Array.isArray(side.passages) && Array.isArray(side.path)));
    if (!validSide(result?.rag) || !validSide(result?.graph)) {
      st.className = 'err';
      st.textContent = 'The live service returned an unreadable response.';
      return;
    }
    try {
      show(result);
      st.textContent = result.rag.error || result.graph.error
        ? 'One live answer is unavailable. The other result is shown below.'
        : 'Both live answers returned. Estimated model cost $' + result.cost_usd + '.';
    } catch (error) {
      console.error('Live result render failed', error.name);
      st.className = 'err';
      st.textContent = 'The response arrived, but its evidence could not be displayed.';
    }
  } finally {
    clearTimeout(timer);
    activeAsk = false;
    go.disabled = false;
  }
}

$('f').addEventListener('submit', (e) => { e.preventDefault(); ask($('q').value); });

function meta(m) {
  META = m;
  const sub = document.querySelector('#graph .sub');
  if (sub) sub.textContent = graphSubtitle();
}

// config.json exists only in the static export; on the live server it is a 404 and the page talks to its own origin.
async function startDemo() {
  if (RELEASE) {
    API = null;
    $('ask').hidden = !RELEASE.live_api;
    if (RELEASE.live_api) {
      const check = $('check-live');
      check.hidden = false;
      const checkReadiness = async () => {
        check.disabled = true;
        $('go').disabled = true;
        $('live-readiness').textContent = 'Checking live availability?';
        API = null;
        try {
          const response = await fetch(RELEASE.live_api + '/readyz', {signal: withTimeout(4000), cache: 'no-store'});
          const info = await response.json();
          if (response.ok && info.ready === true) {
            API = RELEASE.live_api;
            META.backend = info.backend;
          }
        } catch (error) { console.info('Live readiness check failed', error.name); }
        $('live-readiness').textContent = API === null ? 'Live retrieval is unavailable. Recorded cases are available above.' : 'Live retrieval is available.';
        check.disabled = false;
        $('go').disabled = API === null;
      };
      check.addEventListener('click', () => { if (!activeAsk) checkReadiness(); });
      await checkReadiness();
    }
    return;
  }
  const cfg = await fetch('config.json').then((r) => (r.ok ? r.json() : null)).catch(() => null);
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
}
startDemo();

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

function showVqs(v) {
  if (!v) { $('versionqa').hidden = true; return; }
  const f = (x) => x.toFixed(3);
  $('vqs-sub').textContent = `${v.rows} questions scored from the official test split (869 rows; 163 held out as dev; ${v.groups} distinct groups), run once. Accuracy is judged against the gold answer.`;
  $('vqs-verdict').textContent = v.summary;
  table($('vqs-arms'), ['Arm', 'Accuracy', 'Per distinct question', '$ / question', 'Retrieval p50 / p95 ms', 'End to end p50 ms'],
    v.arms.map((a) => [a.label, f(a.acc), f(a.per_text), a.usd.toFixed(5), a.retr_p50 + ' / ' + a.retr_p95, String(a.e2e_p50)]), v.arms.findIndex((a) => a.hero));
  table($('vqs-paired'), ['Comparison', 'Difference', 'Rows / groups'], v.paired.map((p) => [p.label, ci(p.d), p.rows + ' / ' + p.groups]));
  const ids = ['naive', 'hybrid', 'vfilter', 'vfilter-diff', 'graph', 'graph-dict'];
  table($('vqs-types'), ['Question type', 'n'].concat(v.arms.map((a) => a.label)), v.types.map((t) => [t.type, String(t.n)].concat(ids.map((i) => f(t[i])))));
  $('vqs-report').href = v.report;
}

fetch(RELEASE?.benchmark_url || appScript.dataset.benchmarkUrl).then((r) => {
  if (!r.ok) throw new Error('benchmark asset unavailable');
  return r.json();
}).then((j) => {
  RESULTS = j;
  const w = j.benchmarks['2wiki'], d = w.arms.find((a) => a.id === 'dense'), g = w.arms.find((a) => a.hero);
  $('headline').textContent = `On ${w.title}, the graph retrieved every source a question needs for ${(g.allgold * 100).toFixed(1)}% of questions, against ${(d.allgold * 100).toFixed(1)}% for vector RAG (${w.paired} questions).`;
  showBench('2wiki');
  showVqs(j.versionqa);
  document.querySelectorAll('.tabs button').forEach((t) => t.addEventListener('click', () => showBench(t.dataset.b)));
}).catch(() => {
  $('verdict').textContent = 'The interactive benchmark table is unavailable. The reports above are still available.';
});

// ---- Library of recorded documentation questions (proveit/web/library.json, scripts/make_library.py) ----
const OUTCOME = {'both right': 'Both answered correctly', 'graph right, vector wrong': 'Only HopGraph was right',
  'vector right, graph wrong': 'Only vector RAG was right', 'both wrong': 'Both missed it'};
function srcList(side, scope) {
  const ol = el('ol', 'lib-sources');
  side.sources.forEach((p) => {
    const hit = scope.versions.length && scope.versions.some((v) => p.version === v || p.version.startsWith(v + ' ') || p.version.endsWith(' to ' + v) || p.version.startsWith(v + ' to'));
    const li = el('li', hit ? 'in-scope' : '');
    li.append(el('span', 'badge ' + (hit ? 'graph' : 'dense'), p.version), ' ', el('b', '', p.project + ' › ' + p.document),
      el('span', 'muted small', ' · ' + p.kind));
    const d = el('details'); d.append(el('summary', '', 'Passage'), el('blockquote', '', p.text));
    if (p.url) { const a = el('a', '', 'Open the document version'); a.href = p.url; d.append(a); }
    li.append(d); ol.append(li);
  });
  return ol;
}
// Scope path for a recorded case: question -> project -> version -> the passages HopGraph read (from the case data, no model call).
function inScope(p, scope) {
  return scope.versions.some((v) => p.version === v || p.version.startsWith(v + ' ') || p.version.endsWith(' to ' + v) || p.version.startsWith(v + ' to'));
}
function scopePath(c) {
  const proj = c.scope.projects[0] || 'no project named', vers = c.scope.versions.length ? c.scope.versions : ['all versions'];
  const read = c.graph.sources.slice(0, 6), more = c.graph.sources.length - read.length;
  const rows = Math.max(vers.length, read.length, 1), H = 40 + rows * 40;
  const svg = sv('svg', { viewBox: '0 0 640 ' + H, class: 'graphsvg', role: 'img', 'aria-label': 'Path from the question to the passages HopGraph read' });
  const ink2 = css('--ink-2'), good = css('--good'), surface = css('--surface'), ink = css('--ink');
  const box = (x, y, w, label, color, dash) => {
    svg.append(sv('rect', { x: x - w / 2, y: y - 14, width: w, height: 28, rx: 7, fill: surface, stroke: color, 'stroke-dasharray': dash || '' }));
    svg.append(sv('text', { x, y: y + 4, fill: ink, 'font-size': 11, 'text-anchor': 'middle' }, short(label, Math.floor(w / 6.4))));
  };
  const link = (a, b) => svg.append(sv('path', { d: `M${a[0]},${a[1]} C${(a[0] + b[0]) / 2},${a[1]} ${(a[0] + b[0]) / 2},${b[1]} ${b[0]},${b[1]}`, fill: 'none', stroke: good, 'stroke-width': 1.5, class: 'link' }));
  [['question names', 70], ['project › version', 215], ['passages HopGraph read', 520]].forEach(([t, x]) => svg.append(sv('text', { x, y: 16, fill: ink2, 'font-size': 11, 'text-anchor': 'middle' }, t)));
  const mid = 40 + (rows * 40) / 2 - 4;
  box(70, mid, 110, proj, ink2);
  vers.forEach((v, i) => {
    const y = 40 + i * 40 + 4;
    box(215, y, 130, v, good); link([125, mid], [150, y]);
    read.forEach((p, j) => { if (c.scope.versions.length && inScope(p, c.scope) && (p.version === v || p.version.includes(v))) link([280, y], [420, 40 + j * 40 + 4]); });
  });
  read.forEach((p, j) => box(520, 40 + j * 40 + 4, 200, p.version + ' · ' + p.kind, inScope(p, c.scope) ? good : ink2, inScope(p, c.scope) ? '' : '4 3'));
  if (more > 0) svg.append(sv('text', { x: 520, y: H - 6, fill: ink2, 'font-size': 10, 'text-anchor': 'middle' }, '+' + more + ' more passages'));
  return svg;
}
function showLib(lib, id) {
  const c = lib.cases.find((x) => x.id === id) || lib.cases[0];
  document.querySelectorAll('#lib-list button').forEach((b) => b.setAttribute('aria-current', String(b.dataset.id === c.id)));
  const box = $('lib-case'); box.replaceChildren();
  box.append(el('p', 'muted small', c.type), el('h3', 'lib-q', c.question));
  const scope = el('p', 'scope');
  scope.append('Scoped to: ', el('b', '', c.scope.projects.join(', ') || 'no project named'),
    c.scope.versions.length ? ' › versions ' + c.scope.versions.join(', ') : ' (no version named)');
  box.append(scope, scopePath(c));
  const vin = c.vector.sources.filter((p) => inScope(p, c.scope)).length, gin = c.graph.sources.filter((p) => inScope(p, c.scope)).length;
  if (c.scope.versions.length) box.append(el('p', 'muted small', `Passages from the named version: HopGraph ${gin} of ${c.graph.sources.length}, vector RAG ${vin} of ${c.vector.sources.length}. Solid green boxes are from the named version; dashed boxes are other versions or change records.`));
  const grid = el('div', 'case-answers');
  [['Vector RAG', c.vector], ['Metadata filter', c.filter], ['HopGraph', c.graph]].forEach(([label, side]) => {
    const blk = el('div', 'case-answer');
    blk.append(el('dt', '', label), el('dd', '', side.answer), el('dd', 'muted small', side.correct ? 'Judged correct' : 'Judged incorrect'));
    grid.append(blk);
  });
  box.append(el('p', 'verdict-chip', OUTCOME[c.outcome]), grid);
  const ref = el('details'); ref.append(el('summary', '', 'Reference answer'), el('p', '', c.reference)); box.append(ref);
  const cols = el('div', 'cols');
  [['Passages vector RAG read', c.vector], ['Passages the filter read', c.filter], ['Passages HopGraph read', c.graph]].forEach(([label, side]) => {
    const col = el('div'); col.append(el('h3', '', label), srcList(side, c.scope)); cols.append(col);
  });
  box.append(cols);
}
function initLib(lib) {
  const types = [...new Set(lib.cases.map((c) => c.type))];
  let active = null;
  const draw = () => {
    const list = $('lib-list'); list.replaceChildren();
    lib.cases.filter((c) => !active || c.type === active).forEach((c) => {
      const li = el('li'); const b = el('button', '', short(c.question, 96)); b.type = 'button'; b.dataset.id = c.id;
      b.append(el('span', 'tag ' + (c.outcome === 'graph right, vector wrong' ? 'win' : ''), OUTCOME[c.outcome]));
      b.addEventListener('click', () => showLib(lib, c.id)); li.append(b); list.append(li);
    });
    const win = lib.cases.find((c) => c.outcome === 'graph right, vector wrong' && (!active || c.type === active));
    const first = win ? list.querySelector(`button[data-id="${win.id}"]`) : list.querySelector('button'); if (first) showLib(lib, first.dataset.id);
  };
  const chips = $('lib-types'); chips.replaceChildren();
  [['All types', null], ...types.map((t) => [t, t])].forEach(([label, t]) => {
    const b = el('button', 'chip', label); b.type = 'button'; b.setAttribute('aria-pressed', String(t === active));
    b.addEventListener('click', () => { active = t; chips.querySelectorAll('button').forEach((x) => x.setAttribute('aria-pressed', String(x === b))); draw(); });
    chips.append(b);
  });
  draw();
}

// ---- Generated upgrade review (proveit/web/review.json, scripts/make_review.py): stored records between two versions ----
Promise.all([
  fetch(appScript.dataset.reviewUrl).then((r) => { if (!r.ok) throw new Error('review data unavailable'); return r.json(); }),
  fetch(appScript.dataset.depsUrl).then((r) => (r.ok ? r.json() : null)).catch(() => null),
]).then(([R, D]) => {
  const sel = { p: $('gen-project'), a: $('gen-from'), b: $('gen-to') }, names = Object.keys(R.projects).sort();
  const opts = (node, items, pick) => { node.replaceChildren(...items.map((v) => { const o = el('option', '', v); o.value = v; return o; })); node.value = pick; };
  let rows = [], header = '', kind = '';
  const count = () => $('gen-count') || $('gen-copy').insertAdjacentElement('afterend', Object.assign(el('span', 'muted small'), { id: 'gen-count' }));
  const link = (project, v, r) => { const u = D && D.projects[project] && D.projects[project][v] && D.projects[project][v].u; return u || ''; };
  // The note holds exactly the ticked rows, each with its source: the release-notes link where one is stored, else the document family.
  const note = () => {
    const picked = [...document.querySelectorAll('#gen-list input[type=checkbox]')].filter((c) => c.checked).map((c) => rows[+c.dataset.i]);
    count().textContent = picked.length + ' of ' + Math.min(rows.length, 40) + ' selected';
    $('gen-copy').disabled = !picked.length;
    return picked.length ? header + '\n' + picked.map((x) => `- [${x.v}] ${x.t.replace(/\s+/g, ' ')} (source: ${x.src})`).join('\n') + `\nSource: VersionQA-Software corpus, ${picked.length} of ${rows.length} stored ${kind}s selected` : '';
  };
  const draw = () => {
    const P = R.projects[sel.p.value], vs = P.versions, i = vs.indexOf(sel.a.value), j = vs.indexOf(sel.b.value), list = $('gen-list');
    list.replaceChildren(); rows = [];
    if (i < 0 || j <= i) { $('gen-summary').textContent = 'Pick an older version in "From" and a newer one in "To".'; count().textContent = ''; $('gen-copy').disabled = true; return; }
    if (P.kind === 'docs') {
      Object.keys(P.pairs).forEach((key) => { const [a, b] = key.split('>'); if (vs.indexOf(a) >= i && vs.indexOf(b) <= j) P.pairs[key].forEach((id) => rows.push({ v: a + ' → ' + b, t: R.records[id].t, f: R.records[id].f, src: R.records[id].f + ' (document diff ' + a + ' → ' + b + ')' })); });
    } else {
      for (let k = i; k < j; k++) (P.notes[vs[k + 1]] || []).forEach((id) => rows.push({ v: vs[k + 1], t: R.records[id].t, f: R.records[id].f, src: link(sel.p.value, vs[k + 1]) || R.records[id].f }));
    }
    kind = P.kind === 'docs' ? 'change record' : 'release-note passage';
    header = `${sel.p.value} ${vs[i]} → ${vs[j]}`;
    $('gen-summary').textContent = `${sel.p.value} ${vs[i]} → ${vs[j]}: ${rows.length} ${kind}${rows.length === 1 ? '' : 's'} between versions in range` + (rows.length > 40 ? ' (first 40 shown)' : '') + (P.kind === 'changelog' ? '. This project is stored as release notes, so these are the notes of each release in range, not computed diffs.' : '.');
    rows.slice(0, 40).forEach((x, n) => {
      const li = el('li'), box = document.createElement('input');
      box.type = 'checkbox'; box.dataset.i = String(n); box.checked = n < 5; box.setAttribute('aria-label', 'Include in the review note: ' + short(x.t.replace(/\s+/g, ' '), 60));
      box.addEventListener('change', note);
      li.append(box, ' ', el('span', 'badge graph', x.v), ' ', el('span', 'muted small', x.f + ' · '), x.t);
      if (/^https?:/.test(x.src)) { const a = el('a', '', ' source'); a.href = x.src; a.rel = 'noopener'; li.append(a); }
      list.append(li);
    });
    note(); $('gen-status').textContent = '';
  };
  const setProject = (p, a, b) => { const vs = R.projects[p].versions; opts(sel.a, vs, a ?? vs[0]); opts(sel.b, vs, b ?? vs[vs.length - 1]); draw(); };
  opts(sel.p, names, 'nodejs'); setProject('nodejs', '6.x', '8.x');
  sel.p.addEventListener('change', () => setProject(sel.p.value));
  sel.a.addEventListener('change', draw); sel.b.addEventListener('change', draw);
  $('gen-copy').addEventListener('click', async () => {
    const text = note();
    if (!text) { $('gen-status').textContent = 'Tick at least one row to copy.'; return; }
    try { await navigator.clipboard.writeText(text); $('gen-status').textContent = 'Copied the ticked rows with their sources.'; } catch {
      const box = $('gen-copy-fallback'); if (box) { box.hidden = false; box.value = text; box.select(); }
      $('gen-status').textContent = 'Copy is blocked in this browser; the note is selected below.';
    }
  });
}).catch(() => { $('gen-summary').textContent = 'The generated review is unavailable. The recorded example below still works.'; });

fetch(appScript.dataset.libraryUrl).then((r) => { if (!r.ok) throw new Error('library unavailable'); return r.json(); }).then(initLib)
  .catch(() => { $('lib-case').textContent = 'The recorded questions are unavailable. The benchmark section below is still available.'; });

// ---------- dependency-file review (proveit/web/depcheck.js over review.json + deps.json, all in the browser) ----------
{
  const EX = {
    requirements: 'numpy==1.26.4\npandas==1.5.3\nscipy~=1.10.1\ntensorflow==2.9.0\ntorch==2.0.1\nrequests==2.31.0\n',
    package: '{\n  "name": "app",\n  "engines": { "node": ">=10.0.0" },\n  "dependencies": { "express": "^4.17.1", "lodash": "^4.17.20" }\n}\n',
    docker: 'FROM node:10-alpine AS build\nFROM python:3.8-slim\nFROM postgres:13\n',
  };
  const kindLabel = { removed: 'removed', deprecated: 'deprecated', breaking: 'breaking' };
  let data = null, last = [];
  const load = () => (data ? Promise.resolve(data) : Promise.all([fetch(appScript.dataset.reviewUrl).then((r) => r.json()), fetch(appScript.dataset.depsUrl).then((r) => r.json())]).then(([R, D]) => (data = { R, D })));
  const draw = (results) => {
    const box = $('dep-res'); box.replaceChildren(); last = results;
    results.forEach((x) => {
      const card = el('article', 'dep-card');
      const head = el('h3', '', x.dep.name + (x.dep.spec && x.dep.file === 'requirements.txt' ? ' ' + x.dep.spec : ''));
      card.append(head, el('span', 'badge ' + (x.status === 'covered' ? 'graph' : 'rag'), x.status === 'covered' ? 'covered' : x.status === 'current' ? 'current' : 'not covered'));
      if (x.status !== 'covered') { card.append(el('p', 'muted small', x.reason)); box.append(card); return; }
      const c = x.counts;
      card.append(el('p', '', `${x.dep.project} ${x.from} → ${x.to}: ${c.removed} removed, ${c.breaking} breaking, ${c.deprecated} deprecated keyword matches across ${x.changes} stored ${x.changes === 1 ? 'passage' : 'passages'}.`));
      if (x.approx) card.append(el('p', 'muted small', x.approx));
      const ul = el('ul', 'dep-list');
      x.findings.forEach((f) => {
        const li = el('li'); li.append(el('span', 'badge ' + (f.k === 'removed' ? 'rag' : 'graph'), kindLabel[f.k]), ' ', el('span', 'muted small', f.v + ' · '), f.s + ' ');
        if (f.u) { const a = el('a', '', 'release notes'); a.href = f.u; a.rel = 'noopener'; li.append(a); } else li.append(el('span', 'muted small', '(' + f.src + ')'));
        ul.append(li);
      });
      card.append(ul);
      if (x.truncated) card.append(el('p', 'muted small', `${x.truncated} more matches not shown.`));
      if (!x.findings.length) card.append(el('p', 'muted small', 'No removal, deprecation or breaking keyword matched in the stored text for these releases. That is not proof that nothing changed.'));
      box.append(card);
    });
    $('dep-actions').hidden = !results.length;
  };
  $('dep-form').addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const st = $('dep-status'); st.textContent = '';
    try {
      const { R, D } = await load();
      const deps = DepCheck.parse($('dep-in').value);
      if (!deps.length) { st.textContent = 'Nothing recognised. Paste a requirements.txt, package.json, Dockerfile or go.mod.'; $('dep-res').replaceChildren(); $('dep-actions').hidden = true; return; }
      draw(deps.map((d) => DepCheck.review(d, R, D)));
      const n = last.filter((x) => x.status === 'covered').length;
      st.textContent = `${n} of ${deps.length} lines are covered by the corpus.`;
    } catch (e) { st.textContent = e.message || 'Could not review this file.'; }
  });
  document.querySelectorAll('[data-dep-example]').forEach((b) => b.addEventListener('click', () => { $('dep-in').value = EX[b.dataset.depExample]; $('dep-form').requestSubmit(); }));
  $('dep-copy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(DepCheck.note(last)); $('dep-status').textContent = 'Review note copied.'; } catch { $('dep-status').textContent = 'Copy is blocked in this browser.'; }
  });
}

// ---------- compare two pasted versions ----------
// BEGIN compare
const HEAD_RX = /^(#{1,4})\s+(.+?)\s*(?:\[#\]\(.*)?$/;
function sectionsOf(text) {
  const out = Object.create(null), seen = Object.create(null); let cur = null;
  for (const line of text.split('\n')) {
    const m = HEAD_RX.exec(line);
    if (m) {
      const base = m[2].toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60) || 'x';
      const n = seen[base] || 0; seen[base] = n + 1;
      cur = base + '-'.repeat(n);
      if (Object.keys(out).length >= 5000) throw new Error('more than 5000 sections');
      out[cur] = '';
    } else if (cur !== null) out[cur] += line + '\n';
  }
  return out;
}
const squash = (t) => t.split(/\s+/).filter(Boolean).join(' ');
function diffVersions(oldText, newText) {
  const a = sectionsOf(oldText), b = sectionsOf(newText);
  return {
    added: Object.keys(b).filter((k) => !(k in a)).sort(),
    removed: Object.keys(a).filter((k) => !(k in b)).sort(),
    changed: Object.keys(a).filter((k) => k in b && squash(a[k]) !== squash(b[k])).sort(),
  };
}
// END compare

(function initCompare() {
  const form = $('cmp-form'); if (!form) return;
  const MAX = 200000;
  const render = (r, how) => {
    const host = $('cmp-res'); host.replaceChildren();
    [['added', 'Added sections'], ['removed', 'Removed sections'], ['changed', 'Changed sections']].forEach(([k, label]) => {
      const box = el('div', 'cmp-col'); box.append(el('h3', '', label + ' (' + r[k].length + ')'));
      const ul = el('ul', 'plain'); r[k].slice(0, 40).forEach((x) => ul.append(el('li', '', x)));
      if (r[k].length > 40) ul.append(el('li', 'muted', '… and ' + (r[k].length - 40) + ' more'));
      if (!r[k].length) ul.append(el('li', 'muted', 'none'));
      box.append(ul); host.append(box);
    });
    const sd = r.source_diff;
    $('cmp-note').textContent = sd
      ? 'Computed on the live server with SelfGraph\'s source_diff: ' + sd.added + ' relations added, ' + sd.retired + ' retired, ' + sd.kept + ' kept. No model call.'
      : 'Computed in your browser. The live server is asleep or offline, so SelfGraph\'s source_diff counts are not shown; the section list is the same.';
  };
  const base = () => (RELEASE && RELEASE.live_api) || (CFG && CFG.live_api) || '';  // '' = this origin, which is the live host when it serves the page
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const o = $('cmp-old').value, n = $('cmp-new').value, st = $('cmp-status');
    if (!o.trim() || !n.trim()) { st.textContent = 'Paste both versions.'; return; }
    const bytes = (x) => new TextEncoder().encode(x).length;
    if (bytes(o) > MAX || bytes(n) > MAX) { st.textContent = 'Each version can be at most 200,000 bytes.'; return; }
    st.textContent = 'Comparing…';
    let result = null, why = '';
    try {
      const r = await fetch(base() + '/api/diff', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ old: o, new: n }), signal: withTimeout(8000) });
      if (r.ok) result = await r.json();
      else if ([413, 422, 429, 503].includes(r.status)) { const j = await r.json().catch(() => ({})); why = typeof j.detail === 'string' ? j.detail : 'the server answered ' + r.status; }
    } catch (err) { console.info('Live diff unavailable', err.name); }
    try { render(result || diffVersions(o, n), result ? 'live' : 'browser'); }
    catch (err) { st.textContent = 'Could not compare: ' + err.message; return; }
    if (why) $('cmp-note').textContent = 'The live server refused this comparison (' + why + '), so the list below was computed in your browser.';
    st.textContent = 'Done.';
  });
  $('cmp-example').addEventListener('click', () => {
    $('cmp-old').value = '# tls\n## tls.connect(options)\nThe ecdhCurve option takes the name of a single curve.\n## tls.createServer\nCreates a server.\n## Legacy renegotiation\nRenegotiation is allowed.\n';
    $('cmp-new').value = '# tls\n## tls.connect(options)\nThe ecdhCurve option takes a colon-separated list of curves.\n## tls.createServer\nCreates a server.\n## tls.getCiphers()\nReturns the supported cipher names.\n';
  });
})();

fetch(appScript.dataset.analysisUrl).then((r) => { if (!r.ok) throw new Error('analysis unavailable'); return r.json(); }).then((d) => {
  const fill = (id, head, rows) => {
    const tb = $(id); tb.replaceChildren();
    const hr = el('tr'); head.forEach((h) => hr.append(el('th', '', h))); tb.append(hr);
    rows.forEach((r) => { const tr = el('tr'); r.forEach((c) => tr.append(el('td', '', c))); tb.append(tr); });
  };
  const pct = (x) => Math.round(x * 100) + '%';
  fill('lists-table', ['Project', 'Version pairs', 'Mean changes per pair', 'BM25 top 10 returns', 'BM25 with room for the whole list returns', 'Filter or graph walk'],
    d.lists.rows.map((r) => [r.project, r.pairs, r.mean_changes, pct(r.bm25_top10), pct(r.bm25_room_for_all), '100%']));
  fill('scope-table', ['Arm', 'Questions', 'Context holds a wrong-scope passage'],
    Object.entries(d.scope).map(([a, v]) => [a, v.questions, (v.wrong_scope_share * 100).toFixed(1) + '%']));
}).catch(() => { $('lists-table').textContent = 'The analysis is unavailable.'; $('scope-table').textContent = ''; });
