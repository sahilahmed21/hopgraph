(() => {
  const form = document.getElementById('pr-form');
  if (!form) return;
  const release = JSON.parse(document.getElementById('demo-release')?.textContent || 'null');
  const live = release ? release.live_api : location.origin;
  const input = document.getElementById('pr-url');
  const status = document.getElementById('pr-status');
  const out = document.getElementById('pr-result');
  const button = form.querySelector('button');
  const el = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };

  function render(data) {
    out.replaceChildren();
    out.append(el('h3', `${data.repo}#${data.number}: ${data.title}`));
    if (!data.bumped.length) out.append(el('p', data.note || 'Nothing to check.', 'muted'));
    for (const b of data.bumped) {
      const card = el('article', undefined, 'upgrade-review');
      card.append(el('h4', `${b.pkg} ${b.from} → ${b.to}${b.new_version ? ' (resolves to ' + b.new_version + ')' : ''}`));
      card.append(el('p', b.state === 'breaks' ? `${b.findings.length} finding(s) likely to fail CI` : b.state === 'no_finding' ? 'No finding' : 'Cannot determine: ' + b.reason, 'review-project'));
      const list = el('ul');
      for (const f of b.findings) {
        const li = el('li');
        li.append(el('strong', `${f.rule} ${f.subject}: `), document.createTextNode(f.detail), el('br'), el('code', f.path.join(' → ')));
        list.append(li);
      }
      card.append(list);
      const note = el('textarea'); note.readOnly = true; note.rows = 8; note.value = b.comment; note.setAttribute('aria-label', 'PR comment Markdown');
      card.append(note);
      out.append(card);
    }
    out.append(el('p', data.scope, 'muted small'));
    out.append(el('p', `Fetched in ${data.timing_ms.fetch} ms, analysed in ${data.timing_ms.analyse} ms. The graph is held in memory for live checks; the benchmark runs the same rules through HydraDB.`, 'muted small'));
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    status.textContent = 'Reading the PR and its registry facts… this takes 10 to 60 seconds.';
    out.replaceChildren(); button.disabled = true;
    try {
      const response = await fetch(new URL('/api/upgrade/analyze', live), {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({url: input.value.trim()}), signal: AbortSignal.timeout(100000)});
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'The check failed.');
      status.textContent = 'Done.';
      render(data);
    } catch (error) {
      status.textContent = error.message || 'The check failed.';
    } finally { button.disabled = false; }
  });
})();
