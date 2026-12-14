// Run with: node --test tests/depcheck.test.cjs   (tests/test_depcheck_js.py runs it under pytest)
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const DC = require('../proveit/web/depcheck.js');

const web = path.join(__dirname, '..', 'proveit', 'web');
const R = JSON.parse(fs.readFileSync(path.join(web, 'review.json'), 'utf8'));
const D = JSON.parse(fs.readFileSync(path.join(web, 'deps.json'), 'utf8'));

test('requirements.txt: pins, ranges, extras, comments, unknown packages', () => {
  const deps = DC.parse('# c\nnumpy==2.0.1  # pinned\npandas>=1.5,<2 ; python_version>"3"\nscipy~=1.10.0\nrequests==2.31.0\ntorch\nflask<3\n-r other.txt\n');
  const by = Object.fromEntries(deps.map((d) => [d.name, d]));
  assert.equal(by.numpy.token, '2.0.1'); assert.equal(by.numpy.project, 'numpy');
  assert.equal(by.pandas.token, '1.5'); assert.match(by.pandas.note, /lower bound/);
  assert.equal(by.scipy.token, '1.10.0');
  assert.equal(by.requests.project, null);
  assert.equal(by.torch.token, null); assert.match(by.torch.note, /no version/);
  assert.equal(by.flask.token, null); assert.match(by.flask.note, /upper bound/);
  assert.equal(deps.length, 6);
});

test('package.json, Dockerfile and go.mod', () => {
  assert.deepEqual(DC.parse('{"engines":{"node":">=10.0.0 <12"},"dependencies":{"a":"1","b":"2"}}').map((d) => [d.project, d.token]), [['nodejs', '10.0.0'], [null, null]]);
  const docker = DC.parse('FROM node:10-alpine AS build\nFROM --platform=linux/amd64 python:3.8-slim\nFROM scratch\nFROM node:lts');
  assert.deepEqual(docker.map((d) => [d.project, d.token]), [['nodejs', '10'], ['python', '3.8'], [null, null], ['nodejs', null]]);
  assert.deepEqual(DC.parse('module x\n\ngo 1.21\n').map((d) => [d.project, d.token]), [['golang', '1.21']]);
  assert.throws(() => DC.parse('{not json'), /valid JSON/);
});

test('resolve maps tokens to corpus labels and refuses outside the corpus', () => {
  const n = R.projects.numpy.versions, node = R.projects.nodejs.versions, go = R.projects.golang.versions;
  assert.equal(n[DC.resolve(n, '2.1.3').i], '2.1.3');
  assert.equal(DC.resolve(n, '1.26.4').how, 'older');
  assert.equal(DC.resolve(n, '9.0.0').how, 'newer');
  assert.equal(node[DC.resolve(node, '10.16.3').i], '10.x');
  assert.equal(node[DC.resolve(node, '10').i], '10.x');
  assert.equal(go[DC.resolve(go, '1.21').i], 'go1.21.0');
  assert.equal(R.projects.pytorch.versions[DC.resolve(R.projects.pytorch.versions, '2.0.1').i], '2.0');
});

test('review lists stored findings between the two versions, and says when it cannot', () => {
  const dep = (project, token, name = project) => ({ name, project, token, note: '' });
  const np = DC.review(dep('numpy', '2.0.0'), R, D);
  assert.equal(np.status, 'covered'); assert.equal(np.from, '2.0.0'); assert.ok(np.counts.deprecated + np.counts.removed + np.counts.breaking > 0);
  assert.ok(np.findings.every((f) => f.u.startsWith('https://')));
  assert.equal(DC.review(dep('numpy', '1.26.4'), R, D).status, 'not-covered');
  assert.equal(DC.review(dep(null, '1.0', 'requests'), R, D).status, 'not-covered');
  assert.equal(DC.review(dep('numpy', null), R, D).status, 'not-covered');
  assert.equal(DC.review(dep('numpy', '2.4.0'), R, D).status, 'current');
  const node = DC.review(dep('nodejs', '6'), R, D, '8.x');
  assert.equal(node.status, 'covered'); assert.ok(node.changes > 0); assert.equal(node.to, '8.x');
  assert.match(DC.note([np, DC.review(dep('numpy', '1.26.4'), R, D)]), /not covered/);
});

test('classify and version order', () => {
  assert.equal(DC.classify('X was removed in this release'), 'removed');
  assert.equal(DC.classify('The foo option is deprecated'), 'deprecated');
  assert.equal(DC.classify('A new function was added'), null);
  assert.ok(DC.cmp('1.10.0', '1.9.0') > 0 && DC.cmp('go1.21', '1.20.5') > 0 && DC.cmp('1.0.0rc1', '1.0.0') < 0);
});

test('citations: a source from another release is rejected, an unversioned one is flagged', () => {
  const v = (u, c = '10.17.0') => DC.checkCitation(u, c).verdict;
  assert.equal(v('https://github.com/eslint/eslint/blob/v10.17.0/docs/src/use/migrate-to-10.0.0.md'), 'accepted');
  assert.equal(v('https://github.com/eslint/eslint/blob/v9.39.5/docs/src/use/configure/configuration-files.md'), 'rejected');
  assert.equal(v('https://eslint.org/docs/v9.x/use/configure/configuration-files'), 'rejected');
  assert.equal(v('https://eslint.org/docs/v10.x/use/migrate-to-10.0.0'), 'accepted');
  assert.equal(v('https://eslint.org/docs/latest/use/migrate-to-10.0.0'), 'accepted'); // migrate-to-10.0.0 names the major
  assert.equal(v('https://eslint.org/docs/latest/use/configure/'), 'unversioned');
  assert.equal(v('https://github.com/eslint/eslint/releases/tag/v10.17.0'), 'accepted');
  assert.equal(v('https://github.com/eslint/eslint/releases/tag/v10.16.0'), 'rejected');
  assert.equal(DC.checkCitation('', '1.0.0').verdict, 'unversioned');
});
