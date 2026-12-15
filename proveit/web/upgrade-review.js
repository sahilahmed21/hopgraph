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
    const params = new URLSearchParams(location.search);
    const known = new Set(review.findings.map((finding) => finding.id));
    const ids = (key, defaults = '') => (params.get(key) ?? defaults).split(',').filter((id) => known.has(id));
    const included = new Set(ids('include', review.findings[0].id));
    const unresolved = new Set(ids('unresolved').filter((id) => included.has(id)));
    const buttons = new Map();
    const source = (id) => review.sources[id];
    let selection;
    const desk = evidence.closest('.review-desk');
    const thread = desk.querySelector('.review-thread');
    let threadFrame;
    let drewThread = false;

    function paintThread() {
      thread.replaceChildren();
      const marked = get('upgrade-import-line');
      const target = get('upgrade-review-action');
      if (!marked || !target || !thread.getBoundingClientRect().width) return;
      const bounds = desk.getBoundingClientRect();
      const from = marked.getBoundingClientRect(), to = target.getBoundingClientRect();
      const start = [from.right - bounds.left, from.top + from.height / 2 - bounds.top];
      const end = [to.left - bounds.left, to.top + to.height / 2 - bounds.top];
      const mid = (start[0] + end[0]) / 2;
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      const path = document.createElementNS(svg.namespaceURI, 'path');
      path.setAttribute('d', 'M' + start.join(',') + ' C' + [mid, start[1], mid, end[1], ...end].join(','));
      if (!drewThread) {
        path.setAttribute('pathLength', '1');
        path.classList.add('draw-once');
        drewThread = true;
      }
      svg.append(path);
      thread.append(svg);
    }

    function scheduleThread() {
      if (threadFrame) return;
      threadFrame = requestAnimationFrame(() => { threadFrame = null; paintThread(); });
    }

    function revisionLines() {
      const list = element('ol');
      list.className = 'review-hunks';
      const hunk = (tag, sign, text, entry, focus = false) => {
        const item = element('li');
        item.dataset.change = tag;
        const line = element(focus ? 'mark' : 'code', text);
        if (focus) {
          line.id = 'upgrade-import-line';
          line.tabIndex = -1;
        }
        const prefix = element('span', sign);
        prefix.setAttribute('aria-hidden', 'true');
        item.append(prefix, line, link(entry));
        return item;
      };
      const repo = 'https://github.com/' + review.repo + '/blob/';
      list.append(
        hunk('removed', '−', 'eslint: ^' + review.from, {label: 'Base catalog · line 11', url: repo + review.base + '/pnpm-workspace.yaml#L11'}),
        hunk('added', '+', 'eslint: ^' + review.to, {label: 'PR catalog · line 11', url: repo + review.head + '/pnpm-workspace.yaml#L11'}),
        hunk('context', ' ', source('basejs').excerpt,
          {label: 'Shared config · line 5', url: repo + review.head + '/tooling/eslint/base.js#L5'}, true)
      );
      return list;
    }

    function reviewURL() {
      const url = new URL(location.href);
      url.searchParams.delete('replay');
      url.searchParams.set('finding', selection.id);
      const selected = review.findings.filter((finding) => included.has(finding.id)).map((finding) => finding.id);
      const pending = selected.filter((id) => unresolved.has(id));
      if (selected.join(',') === review.findings[0].id) url.searchParams.delete('include');
      else url.searchParams.set('include', selected.join(','));
      if (pending.length) url.searchParams.set('unresolved', pending.join(','));
      else url.searchParams.delete('unresolved');
      url.hash = 'eslint-review';
      return url;
    }

    function saveSelection(updateURL) {
      const url = reviewURL();
      get('upgrade-share').href = url;
      if (updateURL) history.replaceState(null, '', url);
    }

    function refreshNote(updateURL = false) {
      const sections = review.findings.filter((finding) => included.has(finding.id)).map((finding) => {
        const sources = [finding.citation, ...finding.sources].map(source);
        return [
          '### ' + finding.title, finding.claim, finding.repoFact, '**Verify before merge** ' + finding.check,
          ...(unresolved.has(finding.id) ? ['**Reviewer status** Unresolved. Confirm this finding before approval.'] : []),
          ...sources.map((item) => '- [' + item.label + '](' + item.url + ')'),
        ].join('\n');
      });
      note.value = sections.length ? [
        '## ' + review.package + ' ' + review.from + ' to ' + review.to,
        '[Upgrade PR](' + review.url + ')',
        ...sections,
      ].join('\n\n') : '';
      get('upgrade-copy').disabled = !sections.length;
      copyStatus.textContent = sections.length ? sections.length + (sections.length === 1 ? ' finding included' : ' findings included') :
        'Include a finding to copy a comment.';
      saveSelection(updateURL);
    }

    function select(finding, updateURL) {
      selection = finding;
      traceAttempt++;
      for (const [id, button] of buttons) button.setAttribute('aria-pressed', String(id === finding.id));
      evidence.replaceChildren(element('h3', finding.id === 'esjs' ? 'PR diff and cited line' : 'Version evidence'));
      if (finding.id === 'esjs') {
        const upstream = source(finding.citation);
        const note = element('div');
        note.className = 'review-upstream';
        note.append(element('strong', 'Why the import fails'), element('p', upstream.excerpt), link(upstream));
        evidence.append(revisionLines(), note);
      }
      const excerpts = element('div');
      excerpts.className = 'upgrade-excerpts';
      for (const id of finding.id === 'lookup' ? ['old', finding.citation] : finding.id === 'esjs' ? [] : [finding.citation, 'node']) {
        const item = source(id);
        const figure = element('figure');
        const caption = element('figcaption', item.version ? 'ESLint ' + item.version : 'Repo evidence');
        figure.append(caption, element('blockquote', item.excerpt), link(item));
        excerpts.append(figure);
      }
      if (excerpts.childElementCount) evidence.append(excerpts);
      const label = element('label');
      const check = element('input');
      check.type = 'checkbox';
      check.checked = included.has(finding.id);
      const markPending = element('button', 'Mark unresolved');
      markPending.className = 'chip';
      markPending.type = 'button';
      markPending.disabled = !check.checked;
      markPending.setAttribute('aria-pressed', String(unresolved.has(finding.id)));
      markPending.addEventListener('click', () => {
        if (unresolved.has(finding.id)) unresolved.delete(finding.id);
        else unresolved.add(finding.id);
        markPending.setAttribute('aria-pressed', String(unresolved.has(finding.id)));
        refreshNote(true);
      });
      check.addEventListener('change', () => {
        if (check.checked) included.add(finding.id);
        else {
          included.delete(finding.id);
          unresolved.delete(finding.id);
          markPending.setAttribute('aria-pressed', 'false');
        }
        markPending.disabled = !check.checked;
        refreshNote(true);
      });
      label.append(check, document.createTextNode(' Include this finding in the PR comment'));
      const refs = element('ul');
      for (const id of finding.sources.filter((id) => id !== 'old')) {
        const li = element('li');
        li.append(link(source(id)));
        refs.append(li);
      }
      const headline = element('h3', finding.title);
      headline.id = 'upgrade-review-action';
      const verdict = element('p', finding.id === 'esjs' ? 'Local reproduction · Lint exited 2' : finding.status);
      verdict.className = 'desk-verdict';
      const next = element('p', finding.check);
      next.className = 'desk-next-check';
      action.replaceChildren(verdict, headline, next);
      if (finding.id === 'esjs') {
        const reveal = link({label: 'See the import in the diff', url: '#upgrade-import-line'});
        reveal.addEventListener('click', (event) => {
          event.preventDefault();
          const mark = get('upgrade-import-line');
          mark.focus();
          mark.scrollIntoView({block: 'nearest'});
        });
        action.append(reveal);
      }
      const reasons = element('details');
      reasons.append(element('summary', 'Why this finding?'), element('p', finding.claim), element('p', finding.repoFact), refs);
      if (finding.id === 'esjs') reasons.append(link({label: 'Read the local lint run record',
        url: 'https://github.com/sahilahmed21/hopgraph/blob/main/bench/eslint-case/summary.json'}));
      const controls = element('div');
      controls.className = 'review-actions desk-controls';
      controls.append(label, markPending);
      action.append(reasons, controls);
      scheduleThread();
      get('upgrade-path').replaceChildren();
      get('upgrade-graph-status').textContent = live ? '' : 'Recorded release. Live graph is unavailable here.';
      get('upgrade-trace').disabled = !live;
      citation.textContent = source(finding.citation).version === review.to ?
        'Target citation matches ESLint ' + review.to + '.' : 'Target citation is outside the selected release.';
      saveSelection(updateURL);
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
    const wanted = params.get('finding');
    select(review.findings.find((finding) => finding.id === wanted) || review.findings[0], false);
    refreshNote();
    loading.hidden = true;
    workspace.hidden = false;
    if ('ResizeObserver' in window) new ResizeObserver(scheduleThread).observe(desk);
    addEventListener('scroll', scheduleThread, {passive: true});
  }

  fetch(asset).then((response) => {
    if (!response.ok) throw new Error('Review unavailable');
    return response.json();
  }).then(openReview).catch(() => {
    loading.textContent = 'The recorded review could not load. Open the upgrade PR above or the Node.js review below.';
  });
})();
