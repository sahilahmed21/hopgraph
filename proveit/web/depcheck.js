// Dependency-file upgrade review: pure functions over proveit/web/review.json and deps.json. No network, no model.
// Parses requirements.txt, package.json (engines.node), Dockerfile FROM lines and go.mod; maps what it recognises to the
// 17 projects in the corpus; lists the stored removal / deprecation / breaking lines between your version and a target.
// Anything it cannot map, or a version outside the corpus, is reported as "not covered", never guessed.
(function (root) {
  'use strict';

  const PIP = { numpy: 'numpy', pandas: 'pandas', scipy: 'scipy', tensorflow: 'tensorflow', 'tensorflow-cpu': 'tensorflow', 'tensorflow-gpu': 'tensorflow', torch: 'pytorch' };
  const IMAGES = { node: 'nodejs', python: 'python', golang: 'golang', postgres: 'postgresql', mysql: 'mysql', openjdk: 'java_jdk', 'eclipse-temurin': 'java_jdk', amazoncorretto: 'java_jdk' };
  const KIND = [['deprecated', /deprecat/i], ['removed', /\b(removed?|removal|no longer (supported|available|works?)|drop(s|ped)? support|end[- ]of[- ]life|expired)\b/i], ['breaking', /\b(breaking|backwards?[- ]incompatib\w*|incompatible change|behaviou?r change[sd]?)\b/i]];
  const MAX_SHOWN = 12;

  const norm = (v) => String(v).trim().toLowerCase().replace(/^(go|v)(?=\d)/, '');
  const num = (v) => norm(v).split(/[.\-]/).map((x) => { const m = /^(\d+)(rc|a|b)\d*$/.exec(x); return /^\d+$/.test(x) ? +x : m ? +m[1] - 0.5 : x.startsWith('rc') ? -0.5 : 0; });
  function cmp(a, b) {
    const x = num(a), y = num(b);
    for (let i = 0; i < Math.max(x.length, y.length); i++) { const d = (x[i] ?? 0) - (y[i] ?? 0); if (d) return d; }
    return 0;
  }
  const classify = (t) => { for (const [k, rx] of KIND) if (rx.test(t)) return k; return null; };

  // ---- parsing -------------------------------------------------------------------------------------------------
  function firstVersion(spec) { const m = /(\d+(?:\.\d+)*)/.exec(spec || ''); return m ? m[1] : null; }

  // pip: lowest lower bound of the specifier set (==, ===, ~=, >=, >); upper bounds alone say nothing about "from".
  function pipFrom(spec) {
    const bounds = [...spec.matchAll(/(===|==|~=|>=|>)\s*([0-9][\w.*!+-]*)/g)].map((m) => ({ op: m[1], v: m[2].replace(/\.\*$/, '') }));
    if (!bounds.length) return { token: null, note: spec.trim() ? 'only an upper bound or exclusion: no starting version to review from' : 'no version pinned' };
    bounds.sort((a, b) => cmp(a.v, b.v));
    const b = bounds[0];
    return { token: b.v, note: b.op === '==' || b.op === '===' ? 'pinned' : 'lower bound of the allowed range' };
  }

  function parseRequirements(text) {
    const out = [];
    text.split(/\r?\n/).forEach((raw) => {
      const line = raw.replace(/\s+#.*$/, '').replace(/^#.*$/, '').split(';')[0].trim();
      if (!line || line.startsWith('-') || /^(git\+|https?:)/.test(line)) return;
      const m = /^([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*(.*)$/.exec(line);
      if (!m) return;
      const name = m[1].toLowerCase().replace(/_/g, '-'), { token, note } = pipFrom(m[2]);
      out.push({ file: 'requirements.txt', name, spec: m[2].trim(), project: PIP[name] || null, token, note });
    });
    return out;
  }

  function parsePackageJson(text) {
    let j;
    try { j = JSON.parse(text); } catch { throw new Error('package.json is not valid JSON'); }
    const out = [], node = j && j.engines && j.engines.node;
    if (node) out.push({ file: 'package.json', name: 'node (engines)', spec: String(node), project: 'nodejs', token: firstVersion(node), note: 'first version in the engines range' });
    const n = Object.keys({ ...(j.dependencies || {}), ...(j.devDependencies || {}) }).length;
    if (n) out.push({ file: 'package.json', name: `${n} npm package${n === 1 ? '' : 's'}`, spec: '', project: null, token: null, note: 'npm packages are not in the corpus' });
    return out;
  }

  function parseDockerfile(text) {
    const out = [];
    text.split(/\r?\n/).forEach((line) => {
      const m = /^\s*FROM\s+(?:--platform=\S+\s+)?([^\s:@]+)(?::([^\s@]+))?/i.exec(line);
      if (!m) return;
      const image = m[1].split('/').pop().toLowerCase(), tag = m[2] || '';
      out.push({ file: 'Dockerfile', name: image + (tag ? ':' + tag : ''), spec: tag, project: IMAGES[image] || null, token: /^\d/.test(tag) ? firstVersion(tag) : null,
        note: tag && !/^\d/.test(tag) ? `tag "${tag}" names no version` : (tag ? 'image tag' : 'no tag: latest') });
    });
    return out;
  }

  function parseGoMod(text) {
    const m = /^\s*go\s+(\d+(?:\.\d+)*)/m.exec(text);
    return m ? [{ file: 'go.mod', name: 'go', spec: m[1], project: 'golang', token: m[1], note: 'go directive' }] : [];
  }

  function parse(text) {
    const t = String(text || '').trim();
    if (!t) return [];
    if (t.startsWith('{')) return parsePackageJson(t);
    if (/^\s*FROM\s/im.test(t)) return parseDockerfile(t);
    if (/^\s*(module\s+\S+|go\s+\d)/m.test(t)) return parseGoMod(t);
    return parseRequirements(t);
  }

  // ---- resolving a version to a corpus label --------------------------------------------------------------------
  function resolve(versions, token) {
    const t = norm(token), labels = versions.map(norm);
    let i = labels.indexOf(t);
    if (i >= 0) return { i, how: 'exact' };
    i = labels.findIndex((l) => l.endsWith('.x') && (t === l.slice(0, -2) || t.startsWith(l.slice(0, -1))));
    if (i >= 0) return { i, how: 'series' };
    const parts = t.split('.');
    for (let n = parts.length; n >= 1; n--) {
      const p = parts.slice(0, n).join('.');
      i = labels.findIndex((l) => l === p || l.startsWith(p + '.'));
      if (i >= 0) return { i, how: n === parts.length ? 'prefix' : 'series' };
    }
    const concrete = labels.map((l, k) => [l, k]).filter(([l]) => !l.endsWith('.x') && /^\d/.test(l));
    if (!concrete.length) return { i: -1, how: 'none' };
    const first = versions[concrete[0][1]], last = versions[concrete[concrete.length - 1][1]];
    if (cmp(t, concrete[0][0]) < 0) return { i: -1, how: 'older', first, last };
    if (cmp(t, concrete[concrete.length - 1][0]) > 0) return { i: -1, how: 'newer', first, last };
    const below = concrete.filter(([l]) => cmp(l, t) <= 0).pop();
    return { i: below[1], how: 'nearest' };
  }

  // ---- review of one dependency ---------------------------------------------------------------------------------
  function review(dep, R, D, targetLabel) {
    const out = { dep, status: 'not-covered', reason: '', from: null, to: null, findings: [], counts: { removed: 0, deprecated: 0, breaking: 0 }, changes: 0, truncated: 0, approx: '' };
    if (!dep.project) { out.reason = `${dep.name} is not one of the ${Object.keys(R.projects).length} projects in the corpus. ${dep.note}.`; return out; }
    const P = R.projects[dep.project];
    if (!P) { out.reason = `${dep.project} is not in this build.`; return out; }
    if (!dep.token) { out.reason = `No starting version: ${dep.note}.`; return out; }
    const vs = P.versions, r = resolve(vs, dep.token);
    if (r.i < 0) {
      out.reason = r.how === 'older' ? `${dep.token} is older than the corpus, which covers ${dep.project} ${r.first} to ${r.last}.`
        : r.how === 'newer' ? `${dep.token} is newer than the corpus, which covers ${dep.project} ${r.first} to ${r.last}.` : `${dep.project} has no versions to compare.`;
      return out;
    }
    const j = targetLabel ? vs.indexOf(targetLabel) : vs.length - 1;
    out.from = vs[r.i]; out.to = vs[j];
    out.approx = r.how === 'nearest' ? `${dep.token} is not in the corpus; using the closest earlier release, ${vs[r.i]}.` : (r.how === 'series' ? `Matched ${dep.token} to the ${vs[r.i]} series.` : '');
    if (j <= r.i) { out.status = 'current'; out.reason = `${vs[r.i]} is already the newest release the corpus covers.`; return out; }
    out.status = 'covered';
    const all = [];
    if (P.kind === 'docs') {
      Object.keys(P.pairs).forEach((key) => {
        const [a, b] = key.split('>');
        if (vs.indexOf(a) >= r.i && vs.indexOf(b) <= j) P.pairs[key].forEach((id) => { const rec = R.records[id]; out.changes++; const k = classify(rec.t); if (k) all.push({ v: `${a} → ${b}`, k, s: rec.t, src: rec.f, u: '' }); });
      });
    } else {
      for (let k = r.i + 1; k <= j; k++) {
        const e = D && D.projects[dep.project] && D.projects[dep.project][vs[k]];
        out.changes += (P.notes[vs[k]] || []).length;
        if (e) e.x.forEach((f) => all.push({ v: vs[k], k: f.k, s: f.s, src: 'release notes', u: e.u }));
      }
    }
    all.forEach((f) => { out.counts[f.k]++; });
    const rank = { removed: 0, breaking: 1, deprecated: 2 };
    all.sort((a, b) => rank[a.k] - rank[b.k]);
    out.findings = all.slice(0, MAX_SHOWN);
    out.truncated = Math.max(0, all.length - MAX_SHOWN);
    return out;
  }

  function note(results) {
    const lines = ['Dependency upgrade review (HopGraph, keyword scan of stored release notes and change records)'];
    results.forEach((x) => {
      if (x.status !== 'covered') { lines.push(`- ${x.dep.name}: ${x.status === 'current' ? 'current' : 'not covered'} - ${x.reason}`); return; }
      const c = x.counts;
      lines.push(`- ${x.dep.project} ${x.from} -> ${x.to}: ${c.removed} removed, ${c.breaking} breaking, ${c.deprecated} deprecated matches`);
      x.findings.slice(0, 5).forEach((f) => lines.push(`    [${f.v}] ${f.k}: ${f.s}${f.u ? ' (' + f.u + ')' : ''}`));
    });
    lines.push('Keyword matches on stored excerpts: not a complete list of breaking changes. Check the linked release notes before upgrading.');
    return lines.join('\n');
  }

  // ---- citation check ----------------------------------------------------------------------------------------------
  // Does a cited URL belong to the release a claim is about? Reads the version out of the URL itself (a tag, a ref, a
  // /v9.x/ docs path, migrate-to-9.0.0). It cannot read meaning: it rejects a citation that names another release and
  // flags one that names none ("latest" pages change under you). It accepts a source only when the version it names
  // matches the claim exactly, or, if the URL names only a major (/v10.x/), when that major is the claim's major.
  const URL_VERSION = [
    /[?&]ref=v?(\d+(?:\.\d+){1,2})/, /\/(?:tag|tags|releases\/tag|blob|tree|raw)\/v?(\d+(?:\.\d+){1,2})(?=[/#?]|$)/,
    /\/v(\d+)\.x(?=[/#?]|$)/, /\/v?(\d+\.\d+\.\d+)(?=[/#?.-]|$)/, /migrate-to-(\d+)\.0\.0/,
  ];
  function citedVersion(url) {
    for (const rx of URL_VERSION) { const m = rx.exec(url); if (m) return m[1]; }
    return null;
  }
  function checkCitation(url, claimVersion) {
    const cited = citedVersion(String(url || ''));
    const major = (v) => String(v).split('.')[0];
    if (!cited) return { verdict: 'unversioned', cited: null, claim: claimVersion, reason: 'The URL names no release, so it can change after review. Link a tag or a versioned docs path.' };
    const exact = cited.includes('.') && cited.split('.').length >= 3;
    const ok = exact ? cmp(cited, claimVersion) === 0 || (major(cited) === major(claimVersion) && cited.split('.').length === 2) : major(cited) === major(claimVersion);
    if (ok) return { verdict: 'accepted', cited, claim: claimVersion, reason: `The URL names ${cited}, which matches the release the claim is about (${claimVersion}).` };
    return { verdict: 'rejected', cited, claim: claimVersion, reason: `The URL names ${cited}, but the claim is about ${claimVersion}. A source from another release cannot back it.` };
  }

  const api = { parse, review, resolve, note, classify, cmp, checkCitation, citedVersion };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.DepCheck = api;
})(typeof window !== 'undefined' ? window : globalThis);
