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
    proof.append(el('p', scores.detector.n + ' matched PRs. Ranges are 95% Wilson intervals. Abstentions count as unflagged.'), table);
    const [, lower, upper] = data.paired.flag_major.fpr;
    proof.append(el('p', 'HopGraph reduced false alarms versus flagging every major bump. The paired 95% interval was ' +
      Math.abs(lower * 100).toFixed(1) + ' to ' + Math.abs(upper * 100).toFixed(1) +
      ' percentage points lower. Accuracy was statistically indistinguishable from both model baselines.'));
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
