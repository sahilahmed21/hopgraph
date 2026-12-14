(() => {
  const asset = document.currentScript.dataset.reviewUrl;
  const get = (id) => document.getElementById(id);
  const element = (tag, value) => {
    const node = document.createElement(tag);
    if (value) node.textContent = value;
    return node;
  };
  const link = (source) => {
    const anchor = element('a', source.label);
    anchor.href = source.url;
    return anchor;
  };
  const release = JSON.parse(get('demo-release').textContent);
  const live = release ? release.live_api : location.origin;
  const loading = get('upgrade-loading');
  const workspace = get('upgrade-workspace');
  let traceAttempt = 0;

  async function showTrace(review, finding) {
    const attempt = ++traceAttempt;
    const status = get('upgrade-graph-status');
    const path = get('upgrade-path');
    const button = get('upgrade-trace');
    status.textContent = 'Reading the live graph…';
    path.replaceChildren();
    button.disabled = true;
    try {
      if (!live) throw new Error('No live service configured');
      const response = await fetch(new URL('/api/upgrade-trace/' + encodeURIComponent(finding.id), live),
        {signal: AbortSignal.timeout(10000)});
      if (!response.ok) throw new Error('Trace request failed');
      const trace = await response.json();
      if (trace.backend !== 'hydradb' || trace.review !== review.id || trace.finding !== finding.id ||
          trace.source !== review.sources[finding.citation].url || !Array.isArray(trace.edges) ||
          trace.edges.length !== 2) throw new Error('Trace does not match this review');
      if (attempt !== traceAttempt) return;
      status.textContent = 'Live path read from HydraDB through SelfGraph. The findings were reviewed in advance.';
      path.append(element('li', trace.start), ...trace.edges.map((edge) =>
        element('li', (edge.type === 'HAS_REVIEW_FINDING' ? 'Review finding: ' : 'Cites: ') + edge.to)));
    } catch {
      if (attempt === traceAttempt) status.textContent = 'Live graph unavailable. The recorded review and its sources are still open.';
    } finally {
      if (attempt === traceAttempt) button.disabled = false;
    }
  }

  function openReview(review) {
    const findings = get('upgrade-findings');
    const note = get('upgrade-note');
    const evidence = get('upgrade-evidence');
    const action = get('upgrade-action');
    const citation = get('upgrade-citation');
    const copyStatus = get('upgrade-copy-status');
    const included = new Set(review.findings.map((finding) => finding.id));
    const buttons = new Map();
    const source = (id) => review.sources[id];
    let selection;

    function refreshNote() {
      const sections = review.findings.filter((finding) => included.has(finding.id)).map((finding) => {
        const sources = [finding.citation, ...finding.sources].map(source);
        return [
          '### ' + finding.title, finding.claim, finding.repoFact, '**Verify before merge** ' + finding.check,
          ...sources.map((item) => '- [' + item.label + '](' + item.url + ')'),
        ].join('\n');
      });
      note.value = sections.length ? [
        '## ' + review.package + ' ' + review.from + ' to ' + review.to,
        '[Upgrade PR](' + review.url + ')',
        ...sections,
      ].join('\n\n') : '';
      get('upgrade-copy').disabled = !sections.length;
      copyStatus.textContent = sections.length ? '' : 'Include a finding to copy a comment.';
    }

    function select(finding, updateURL) {
      selection = finding;
      traceAttempt++;
      for (const [id, button] of buttons) button.setAttribute('aria-pressed', String(id === finding.id));
      evidence.replaceChildren(element('h3', finding.title), element('p', finding.claim));
      const excerpts = element('div');
      excerpts.className = 'upgrade-excerpts';
      for (const id of finding.id === 'lookup' ? ['old', finding.citation] : finding.id === 'esjs' ? [finding.citation, 'basejs'] : [finding.citation, 'node']) {
        const item = source(id);
        const figure = element('figure');
        const caption = element('figcaption', item.version ? 'ESLint ' + item.version : 'Repo evidence');
        figure.append(caption, element('blockquote', item.excerpt), link(item));
        excerpts.append(figure);
      }
      evidence.append(excerpts);
      const label = element('label');
      const check = element('input');
      check.type = 'checkbox';
      check.checked = included.has(finding.id);
      check.addEventListener('change', () => {
        if (check.checked) included.add(finding.id);
        else included.delete(finding.id);
        refreshNote();
      });
      label.append(check, document.createTextNode(' Include this finding in the PR comment'));
      const refs = element('ul');
      for (const id of finding.sources.filter((id) => id !== 'old')) {
        const li = element('li');
        li.append(link(source(id)));
        refs.append(li);
      }
      action.replaceChildren(element('p', finding.status), element('h3', 'What to verify'), element('p', finding.repoFact),
        element('p', finding.check), refs, label);
      get('upgrade-path').replaceChildren();
      get('upgrade-graph-status').textContent = live ? '' : 'Recorded release. Live graph is unavailable here.';
      get('upgrade-trace').disabled = !live;
      citation.textContent = source(finding.citation).version === review.to ?
        'Target citation matches ESLint ' + review.to + '.' : 'Target citation is outside the selected release.';
      const url = new URL(location.href);
      url.searchParams.set('finding', finding.id);
      url.hash = 'eslint-review';
      get('upgrade-share').href = url;
      if (updateURL) history.replaceState(null, '', url);
    }

    for (const finding of review.findings) {
      const button = element('button', {esjs: 'Breaks lint: @eslint/js', lookup: 'Config lookup', runtime: 'Node runtime'}[finding.id] || finding.title);
      button.className = 'chip';
      button.type = 'button';
      button.addEventListener('click', () => select(finding, true));
      buttons.set(finding.id, button);
      findings.append(button);
    }
    get('upgrade-check').addEventListener('click', () => {
      const candidate = source('old');
      citation.textContent = candidate.version === review.to ? 'Citation matches the target release.' :
        'Citation rejected for the target: ESLint ' + candidate.version + ' is the earlier release. It stays in the comparison.';
    });
    get('upgrade-trace').addEventListener('click', () => showTrace(review, selection));
    get('upgrade-copy').addEventListener('click', async () => {
      if (!note.value) return;
      try {
        await navigator.clipboard.writeText(note.value);
        copyStatus.textContent = 'PR comment copied.';
      } catch {
        get('upgrade-preview').open = true;
        note.focus();
        note.select();
        copyStatus.textContent = 'Select and copy the PR comment below.';
      }
    });
    const wanted = new URL(location.href).searchParams.get('finding');
    select(review.findings.find((finding) => finding.id === wanted) || review.findings[0], false);
    refreshNote();
    loading.hidden = true;
    workspace.hidden = false;
  }

  fetch(asset).then((response) => {
    if (!response.ok) throw new Error('Review unavailable');
    return response.json();
  }).then(openReview).catch(() => {
    loading.textContent = 'The recorded review could not load. Open the upgrade PR above or the Node.js review below.';
  });
})();
