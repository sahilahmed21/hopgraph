const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const [replay, enabled] = process.argv.slice(2);
if (!replay || !enabled) throw new Error('Usage: node tests/browser_demo.cjs <recorded artifact> <live-enabled fixture>');
const mime = {'.html':'text/html; charset=utf-8','.css':'text/css','.js':'text/javascript','.json':'application/json'};
const side = (answer) => ({answer, passages:[{pid:'one', title:'Source', text:'Source paragraph'}], path:[], retrieval_ms:1,reader_ms:1});
(async () => {
  const browser = await chromium.launch({executablePath:process.env.HOPGRAPH_CHROME, headless:true});
  try {
    const page = await browser.newPage({viewport:{width:390,height:844}});
    const errors = [];
    const requestUrls = [];
    let postCount = 0;
    let upgradeRequests = 0;
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', r => requestUrls.push(r.url()));
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname === 'live.invalid') {
        const headers = {'access-control-allow-origin':'https://enabled.invalid','access-control-allow-headers':'content-type','access-control-allow-methods':'GET, POST, OPTIONS','access-control-expose-headers':'Retry-After, X-Request-ID'};
        if (route.request().method() === 'OPTIONS') return route.fulfill({status:204,headers});
        if (url.pathname === '/readyz') return route.fulfill({headers,json:{ready:true,backend:'hydradb'}});
        if (url.pathname === '/api/upgrade/analyze') {
          upgradeRequests++;
          if (upgradeRequests === 2) return route.fulfill({status:429, headers:{...headers,'retry-after':'15'},json:{detail:'Analyzer busy.'}});
          return route.fulfill({headers,json:{repo:'demo/repo',number:42,title:'Update ESLint',
            bumped:[{pkg:'eslint',from:'9',to:'10',state:'no_finding',findings:[],comment:'### ESLint review'}],
            detected:['eslint'],scope:'Install checks.',timing_ms:{fetch:10,analyse:20}}});
        }
        if (url.pathname === '/api/upgrade-trace/lookup') return route.fulfill({headers,json:{
          backend:'hydradb', review:'eslint-v10', finding:'lookup', start:'ESLint 10.17.0',
          source:'https://eslint.org/docs/latest/use/migrate-to-10.0.0#config-lookup-from-file',
          edges:[{type:'HAS_REVIEW_FINDING',to:'Configuration lookup now starts at the linted file'},
            {type:'CITES_TARGET_RELEASE',to:'ESLint 10 migration guide'}],
        }});
        postCount++;
        if (postCount === 3) return route.fulfill({status:503, headers:{...headers,'retry-after':'5','x-request-id':'smoke-ref'},json:{code:'busy'}});
        if (postCount === 4) return route.abort('failed');
        if (postCount === 5) return route.fulfill({headers,json:{unexpected:true}});
        return route.fulfill({headers,json:{rag:side('Dense answer '+postCount),graph:side('Graph answer '+postCount),cost_usd:0}});
      }
      if (!['replay.invalid','enabled.invalid'].includes(url.hostname)) return route.abort();
      const root = url.hostname === 'replay.invalid' ? replay : enabled;
      const filename = path.join(root,url.pathname === '/' ? 'index.html' : url.pathname.slice(1));
      return route.fulfill({path:filename,contentType:mime[path.extname(filename)]});
    });
    await page.goto('https://replay.invalid/');
    await page.context().grantPermissions(['clipboard-read', 'clipboard-write'], {origin:'https://replay.invalid'});
    await page.getByRole('heading', {name:'Know what to check before you merge.'}).waitFor();
    const upgrade = page.locator('#eslint-review');
    await upgrade.getByRole('heading', {name:/Shared config imports/}).waitFor();
    await page.locator('#upgrade-proof-strip').getByText('41.6%', {exact:true}).waitFor();
    await page.locator('#upgrade-score-table').getByText('Model + notes + registry facts', {exact:true}).waitFor();
    await page.locator('#upgrade-transfer').getByText(/caught 1 of 10 failures/).waitFor();
    for (const width of [320, 390, 768, 1440]) {
      await page.setViewportSize({width, height:844});
      const layout = await page.evaluate(() => ({
        pageWidth: document.documentElement.scrollWidth, viewportWidth: innerWidth,
        verdictBottom: document.querySelector('.desk-verdict').getBoundingClientRect().bottom,
        copyBottom: document.getElementById('upgrade-copy').getBoundingClientRect().bottom,
        viewportHeight: innerHeight,
      }));
      assert.ok(layout.pageWidth <= layout.viewportWidth, JSON.stringify(layout));
      if ([390, 1440].includes(width)) {
        assert.ok(layout.verdictBottom <= layout.viewportHeight, JSON.stringify(layout));
        assert.ok(layout.copyBottom <= layout.viewportHeight, JSON.stringify(layout));
      }
    }
    await page.setViewportSize({width:390,height:844});
    await upgrade.getByRole('link', {name:'See the import in the diff'}).click();
    assert.equal(await page.evaluate(() => document.activeElement.id), 'upgrade-import-line');
    await page.locator('#upgrade-replays').getByRole('link', {name:'Cannot determine'}).click();
    await page.locator('#upgrade-replay').getByText(/head lockfile or manifests unreadable/).waitFor();
    await page.locator('#upgrade-replays').getByRole('link', {name:'Peer range mismatch'}).click();
    await page.locator('#upgrade-replay').getByText(/peer-requires/).first().waitFor();
    await page.locator('#upgrade-replays').getByRole('link', {name:'Missing import'}).click();
    await upgrade.getByRole('button', {name:'Node runtime'}).click();
    await upgrade.getByRole('heading', {name:'The pinned Node version meets the target range'}).waitFor();
    assert.match(page.url(), /finding=runtime#eslint-review$/);
    await page.reload();
    await upgrade.getByRole('heading', {name:'The pinned Node version meets the target range'}).waitFor();
    await upgrade.getByRole('checkbox', {name:'Include this finding in the PR comment'}).check();
    await upgrade.getByRole('button', {name:'Mark unresolved'}).click();
    const saved = await upgrade.getByRole('link', {name:'Link to this review'}).getAttribute('href');
    await page.goto(saved);
    await upgrade.getByText('Preview Markdown', {exact:true}).click();
    const pending = await upgrade.getByRole('textbox', {name:'PR comment Markdown'}).inputValue();
    assert.match(pending, /Reviewer status.*Unresolved/);
    assert.match(pending, /package engines/);
    await upgrade.getByRole('checkbox', {name:'Include this finding in the PR comment'}).uncheck();
    const preview = await upgrade.getByRole('textbox', {name:'PR comment Markdown'}).inputValue();
    assert.ok(preview.includes('/tooling/eslint/base.js#L5'));
    assert.doesNotMatch(preview, /package engines/);
    await upgrade.getByRole('button', {name:'Copy PR comment'}).click();
    await upgrade.getByText('PR comment copied.', {exact:true}).waitFor();
    assert.equal((await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, '\n'), preview);
    await upgrade.getByText('Check citation scope and graph path', {exact:true}).click();
    await upgrade.getByRole('button', {name:'Check an ESLint 9 citation'}).click();
    await upgrade.getByText(/Citation rejected for the target/).waitFor();
    const generic = page.locator('#gen');
    await generic.getByRole('button', {name:'Copy corpus summary'}).click();
    await generic.getByText('Copied the ticked rows with their sources.', {exact:true}).waitFor();
    const corpusSummary = await page.evaluate(() => navigator.clipboard.readText());
    const visibleRows = await generic.locator('#gen-list input:checked').count();
    assert.equal(corpusSummary.split('\n').filter(line => line.startsWith('- [')).length, visibleRows);
    assert.match(corpusSummary, /Source: VersionQA-Software corpus/);
    const earlier = page.getByRole('button', {name:/v8\.0\.0 Single named curve/});
    const later = page.getByRole('button', {name:/v8\.6\.0 List documented/});
    assert.equal(await later.getAttribute('aria-pressed'), 'true');
    await earlier.click();
    assert.equal(await earlier.getAttribute('aria-pressed'), 'true');
    await page.getByText('The v8.0.0 docs describe a single curve.', {exact:false}).waitFor();
    await page.locator('#copy-review').click();
    await page.getByText('Review note copied.', {exact:true}).waitFor();
    const note = await page.evaluate(() => navigator.clipboard.readText());
    assert.match(note, /v8\.0\.0\/doc\/api\/tls\.md#L970/);
    await later.click();
    assert.equal(await later.getAttribute('aria-pressed'), 'true');
    const reviewLink = page.getByRole('link', {name:'Inspect the recorded answer'});
    if (await reviewLink.isVisible()) {
      await reviewLink.click();
      await page.getByRole('heading', {name:'Reviewer-selected change records'}).waitFor();
      await page.getByText('(generated summary)', {exact:false}).waitFor();
      await page.goto('https://replay.invalid/#multihop');
    }
    await page.goto('https://replay.invalid/#multihop');
    await page.getByRole('heading',{name:/What nationality/}).waitFor();
    assert.equal(await page.locator('#source-title').textContent(),'Kelvin Tong');
    await page.getByRole('link',{name:'Same required sources, different answers'}).click();
    await page.getByRole('heading',{name:/father of Dionysius/}).waitFor();
    await page.getByRole('link',{name:/Dionysius Vossius Vector RAG retrieved/}).focus();
    await page.keyboard.press('Enter');
    await page.locator('#source-title').filter({hasText:'Dionysius Vossius'}).waitFor();
    assert.equal(await page.evaluate(()=>document.activeElement.id),'source-title');
    const deepLink = page.url();
    await page.reload();
    await page.locator('#source-title').filter({hasText:'Dionysius Vossius'}).waitFor();
    assert.equal(page.url(),deepLink);
    await page.getByRole('link',{name:'Dense finds the missing source'}).click();
    await page.getByRole('heading',{name:/Which film has more directors/}).waitFor();
    await page.getByRole('button',{name:'MuSiQue'}).click();
    assert.equal(await page.getByRole('button',{name:'MuSiQue'}).getAttribute('aria-pressed'),'true');
    for (const width of [320,390,768,1024,1440]) {
      await page.setViewportSize({width,height:900});
      const dimensions = await page.evaluate(()=>[document.documentElement.scrollWidth,innerWidth]);
      assert.ok(dimensions[0]<=dimensions[1],JSON.stringify(dimensions));
    }
    assert.equal(postCount,0);
    assert.ok(!requestUrls.some(url=>url.includes('/api/') || url.includes('/readyz')));
    await page.goto('https://enabled.invalid/');
    await page.locator('#pr-url').fill('https://github.com/demo/repo/pull/42');
    await page.locator('#pr-form').getByRole('button', {name:'Check', exact:true}).click();
    await page.locator('#pr-result').getByText(/No rule fired/).waitFor();
    await page.locator('#pr-form').getByRole('button', {name:'Check', exact:true}).click();
    await page.locator('#pr-status').getByText('Analyzer busy. Try again in 15 seconds.').waitFor();
    await upgrade.getByRole('button', {name:'Config lookup'}).click();
    await upgrade.getByText('Check citation scope and graph path', {exact:true}).click();
    await upgrade.getByRole('button', {name:'Read live graph path'}).click();
    await upgrade.getByText(/Live path read from HydraDB/).waitFor();
    await upgrade.getByText('Cites: ESLint 10 migration guide', {exact:true}).waitFor();
    await page.getByText('Live retrieval is available.',{exact:true}).waitFor();
    async function submit(index) {
      const ask = page.locator('#ask');
      await ask.getByRole('textbox').fill('Question number '+index);
      await ask.getByRole('button',{name:'Ask live',exact:true}).click();
    }
    for (const index of [1,2]) {
      await submit(index);
      await page.getByText('Graph answer '+index,{exact:true}).waitFor();
    }
    await submit(3); await page.getByText(/The live service is busy.*smoke-ref/).waitFor();
    await submit(4); await page.getByText(/The live connection failed/).waitFor();
    await submit(5); await page.getByText(/unreadable response/).waitFor();
    await submit(6); await page.getByText('Graph answer 6',{exact:true}).waitFor();
    assert.equal(postCount,6);
    assert.deepEqual(errors,[]);
    console.log('PASS: release selection, copied source-backed note, recorded answer provenance, three multi-hop cases, keyboard source selection, deep-link reload, benchmark switch, five viewports, two consecutive live answers, busy/transport/malformed payload and recovery.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1});
