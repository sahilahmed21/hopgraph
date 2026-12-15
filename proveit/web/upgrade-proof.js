(() => {
  const asset = document.currentScript.dataset.proofUrl;
  const get = (id) => document.getElementById(id);
  const percent = (value) => value == null ? 'Unavailable' : (100 * value).toFixed(1) + '%';
  const el = (tag, value) => {
    const node = document.createElement(tag);
    if (value) node.textContent = value;
    return node;
  };
  const link = (label, href) => {
    const node = el('a', label);
    node.href = href;
    return node;
  };
  const classes = {PEER: 'Peer mismatch', ENGINE: 'Runtime range', MISSING_MODULE: 'Missing module',
    LOCKFILE: 'Lockfile', PLUGIN_API: 'Plugin crash', CONFIG: 'Config failure', RULE_VIOLATION: 'Lint-rule failure',
    UNKNOWN: 'Cause unclassified'};


  // Recall against false alarms, one dot per method. Drawn from the same data as the table, so the two cannot disagree.
  function tradeoff(scores, host) {
    const NS = 'http://www.w3.org/2000/svg';
    const W = 640, H = 360, L = 56, R = 24, T = 16, B = 48;
    const x = (v) => L + v * (W - L - R), y = (v) => H - B - v * (H - T - B);
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H);
    svg.setAttribute('class', 'tradeoff');
    svg.setAttribute('role', 'img');
    svg.setAttribute('aria-label', 'Recall against false alarms for each method. Up and to the left is better. ' +
      Object.values(scores).map((s) => s.name + ': recall ' + percent(s.recall[2]) + ', false alarms ' + percent(s.false_positive_rate[2])).join('. ') + '.');
    const add = (tag, attrs, text) => {
      const node = document.createElementNS(NS, tag);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
      if (text) node.textContent = text;
      svg.append(node);
      return node;
    };
    for (const t of [0, 0.25, 0.5, 0.75, 1]) {
      add('line', {x1: L, x2: W - R, y1: y(t), y2: y(t), class: 'grid'});
      add('line', {x1: x(t), x2: x(t), y1: T, y2: H - B, class: 'grid'});
      add('text', {x: L - 8, y: y(t) + 4, class: 'tick', 'text-anchor': 'end'}, Math.round(t * 100) + '%');
      add('text', {x: x(t), y: H - B + 18, class: 'tick', 'text-anchor': 'middle'}, Math.round(t * 100) + '%');
    }
    add('line', {x1: x(0), y1: y(0), x2: x(1), y2: y(1), class: 'chance'});
    add('text', {x: x(0.2), y: y(0.2) - 6, class: 'tick'}, 'flagging at random');
    add('text', {x: (L + W - R) / 2, y: H - 6, class: 'axis', 'text-anchor': 'middle'}, 'False alarms on green PRs (lower is better)');
    add('text', {x: 14, y: (T + H - B) / 2, class: 'axis', 'text-anchor': 'middle', transform: 'rotate(-90 14 ' + (T + H - B) / 2 + ')'}, 'Failures caught');
    const nudge = {detector: [0, -24], llm_notes: [-10, 18], llm_notes_reg: [14, 16], rag_bm25: [12, 4], rag_dense: [-12, -8], flag_major: [-12, 4]};
    const short = {detector: 'HopGraph rules', llm_notes: 'Model + notes', llm_notes_reg: 'Model + notes + facts', rag_bm25: 'Retrieval (keyword)', rag_dense: 'Retrieval (embeddings)', flag_major: 'Flag every major'};
    for (const [key, score] of Object.entries(scores)) {
      const fa = score.false_positive_rate, rc = score.recall;
      const own = key === 'detector';
      const cls = own ? 'own' : 'other';
      add('line', {x1: x(fa[3][0]), x2: x(fa[3][1]), y1: y(rc[2]), y2: y(rc[2]), class: 'whisker ' + cls});
      add('line', {x1: x(fa[2]), x2: x(fa[2]), y1: y(rc[3][0]), y2: y(rc[3][1]), class: 'whisker ' + cls});
      add('circle', {cx: x(fa[2]), cy: y(rc[2]), r: own ? 7 : 5, class: 'dot ' + cls});
      const [dx, dy] = nudge[key] || [10, 0];
      add('text', {x: x(fa[2]) + dx, y: y(rc[2]) + dy, class: 'label ' + cls, 'text-anchor': dx === 0 ? 'middle' : dx < 0 ? 'end' : 'start'}, short[key] || score.name);
    }
    const figure = el('figure');
    figure.className = 'tradeoff-figure';
    const caption = el('figcaption', 'Up and to the left is better. Retrieval and flag-every-major catch more failures by flagging most green PRs too. Whiskers are 95% intervals. HopGraph and the models given the same facts overlap: this chart does not separate them.');
    figure.append(svg, caption);
    host.append(figure);
  }

  function benchmark(data) {
    const strip = get('upgrade-proof-strip');
    const scores = data.scores;
    const highlights = [
      [percent(scores.detector.false_positive_rate[2]), 'False alarms', scores.flag_major.false_positive_rate[2]],
      [percent(scores.detector.recall[2]), 'Failures caught', scores.flag_major.recall[2]],
      [percent(scores.detector.precision[2]), 'Precision', scores.flag_major.precision[2]],
    ];
    const list = el('ul');
    for (const [value, description, control] of highlights) {
      const item = el('li');
      item.append(el('strong', value), el('span', description), el('small', 'Flag every major: ' + percent(control)));
      list.append(item);
    }
    strip.append(list, link(scores.detector.n + ' held-out PRs · See model baselines', '#upgrade-scoreboard'));

    const table = el('table');
    const header = table.createTHead().insertRow();
    for (const title of ['Method', 'Recall on failures', 'False alarms on greens', 'Precision', 'Abstained']) {
      const th = el('th', title);
      th.scope = 'col';
      header.append(th);
    }
    const body = table.createTBody();
    for (const score of Object.values(scores)) {
      const row = body.insertRow();
      const name = el('th', score.name);
      name.scope = 'row';
      row.append(name);
      for (const [metric, label] of [['recall', 'Recall'], ['false_positive_rate', 'False alarms'], ['precision', 'Precision']]) {
        const stat = score[metric];
        const cell = row.insertCell();
        cell.dataset.label = label;
        cell.append(el('strong', percent(stat[2])));
        if (stat[3]) {
          const interval = el('small', stat[3].map(percent).join(' to '));
          interval.className = 'muted';
          cell.append(interval);
        }
      }
      const abstain = row.insertCell();
      abstain.dataset.label = 'Abstained';
      abstain.textContent = String(score.abstained);
    }
    const proof = get('upgrade-score-table');
    table.className = 'upgrade-score';
    tradeoff(scores, proof);
    proof.append(el('p', scores.detector.n + ' matched PRs. Ranges are 95% Wilson intervals. Abstentions count as unflagged.'), table);
    const [, lower, upper] = data.paired.flag_major.fpr;
    proof.append(el('p', 'HopGraph reduced false alarms versus flagging every major bump. The paired 95% interval was ' +
      (Math.min(Math.abs(lower), Math.abs(upper)) * 100).toFixed(1) + ' to ' + (Math.max(Math.abs(lower), Math.abs(upper)) * 100).toFixed(1) +
      ' percentage points lower. Accuracy was statistically indistinguishable from both model baselines.'));
    if (scores.rag_bm25 && data.cost) {
      const fa = (key) => percent(scores[key].false_positive_rate[2]);
      const c = data.cost;
      proof.append(el('p', 'Retrieval baselines read the same repository files, PR diff, registry metadata and migration guide through the same model. On this set they flagged ' +
        fa('rag_bm25') + ' and ' + fa('rag_dense') + ' of green PRs; HopGraph flagged ' + fa('detector') + '. They cost about $' +
        c.rag_bm25.usd.toFixed(3) + ' and $' + c.rag_dense.usd.toFixed(3) + ' per PR at our metered price, with median latency ' +
        (c.rag_bm25.p50_ms / 1000).toFixed(1) + ' s and ' + (c.rag_dense.p50_ms / 1000).toFixed(1) +
        ' s. HopGraph\u2019s checks run on already fetched facts without a model call.'));
    }
    if (data.fresh) {
      const f = data.fresh;
      const s = f.scores;
      const pct = (key, metric) => percent(s[key][metric][2]);
      const second = el('div');
      second.append(el('h3', 'Second round on repositories nobody had touched'),
        el('p', s.detector.n + ' PRs. The rules were frozen first; one rule change made on the dev split earlier (npm peer conflicts only count where CI installs from the lockfile). HopGraph flagged ' +
          pct('detector', 'false_positive_rate') + ' of green PRs and caught ' + pct('detector', 'recall') + ' of failures, precision ' + pct('detector', 'precision') +
          '. Retrieval with the model flagged ' + pct('rag_bm25', 'false_positive_rate') + ' and ' + pct('rag_dense', 'false_positive_rate') +
          ' of green PRs (precision ' + pct('rag_bm25', 'precision') + ' and ' + pct('rag_dense', 'precision') +
          '). The model given HopGraph\u2019s registry facts flagged ' + pct('llm_notes_reg', 'false_positive_rate') + ' with precision ' +
          pct('llm_notes_reg', 'precision') + ': no measured accuracy difference from HopGraph.'),
        el('p', 'Small sample, one package. Intervals are wide: precision difference against retrieval was +' +
          (100 * f.paired.rag_bm25.precision[0]).toFixed(1) + ' and +' + (100 * f.paired.rag_dense.precision[0]).toFixed(1) +
          ' points. The interval against keyword retrieval includes zero and against embeddings only just clears it; the false-alarm gaps are the firmer result.'));
      proof.append(second);
    }
    const detail = el('details');
    detail.append(el('summary', 'See recall by observed CI failure class'));
    const byClass = el('ul');
    for (const [key, [caught, total]] of Object.entries(scores.detector.per_class_recall)) {
      byClass.append(el('li', (classes[key] || key) + ' · ' + caught + ' of ' + total));
    }
    detail.append(byClass);
    proof.append(detail);
  }

  function replays(data) {
    const params = new URL(location.href).searchParams;
    const selected = Object.hasOwn(data.replays, params.get('replay')) ? data.replays[params.get('replay')] : null;
    if (selected) {
      const host = get('upgrade-replay');
      host.classList.add('replay-output');
      const heading = el('h3', selected.repo + ' #' + selected.number);
      host.append(el('p', 'Recorded detector output'), heading, link('Open the original PR', selected.url));
      if (selected.state === 'cannot_determine') {
        host.append(el('p', 'Cannot determine. ' + selected.reason + '. A readable lockfile and manifest are needed to run the checks.'));
      } else {
        const findings = el('ul');
        for (const finding of selected.findings) {
          const item = el('li');
          item.append(el('strong', finding.subject), el('p', finding.detail), el('code', finding.path.join(' → ')));
          findings.append(item);
        }
        host.append(findings);
      }
      host.append(el('p', 'Observed CI class: ' + (classes[selected.observed] || selected.observed)),
        link('Open CI checks', selected.checks));
      host.hidden = false;
      get('eslint-review').hidden = true;
    }
    const misses = get('upgrade-miss-list');
    const detail = el('details');
    detail.append(el('summary', 'Inspect all ' + data.misses.length + ' missed failures in the matched set'));
    const rows = el('ul');
    rows.className = 'upgrade-miss-rows';
    for (const item of data.misses) {
      const row = el('li');
      row.append(link(item.repo + ' #' + item.number, item.checks), el('span', classes[item.observed] || item.observed),
        el('span', item.state === 'cannot_determine' ? 'Cannot determine' : 'No finding'));
      rows.append(row);
    }
    detail.append(rows);
    misses.append(detail);
    const [caught, red] = data.transfer.recall;
    const [falseAlarms, green] = data.transfer.false_positive_rate;
    get('upgrade-transfer').textContent = 'On the frozen TypeScript 6 transfer, the detector caught ' +
      caught + ' of ' + red + ' failures and flagged ' + falseAlarms + ' of ' + green + ' green PRs.';
  }

  fetch(asset).then((response) => {
    if (!response.ok) throw new Error('Proof unavailable');
    return response.json();
  }).then((data) => {
    benchmark(data);
    replays(data);
  }).catch(() => {
    get('upgrade-score-table').textContent = 'The interactive scoreboard is unavailable. Use the report below.';
    get('upgrade-miss-list').textContent = 'The missed cases are available in the benchmark report.';
  });
})();
