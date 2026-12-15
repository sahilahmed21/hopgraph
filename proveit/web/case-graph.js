// Case graph explorer: draws the real case graph HopGraph writes to HydraDB for a recorded PR.
// Data comes from case-graphs.json (scripts/export_case_graphs.py). Nothing here is invented: a node is an entity, an edge a relation.
(() => {
  const script = document.currentScript;
  const host = document.getElementById('case-graph');
  if (!host) return;
  const NS = 'http://www.w3.org/2000/svg';
  const LABEL = {File: 'File', Package: 'Package', PackageVersion: 'Package version', Runtime: 'Runtime'};
  const EDGE = {IMPORTS: 'imports', PEER_REQUIRES: 'peer requires', REQUIRES_ENGINE: 'needs runtime'};
  const COLUMN = {File: 0, PackageVersion: 0, Package: 1, Runtime: 2};
  const GAP = 170, ROW = 68, NODE_W = 270, NODE_H = 50, PAD = 28;

  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const svgEl = (tag, attrs = {}, text) => {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text != null) node.textContent = text;
    return node;
  };
  const clip = (text, n) => text.length > n ? text.slice(0, n - 1) + '…' : text;

  function layout(graph) {
    const columns = [[], [], []];
    for (const n of graph.nodes) columns[COLUMN[n.type] ?? 1].push(n);
    const order = (a, b) => (b.focus - a.focus) || a.type.localeCompare(b.type) || a.name.localeCompare(b.name);
    columns.forEach((c) => c.sort(order));
    const height = Math.max(...columns.map((c) => c.length), 1) * ROW + PAD * 2;
    const used = columns.map((c, i) => c.length ? i : -1).filter((i) => i >= 0);
    const width = used.length * NODE_W + Math.max(used.length - 1, 0) * GAP + PAD * 2;
    const step = NODE_W + GAP;
    const pos = {};
    used.forEach((ci, k) => {
      const c = columns[ci];
      const top = (height - c.length * ROW) / 2 + (ROW - NODE_H) / 2;
      c.forEach((n, i) => { pos[n.id] = {x: PAD + k * step, y: top + i * ROW}; });
    });
    return {pos, height, width};
  }

  function sideState(sides, side) {
    return sides.includes(side) ? 'present' : (side === 'head' ? 'retired' : 'added');
  }

  function versionLine(node, side) {
    if (node.type !== 'Package' || !node.resolved) return '';
    const base = node.resolved.base.join(', '), head = node.resolved.head.join(', ');
    if (side === 'base') return base ? 'resolved ' + base : 'not resolved';
    if (base === head) return 'resolved ' + (head || '—');
    return head ? base + ' → ' + head : base + ' → not resolved';
  }

  function draw(graph, state) {
    host.replaceChildren();
    const intro = el('p', null, 'cg-meta');
    intro.append(el('strong', graph.repo + ' #' + graph.number), document.createTextNode(' · '));
    const a = el('a', 'Open the PR'); a.href = graph.url; intro.append(a);
    host.append(intro);
    if (graph.finding) {
      const banner = el('p', null, 'cg-finding');
      banner.append(el('strong', graph.finding.rule + ' \u00b7 ' + graph.finding.subject + ': '), document.createTextNode(graph.finding.detail));
      host.append(banner);
    }

    if (!graph.nodes.length) {
      host.append(el('p', 'Cannot determine. ' + (graph.reason || 'The inputs were unreadable') + '. No graph is drawn because there is nothing to join; the detector says so instead of guessing.', 'cg-empty'));
      return;
    }
    const {pos, height, width} = layout(graph);
    const byId = Object.fromEntries(graph.nodes.map((n) => [n.id, n]));
    const focusSet = new Set(graph.path);
    const svg = svgEl('svg', {viewBox: '0 0 ' + width + ' ' + height, class: 'cg-svg', role: 'group', fill: 'currentColor',
      'aria-label': 'Case graph for ' + graph.repo + ' pull request ' + graph.number + '. A text version follows.'});
    const edgeEls = [], nodeEls = [];

    for (const e of graph.edges) {
      const from = pos[e.from], to = pos[e.to];
      if (!from || !to) continue;
      const fromRight = from.x < to.x;
      const x1 = from.x + (fromRight ? NODE_W : 0), y1 = from.y + NODE_H / 2;
      const x2 = to.x + (fromRight ? 0 : NODE_W), y2 = to.y + NODE_H / 2;
      const mid = (x1 + x2) / 2;
      const group = svgEl('g', {class: 'cg-edge' + (focusSet.has(e.from) && focusSet.has(e.to) ? ' focus' : '')});
      group.dataset.from = e.from; group.dataset.to = e.to;
      group.append(svgEl('path', {d: 'M' + x1 + ',' + y1 + ' C' + mid + ',' + y1 + ' ' + mid + ',' + y2 + ' ' + x2 + ',' + y2, fill: 'none', stroke: 'currentColor'}));
      if (e.range && group.classList.contains('focus')) {
        group.append(svgEl('text', {x: x1 + (x2 - x1) * 0.72, y: y1 + (y2 - y1) * 0.72 - 7, 'text-anchor': 'middle', class: 'cg-range'}, 'range ' + clip(e.range, 24)));
      }
      svg.append(group); edgeEls.push(group);
    }
    for (const n of graph.nodes) {
      const p = pos[n.id];
      const g = svgEl('g', {class: 'cg-node type-' + n.type + (n.focus ? ' focus' : ''), transform: 'translate(' + p.x + ',' + p.y + ')',
        tabindex: 0, role: 'button', 'aria-label': LABEL[n.type] + ' ' + n.name});
      g.dataset.id = n.id;
      g.append(svgEl('rect', {width: NODE_W, height: NODE_H, rx: 2, fill: 'none', stroke: 'currentColor'}),
        svgEl('text', {x: 12, y: 21, class: 'cg-name'}, clip(n.name, 31)),
        svgEl('text', {x: 12, y: 38, class: 'cg-sub'}, LABEL[n.type]));
      const ver = svgEl('text', {x: NODE_W - 10, y: 38, class: 'cg-ver', 'text-anchor': 'end'});
      g.append(ver);
      svg.append(g); nodeEls.push([g, n, ver]);
    }

    const detail = el('div', null, 'cg-detail');
    detail.setAttribute('aria-live', 'polite');
    const list = el('details', null, 'cg-list');
    list.append(el('summary', 'Read this graph as a list'));
    const rows = el('ul');
    for (const e of graph.edges) {
      const f = byId[e.from], t = byId[e.to];
      if (f && t) rows.append(el('li', f.name + ' ' + (EDGE[e.type] || e.type) + ' ' + t.name + (e.range ? ' (' + e.range + ')' : '')));
    }
    list.append(rows);

    const stateLabel = el('span', null, 'cg-state');
    function render() {
      const side = state.t < 0.5 ? 'base' : 'head';
      svg.dataset.side = side;
      for (const [g, n, ver] of nodeEls) {
        g.classList.remove('retired', 'added');
        const s = sideState(n.sides, side);
        if (s !== 'present') g.classList.add(s);
        ver.textContent = clip(versionLine(n, side), 30);
      }
      for (const g of edgeEls) {
        const ea = byId[g.dataset.from], eb = byId[g.dataset.to];
        g.classList.toggle('retired', sideState(ea.sides, side) === 'retired' || sideState(eb.sides, side) === 'retired');
        g.classList.toggle('added', sideState(ea.sides, side) === 'added' || sideState(eb.sides, side) === 'added');
      }
      stateLabel.textContent = side === 'base' ? 'Before the upgrade (base commit)' : 'After the upgrade (head commit)';
    }
    function light(id) {
      const touch = new Set([id]);
      for (const g of edgeEls) {
        const hit = g.dataset.from === id || g.dataset.to === id;
        g.classList.toggle('lit', hit); g.classList.toggle('dim', !hit);
        if (hit) { touch.add(g.dataset.from); touch.add(g.dataset.to); }
      }
      for (const [g, n] of nodeEls) g.classList.toggle('dim', !touch.has(n.id));
    }
    function unlight() {
      for (const g of edgeEls) g.classList.remove('lit', 'dim');
      for (const [g] of nodeEls) g.classList.remove('dim');
    }
    function show(n) {
      detail.replaceChildren();
      detail.append(el('h3', n.name), el('p', LABEL[n.type], 'cg-type'));
      if (n.resolved) detail.append(el('p', 'Before: ' + (n.resolved.base.join(', ') || 'not resolved') + '. After: ' + (n.resolved.head.join(', ') || 'not resolved') + '.'));
      const related = graph.edges.filter((e) => e.from === n.id || e.to === n.id);
      if (related.length) {
        const ul = el('ul');
        for (const e of related) {
          const other = byId[e.from === n.id ? e.to : e.from];
          ul.append(el('li', (e.from === n.id ? '' : other.name + ' ') + (EDGE[e.type] || e.type) + (e.from === n.id ? ' ' + other.name : ' this') + (e.range ? ', range ' + e.range : '')));
        }
        detail.append(ul);
      }
      const link = el('a', n.type === 'File' ? 'Open the file at the PR head' : 'Open on npm');
      if (n.type === 'File') link.href = 'https://github.com/' + graph.repo + '/blob/' + graph.head_sha + '/' + n.name;
      else if (n.type === 'Package') link.href = 'https://www.npmjs.com/package/' + n.name;
      else if (n.type === 'PackageVersion') link.href = 'https://www.npmjs.com/package/' + n.name.slice(0, n.name.lastIndexOf('@')) + '/v/' + n.name.slice(n.name.lastIndexOf('@') + 1);
      if (link.href) { link.rel = 'noopener'; detail.append(link); }
    }
    for (const [g, n] of nodeEls) {
      g.addEventListener('mouseenter', () => light(n.id));
      g.addEventListener('focus', () => light(n.id));
      g.addEventListener('mouseleave', unlight);
      g.addEventListener('blur', unlight);
      g.addEventListener('click', () => show(n));
      g.addEventListener('keydown', (ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); show(n); } });
    }

    const controls = el('div', null, 'cg-controls');
    const slider = el('input');
    slider.type = 'range'; slider.min = 0; slider.max = 1; slider.step = 1; slider.value = state.t;
    slider.setAttribute('aria-label', 'Show the graph before or after the upgrade');
    slider.addEventListener('input', () => { state.t = Number(slider.value); render(); });
    const before = el('button', 'Before', 'chip'), after = el('button', 'After', 'chip');
    before.type = after.type = 'button';
    before.addEventListener('click', () => { slider.value = state.t = 0; render(); });
    after.addEventListener('click', () => { slider.value = state.t = 1; render(); });
    controls.append(before, slider, after, stateLabel);

    const legend = el('p', 'Orange outline: the path behind the finding. Red dashed: present before the upgrade, gone after. Green: new after the upgrade. Select a node for its source.', 'cg-legend muted small');
    const foot = el('p', null, 'cg-foot muted small');
    foot.textContent = 'Showing ' + graph.totals.shown + ' of ' + graph.totals.entities + ' entities and the relations between them. Rebuilt from the committed snapshot with the same code that writes the graph to HydraDB; the live check writes and reads it per request.';
    host.append(controls, svg, detail, list, legend, foot);
    render();
    const first = nodeEls.find(([, n]) => n.focus);
    if (first) show(first[1]);
  }

  fetch(script.dataset.graphUrl).then((r) => {
    if (!r.ok) throw new Error('unavailable');
    return r.json();
  }).then((data) => {
    const tabs = document.getElementById('case-graph-tabs');
    const names = {esjs: 'Missing import', peer: 'Peer range mismatch', gap: 'Cannot determine'};
    const state = {t: 1};
    const buttons = {};
    function select(key) {
      for (const [k, b] of Object.entries(buttons)) b.setAttribute('aria-pressed', String(k === key));
      state.t = 1;
      draw(data[key], state);
    }
    for (const key of Object.keys(names)) {
      if (!data[key]) continue;
      const b = el('button', names[key], 'chip');
      b.type = 'button';
      b.addEventListener('click', () => select(key));
      buttons[key] = b;
      tabs.append(b);
    }
    select('esjs');
  }).catch(() => {
    host.textContent = 'The graph view is unavailable. The recorded review above shows the same finding.';
  });
})();
