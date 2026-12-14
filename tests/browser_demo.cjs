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
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', r => requestUrls.push(r.url()));
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname === 'live.invalid') {
        const headers = {'access-control-allow-origin':'https://enabled.invalid','access-control-allow-headers':'content-type','access-control-allow-methods':'GET, POST, OPTIONS','access-control-expose-headers':'Retry-After, X-Request-ID'};
        if (route.request().method() === 'OPTIONS') return route.fulfill({status:204,headers});
        if (url.pathname === '/readyz') return route.fulfill({headers,json:{ready:true,backend:'hydradb'}});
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
    await page.getByRole('heading', {name:'Check what changed before you upgrade.'}).waitFor();
    const earlier = page.getByRole('button', {name:/v8\.0\.0 Single named curve/});
    const later = page.getByRole('button', {name:/v8\.6\.0 List documented/});
    assert.equal(await later.getAttribute('aria-pressed'), 'true');
    await earlier.click();
    assert.equal(await earlier.getAttribute('aria-pressed'), 'true');
    await page.getByText('The v8.0.0 docs describe a single curve.', {exact:false}).waitFor();
    await page.getByRole('button', {name:'Copy review note'}).click();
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
      await page.goto('https://replay.invalid/');
    }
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
