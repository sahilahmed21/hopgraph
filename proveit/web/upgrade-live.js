(() => {
  const form = document.getElementById('pr-form');
  if (!form) return;
  const release = JSON.parse(document.getElementById('demo-release')?.textContent || 'null');
  const live = release ? release.live_api : location.origin;
  const input = document.getElementById('pr-url');
  const status = document.getElementById('pr-status');
  const out = document.getElementById('pr-result');
  const button = form.querySelector('button[type=submit]');
  const cancel = document.getElementById('pr-cancel');
  let pending;
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };

  function render(data) {
    out.replaceChildren();
    out.append(el('h3', `${data.repo}#${data.number}: ${data.title}`));
    if (!Array.isArray(data.bumped)) throw new Error('The live service returned an incomplete review.');
    if (!data.bumped.length) out.append(el('p', data.note || 'No supported major version bump was found.', 'muted'));
    if (data.detected?.length > data.bumped.length) {
      out.append(el('p', 'This review checked ' + data.bumped.length + ' of ' + data.detected.length + ' detected packages.'));
    }
    for (const b of data.bumped) {
      const card = el('article', undefined, 'upgrade-review');
      card.append(el('h4', `${b.pkg} ${b.from} → ${b.to}${b.new_version ? ' (resolves to ' + b.new_version + ')' : ''}`));
      card.append(el('p', b.state === 'breaks' ? `${b.findings.length} potential install or build issue(s)` :
        b.state === 'no_finding' ? 'No rule fired. Continue with your normal CI checks.' : 'Cannot determine: ' + b.reason, 'review-project'));
      const list = el('ul');
      for (const f of b.findings) {
        const li = el('li');
        li.append(el('strong', `${f.rule} ${f.subject}: `), document.createTextNode(f.detail), el('br'), el('code', f.path.join(' → ')));
        list.append(li);
      }
      card.append(list);
      const sg = b.selfgraph;
      if (sg) {
        card.append(el('p', `SelfGraph diff of the base and head commits: ${sg.retired.length} resolved package${sg.retired.length === 1 ? '' : 's'} retired` +
          `${sg.retired.length ? ' (' + sg.retired.slice(0, 4).join(', ') + ')' : ''}, ${sg.added_total} added.` +
          `${sg.confirms.length ? ' It confirms the finding: ' + sg.confirms.join(', ') + ' is still imported.' : ''}`, 'muted'));
      }
      const note = el('textarea'); note.readOnly = true; note.rows = 8; note.value = b.comment; note.setAttribute('aria-label', 'PR comment Markdown');
      const copy = el('button', 'Copy PR comment', 'chip');
      copy.type = 'button';
      const copied = el('p');
      copied.setAttribute('role', 'status');
      copy.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(note.value);
          copied.textContent = 'PR comment copied.';
        } catch {
          note.focus();
          note.select();
          copied.textContent = 'Select and copy the comment.';
        }
      });
      card.append(note, copy, copied);
      out.append(card);
    }
    out.append(el('p', data.scope, 'muted small'));
    const timing = data.timing_ms;
    out.append(el('p', 'Live check · In-memory graph' +
      (timing ? ` · Fetched in ${timing.fetch} ms · Analysed in ${timing.analyse} ms.` : '.'), 'muted small'));
  }

  cancel.addEventListener('click', () => pending?.abort());
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (pending) return;
    if (!live) {
      status.textContent = 'This release is recorded. Open a replay to see a complete review.';
      return;
    }
    const controller = new AbortController();
    pending = controller;
    status.textContent = 'Reading the PR and checking registry facts. This can take up to a minute.';
    out.replaceChildren();
    button.disabled = true;
    cancel.hidden = false;
    try {
      const response = await fetch(new URL('/api/upgrade/analyze', live), {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({url: input.value.trim()}),
        signal: AbortSignal.any([controller.signal, AbortSignal.timeout(100000)])});
      const data = await response.json().catch(() => null);
      if (!response.ok || !data) {
        const retry = response.headers.get('Retry-After');
        const detail = typeof data?.detail === 'string' ? data.detail : 'The live review could not finish.';
        throw new Error(retry && /^\d+$/.test(retry) ? detail + ' Try again in ' + retry + ' seconds.' : detail);
      }
      render(data);
      status.textContent = 'Review ready.';
    } catch (error) {
      out.replaceChildren();
      if (controller.signal.aborted) status.textContent = 'Stopped waiting. The server may still be finishing this check.';
      else if (error.name === 'TimeoutError') status.textContent = 'The live review timed out. Try again or open a recorded review.';
      else status.textContent = error instanceof TypeError ? 'Live review is unavailable. Open a recorded review.' : error.message;
    } finally {
      pending = undefined;
      button.disabled = false;
      cancel.hidden = true;
    }
  });
})();
