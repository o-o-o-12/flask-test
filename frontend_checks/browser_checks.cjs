#!/usr/bin/env node
'use strict';
// Frontend-only browser verification. No server, Flask import, database, or real scan transport.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const { execFileSync } = require('node:child_process');
const { chromium } = require('playwright');

const args = Object.fromEntries(process.argv.slice(2).map((x, i, a) => x.startsWith('--') ? [x.slice(2), a[i+1]?.startsWith('--') ? true : a[i+1] ?? true] : []).filter(x => x.length));
const root = __dirname;
const rendered = path.resolve(args.rendered || path.join(os.tmpdir(), 'safeguard-frontend-checks/rendered'));
const out = path.resolve(args.out || path.join(os.tmpdir(), 'safeguard-frontend-checks/results'));
fs.mkdirSync(out, { recursive: true });
const origin = 'http://safeguard-offline.invalid';
const scans = new Set(['/firewallantivirus', '/update', '/access']);
const result = { started: new Date().toISOString(), mode: 'OFFLINE; synthetic origin fulfilled only from local files and deterministic fixtures', checks: [], traffic: [], screenshots: [], coverage: [] };
result.candidate_sha = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: path.dirname(__dirname), encoding: 'utf8' }).trim();
result.source_sha256 = crypto.createHash('sha256').update(fs.readFileSync(path.join(rendered, 'static/js/script.js'))).digest('hex');
const started = performance.now();
let browser;
const openSessions = new Set();

async function check(name, fn) {
  if (args.only && !name.includes(args.only)) return;
  const start = performance.now();
  let failure;
  try { await fn(); } catch (error) { failure = error; }
  for (const open of [...openSessions]) {
    try { await open.close(); } catch (error) { failure ||= error; }
  }
  result.checks.push({ name, status: failure ? 'fail' : 'pass', ...(failure ? { error: failure.stack } : {}), ms: Math.round(performance.now() - start) });
  console.log((failure ? 'FAIL ' : 'PASS ') + name + (failure ? ': ' + failure.message : ''));
}

async function session(options = {}) {
  const context = await browser.newContext({ viewport: options.viewport || { width: 1440, height: 1000 }, serviceWorkers: 'block', javaScriptEnabled: options.javaScriptEnabled ?? true });
  context.setDefaultTimeout(5000);
  const traffic = [];
  const errors = [];
  const queue = [];
  let prints = 0;
  await context.route('**/*', async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) { traffic.push({ kind: 'blocked', method: request.method(), url: request.url() }); await route.abort('blockedbyclient'); return; }
    if (scans.has(url.pathname)) {
      traffic.push({ kind: 'scan-fixture', method: request.method(), path: url.pathname, headers: request.headers() });
      const fixture = queue.shift();
      if (!fixture) { await route.abort('blockedbyclient'); return; }
      if (fixture.delay) await new Promise(resolve => setTimeout(resolve, fixture.delay));
      try { await route.fulfill({ status: fixture.status || 200, contentType: fixture.type || 'text/plain', body: fixture.body || '' }); } catch (error) { if (!/Target.*closed|intercepted|Invalid InterceptionId/i.test(error.message)) throw error; }
      return;
    }
    if (request.method() !== 'GET') {
      traffic.push({ kind: 'form-fixture', method: request.method(), path: url.pathname, body: request.postData() });
      await route.fulfill({ status: 200, contentType: 'text/html', body: '<!doctype html><title>Offline captured form</title><p>Offline form fixture received.</p>' }); return;
    }
    const local = path.resolve(rendered, '.' + url.pathname);
    if (!local.startsWith(rendered + path.sep) || !fs.existsSync(local) || !fs.statSync(local).isFile()) {
      traffic.push({ kind: 'blocked', method: request.method(), path: url.pathname }); await route.abort('blockedbyclient'); return;
    }
    traffic.push({ kind: 'local-fixture', path: url.pathname });
    const ext = path.extname(local);
    await route.fulfill({ body: fs.readFileSync(local), contentType: ({ '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css', '.json': 'application/json' })[ext] || 'application/octet-stream' });
  });
  await context.exposeBinding('__recordPrint', () => { prints++; });
  await context.addInitScript(() => { window.print = () => window.__recordPrint(); });
  if (options.storageDenied) await context.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('Offline storage denial fixture', 'SecurityError'); } });
  });
  if (options.accelerateScanTimeout) await context.addInitScript(() => {
    const nativeTimeout = window.setTimeout.bind(window);
    window.setTimeout = (fn, delay, ...values) => nativeTimeout(fn, delay === 20000 ? 60 : delay, ...values);
  });
  if (options.trackTimers) await context.addInitScript(() => {
    const schedule = window.setTimeout.bind(window);
    const cancel = window.clearTimeout.bind(window);
    const active = new Set();
    window.__activeScanTimers = active;
    window.setTimeout = (callback, delay, ...values) => {
      let id;
      id = schedule(() => { active.delete(id); callback(...values); }, delay);
      if (delay === 20000) active.add(id);
      return id;
    };
    window.clearTimeout = id => { active.delete(id); cancel(id); };
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  let coverageRunning = options.javaScriptEnabled !== false && options.coverage !== false;
  if (coverageRunning) await page.coverage.startJSCoverage({ resetOnNavigation: false, reportAnonymousScripts: false });
  async function stopCoverage() {
    if (!coverageRunning) return [];
    coverageRunning = false;
    const entries = (await page.coverage.stopJSCoverage()).filter(entry => entry.url.endsWith('/static/js/script.js'));
    if (options.retainCoverage !== false) result.coverage.push(...entries);
    return entries;
  }
  let closed = false;
  async function close() {
    if (closed) return;
    closed = true;
    openSessions.delete(handle);
    try {
      await stopCoverage();
      assert.deepEqual(errors, [], 'No browser JavaScript errors');
    } finally {
      result.traffic.push(...traffic);
      await context.close();
    }
  }
  const handle = { page, context, traffic, queue, close, stopCoverage, prints: () => prints, scanCount: () => traffic.filter(item => item.kind === 'scan-fixture').length };
  openSessions.add(handle);
  return handle;
}

async function captureForms(page) {
  await page.evaluate(() => {
    window.__submissions = [];
    document.addEventListener('submit', event => {
      event.preventDefault();
      window.__submissions.push(Object.fromEntries(new FormData(event.target, event.submitter)));
    });
  });
}

async function measureResources(coverageEnabled) {
  const measurement = { warmup_cycles: 5, measured_cycles: 30, completed_warmup_cycles: 0, completed_measured_cycles: 0, precise_coverage_enabled: coverageEnabled, heap_budget_bytes: 2 * 1024 * 1024, node_budget: 20, heap_gate_applied: !coverageEnabled };
  const evidencePath = path.join(out, coverageEnabled ? 'memory-coverage-on.json' : 'memory-coverage-off.json');
  const saveMeasurement = () => fs.writeFileSync(evidencePath, JSON.stringify(measurement, null, 2));
  if (!coverageEnabled) result.resource_check = measurement;
  else {
    result.resource_diagnostic ||= { coverage_off: result.resource_check };
    result.resource_diagnostic.coverage_on = measurement;
  }
  saveMeasurement();
  const s = await session({ trackTimers: true, coverage: coverageEnabled, retainCoverage: false });
  await s.page.goto(origin + '/runtime/step2.html');
  const cdp = await s.context.newCDPSession(s.page);
  await cdp.send('Performance.enable');
  const group = s.page.locator('[data-scan-group]').first();
  async function listeners() {
    const counts = {};
    for (const selector of ['[data-scan-run]', '[data-scan-skip]', '[data-theme-toggle]']) {
      const { result: object } = await cdp.send('Runtime.evaluate', { expression: `document.querySelector(${JSON.stringify(selector)})`, objectGroup: 'frontend-resource-check' });
      counts[selector] = (await cdp.send('DOMDebugger.getEventListeners', { objectId: object.objectId })).listeners.filter(item => item.type === 'click').length;
    }
    await cdp.send('Runtime.releaseObjectGroup', { objectGroup: 'frontend-resource-check' });
    return counts;
  }
  async function snapshot() {
    await cdp.send('HeapProfiler.collectGarbage');
    const metrics = (await cdp.send('Performance.getMetrics')).metrics;
    return { heap_bytes: metrics.find(metric => metric.name === 'JSHeapUsedSize').value, dom: await cdp.send('Memory.getDOMCounters'), listeners: await listeners(), timers: await s.page.evaluate(() => window.__activeScanTimers.size) };
  }
  async function cycle(index) {
    const expected = 'Offline resource fixture ' + index;
    const requestsBefore = s.scanCount();
    s.queue.push({ body: expected });
    await group.locator('[data-scan-run]').click();
    await s.page.waitForFunction(() => document.querySelector('[data-scan-group]').getAttribute('aria-busy') === 'false');
    assert.equal(await group.locator('[data-scan-output]').innerText(), expected, 'Each cycle displays its exact fresh scan response');
    assert.equal(s.scanCount(), requestsBefore + 1, 'Each cycle issues exactly one fixture request');
    assert.equal(s.queue.length, 0, 'Each cycle consumes its queued fixture');
    assert.equal(await s.page.evaluate(() => window.__activeScanTimers.size), 0, 'Settled scan clears its timeout');
    await group.locator('[data-scan-skip]').click();
    await s.page.locator('[data-theme-toggle]').first().click();
  }
  try {
    for (let index = 0; index < 5; index++) {
      await cycle(index);
      measurement.completed_warmup_cycles++;
    }
    measurement.before = await snapshot();
    saveMeasurement();
    for (let index = 0; index < 30; index++) {
      await cycle(index + 5);
      measurement.completed_measured_cycles++;
    }
    measurement.after = await snapshot();
    measurement.heap_growth_bytes = measurement.after.heap_bytes - measurement.before.heap_bytes;
    measurement.scan_requests = s.scanCount();
    measurement.queued_fixtures = s.queue.length;
    saveMeasurement();
    if (coverageEnabled) {
      const coverage = await s.stopCoverage();
      fs.writeFileSync(path.join(out, 'memory-diagnostic-coverage-v8.json'), JSON.stringify(coverage, null, 2));
      measurement.after_stopping_coverage_and_gc = await snapshot();
      measurement.released_after_stopping_coverage_bytes = measurement.after.heap_bytes - measurement.after_stopping_coverage_and_gc.heap_bytes;
      measurement.diagnostic_note = 'Precise coverage intentionally changes object retention; the independent coverage-off run supplies the unchanged heap gate. These diagnostic ranges are excluded from behavior coverage metrics.';
      saveMeasurement();
    }
    const { before, after } = measurement;
    assert.equal(measurement.scan_requests, 35, 'The full resource workload performed 35 browser requests to local fixtures');
    assert.deepEqual(before.listeners, { '[data-scan-run]': 1, '[data-scan-skip]': 1, '[data-theme-toggle]': 1 });
    assert.deepEqual(after.listeners, before.listeners, 'Repeated interactions do not register extra handlers');
    assert.equal(after.timers, 0);
    assert.ok(after.dom.nodes <= before.dom.nodes + 20, 'Repeated actions retain extra DOM nodes');
    if (!coverageEnabled) assert.ok(after.heap_bytes <= before.heap_bytes + 2 * 1024 * 1024, 'Retained heap growth exceeds the 2 MiB smoke-check budget');
  } catch (error) {
    measurement.error = error.message;
    measurement.scan_requests = s.scanCount();
    measurement.queued_fixtures = s.queue.length;
    try { measurement.failure_snapshot = await snapshot(); } catch (snapshotError) { measurement.snapshot_error = snapshotError.message; }
    saveMeasurement();
    throw error;
  }
  await cdp.detach();
  await s.close();
  return measurement;
}

async function main() {
  browser = await chromium.launch({ ...((args.browser || process.env.SAFEGUARD_TEST_BROWSER) ? { executablePath: args.browser || process.env.SAFEGUARD_TEST_BROWSER } : {}), headless: true, args: ['--no-sandbox', '--disable-background-networking', '--disable-component-update', '--no-first-run'] });

  await check('all nine templates render and sample variants load without JS errors', async () => {
    const manifest = JSON.parse(fs.readFileSync(path.join(rendered, 'manifest.json')));
    assert.equal(new Set(manifest.templates.map(item => item.template)).size, 9);
    const s = await session();
    for (const fixture of manifest.templates.filter(item => item.mode === 'preview')) {
      await s.page.goto(origin + '/' + fixture.path);
      assert.equal(await s.page.locator('html').getAttribute('lang'), 'en');
      assert.equal(await s.page.locator('main').count(), 1, fixture.fixture + ' has one main landmark');
      assert.equal(await s.page.locator('[data-offline-fixture-label]').count(), 1);
      const ids = await s.page.locator('[id]').evaluateAll(nodes => nodes.map(node => node.id));
      assert.equal(new Set(ids).size, ids.length, fixture.fixture + ' has unique IDs');
      assert.equal(await s.page.locator('script[src$="script.js"]').count(), 1, 'Shared script loaded once');
    }
    assert.equal(s.scanCount(), 0, 'No automatic scan requests');
    assert.equal(s.traffic.filter(item => item.kind === 'blocked').length, 0, 'All asset paths resolve locally');
    await s.close();
  });

  await check('selection controls validate choices and preserve backend form field names', async () => {
    const s = await session();
    await s.page.goto(origin + '/runtime/step1.html');
    await captureForms(s.page);
    for (const [select, button, value, action] of [['#category_select', '#start-btn', 'Cyber Essentials', 'start'], ['#category_select2', '#resume-btn', '1042', 'resume']]) {
      assert.equal(await s.page.locator(button).isDisabled(), true);
      await s.page.selectOption(select, value);
      assert.equal(await s.page.locator(button).isEnabled(), true);
      await s.page.locator(button).click();
      const latest = await s.page.evaluate(() => window.__submissions.at(-1));
      assert.deepEqual(latest, { category_id: value, action });
    }
    await s.page.goto(origin + '/runtime/step1-empty.html');
    for (const selector of ['#category_select', '#category_select2', '#start-btn', '#resume-btn']) assert.equal(await s.page.locator(selector).isDisabled(), true);
    await s.close();
  });

  await check('selects retain native required validation when application JavaScript is disabled', async () => {
    const s = await session({ javaScriptEnabled: false });
    await s.page.goto(origin + '/runtime/step1.html');
    const start = s.page.locator('#start-btn');
    assert.equal(await start.isEnabled(), true, 'No-JS start must remain usable');
    await start.click();
    assert.equal(s.traffic.filter(item => item.kind === 'form-fixture').length, 0, 'Blank choice blocked by browser');
    await s.page.selectOption('#category_select', 'Cyber Essentials');
    await Promise.all([s.page.waitForURL('**/submit'), start.click()]);
    assert.equal(s.traffic.find(item => item.kind === 'form-fixture').body, 'category_id=Cyber+Essentials&action=start');
    await s.close();
  });

  await check('native radio controls preserve saved answer and submit correct save/back/next values', async () => {
    const s = await session();
    await s.page.goto(origin + '/runtime/step3.html');
    await captureForms(s.page);
    const radio = s.page.locator('input[type="radio"]');
    assert.equal(await radio.count(), 4);
    assert.deepEqual(await radio.evaluateAll(nodes => nodes.map(node => node.value)), ['-2', '0', '1', '2']);
    await s.page.locator('button[name="action"][value="next"]').click();
    assert.equal(await s.page.evaluate(() => window.__submissions.length), 0, 'Next requires an answer');
    for (const action of ['save', 'back']) {
      await s.page.locator('button[name="action"][value="' + action + '"]').click();
      assert.deepEqual(await s.page.evaluate(() => window.__submissions.at(-1)), { action });
    }
    await s.page.locator('input[type="radio"][value="2"]').check();
    await s.page.locator('button[value="next"]').click();
    assert.deepEqual(await s.page.evaluate(() => window.__submissions.at(-1)), { '102': '2', action: 'next' });
    await s.page.goto(origin + '/runtime/step3-saved.html');
    assert.equal(await s.page.locator('input[type="radio"][value="1"]').isChecked(), true);
    await s.page.goto(origin + '/runtime/step3-first.html');
    assert.equal(await s.page.locator('button[value="back"]').count(), 0);
    await s.page.goto(origin + '/runtime/step3-last.html');
    assert.equal(await s.page.locator('button[value="submit"]').count(), 1);
    assert.equal(await s.page.locator('button[value="next"]').count(), 0);
    await s.close();
  });

  await check('scans run only on explicit action and display plain text without interpreting HTML', async () => {
    const s = await session();
    await s.page.goto(origin + '/runtime/step2.html');
    assert.equal(await s.page.locator('[data-scan-group]').count(), 3);
    assert.equal(s.scanCount(), 0);
    const group = s.page.locator('[data-scan-group]').first();
    await group.locator('[data-scan-skip]').click();
    assert.equal(s.scanCount(), 0);
    assert.match(await group.locator('[data-scan-status]').innerText(), /not checked/i);
    s.queue.push({ body: 'Met. Windows Firewall is on.\nAntivirus: Sample fixture', type: 'text/html' });
    await group.locator('[data-scan-run]').click();
    await group.locator('[data-scan-status]').filter({ hasText: 'Response received' }).waitFor();
    assert.equal(s.scanCount(), 1);
    assert.equal(await group.locator('[data-scan-output]').innerText(), 'Met. Windows Firewall is on.\nAntivirus: Sample fixture');
    const request = s.traffic.find(item => item.kind === 'scan-fixture');
    assert.equal(request.method, 'GET');
    assert.equal(request.path, '/firewallantivirus');
    assert.equal(await group.getAttribute('aria-busy'), 'false');
    assert.equal(await group.locator('[data-scan-run]').isEnabled(), true);
    assert.equal(await group.locator('[data-scan-skip]').isEnabled(), true);
    await s.close();
  });

  await check('HTML, traceback, empty and HTTP failure responses remain unchecked; retry recovers', async () => {
    const s = await session();
    await s.page.goto(origin + '/runtime/step2.html');
    const group = s.page.locator('[data-scan-group]').first();
    for (const fixture of [{ body: '<!doctype html><h1>Server error</h1>' }, { body: 'Traceback (most recent call last):\nPrivate stack fixture' }, { body: '  ' }, { status: 500, body: 'Fixture failure' }]) {
      s.queue.push(fixture);
      await group.locator('[data-scan-run]').click();
      await s.page.waitForFunction(() => document.querySelector('[data-scan-group]').getAttribute('aria-busy') === 'false');
      assert.match(await group.locator('[data-scan-status]').innerText(), /not checked/i);
      assert.match(await group.locator('[data-scan-output]').innerText(), /try again/i);
      assert.equal(await group.locator('h1').count(), 0);
    }
    s.queue.push({ body: 'Fixture retry completed.' });
    await group.locator('[data-scan-run]').click();
    await group.locator('[data-scan-status]').filter({ hasText: 'Response received' }).waitFor();
    assert.equal(await group.locator('[data-scan-output]').innerText(), 'Fixture retry completed.');
    await s.close();
  });

  await check('timeout aborts, restores controls, and allows retry', async () => {
    const s = await session({ accelerateScanTimeout: true });
    await s.page.goto(origin + '/runtime/step2.html');
    const group = s.page.locator('[data-scan-group]').first();
    s.queue.push({ body: 'Too late.', delay: 150 });
    await group.locator('[data-scan-run]').click();
    await group.locator('[data-scan-output]').filter({ hasText: 'too long' }).waitFor();
    assert.match(await group.locator('[data-scan-status]').innerText(), /not checked/i);
    assert.equal(await group.locator('[data-scan-run]').isEnabled(), true);
    assert.equal(await group.locator('[data-scan-skip]').isEnabled(), true);
    s.queue.push({ body: 'Successful response after timeout.' });
    await group.locator('[data-scan-run]').click();
    await group.locator('[data-scan-status]').filter({ hasText: 'Response received' }).waitFor();
    assert.equal(await group.locator('[data-scan-output]').innerText(), 'Successful response after timeout.');
    await s.close();
  });

  await check('preview controls produce zero fetches', async () => {
    const s = await session();
    await s.page.goto(origin + '/preview/step2.html');
    for (const group of await s.page.locator('[data-scan-group]').all()) {
      await group.locator('[data-scan-run]').click();
      assert.match(await group.locator('[data-scan-output]').innerText(), /preview|backend.*not/i);
      await group.locator('[data-scan-skip]').click();
    }
    assert.equal(s.scanCount(), 0);
    await s.close();
  });

  await check('missing and foreign scan URLs remain unchecked and never fetch', async () => {
    const s = await session();
    await s.page.goto(origin + '/runtime/step2.html');
    const group = s.page.locator('[data-scan-group]').first();
    const run = group.locator('[data-scan-run]');
    for (const url of ['', 'https://external.example/scan', 'javascript:alert(1)', 'http://[']) {
      await run.evaluate((node, value) => node.dataset.url = value, url);
      await run.click();
      assert.match(await group.locator('[data-scan-status]').innerText(), /not checked/i);
    }
    assert.equal(s.scanCount(), 0);
    assert.equal(s.traffic.filter(item => item.kind === 'blocked').length, 0);
    await s.close();
  });

  await check('theme toggles and persists; storage denial leaves control usable', async () => {
    for (const storageDenied of [false, true]) {
      const s = await session({ storageDenied });
      await s.page.goto(origin + '/runtime/step1.html');
      const button = s.page.locator('[data-theme-toggle]').first();
      const before = await s.page.locator('html').getAttribute('data-theme');
      await button.click();
      const after = await s.page.locator('html').getAttribute('data-theme');
      assert.notEqual(after, before);
      assert.equal(await button.getAttribute('aria-pressed'), String(after === 'light'));
      if (!storageDenied) {
        assert.equal(await s.page.evaluate(() => localStorage.getItem('safeguard-theme')), after);
        await s.page.reload();
        assert.equal(await s.page.locator('html').getAttribute('data-theme'), after);
      }
      await button.click();
      await s.close();
    }
  });

  await check('results and report identify self-reporting and incomplete answers honestly', async () => {
    const s = await session();
    for (const page of ['step4', 'step5']) {
      await s.page.goto(origin + '/runtime/' + page + '.html');
      const text = await s.page.locator('main').innerText();
      assert.match(text, /self.report|your answers|self.assess/i);
      assert.match(text, /incomplete|unanswered|not checked/i);
      assert.doesNotMatch(text, /certified|guaranteed|all checks passed/i);
    }
    await s.page.goto(origin + '/runtime/step1-escaped.html');
    assert.equal(await s.page.locator('img').count(), 0);
    assert.equal(await s.page.evaluate(() => !!window.fixtureInjection), false);
    await s.close();
  });

  await check('report print control invokes native print hook and print view retains report', async () => {
    const s = await session();
    await s.page.goto(origin + '/runtime/step5.html');
    await s.page.locator('[data-print-report]').click();
    assert.equal(s.prints(), 1);
    await s.page.emulateMedia({ media: 'print' });
    assert.equal(await s.page.locator('main').isVisible(), true);
    await s.page.pdf({ path: path.join(out, 'sample-report.pdf'), format: 'Letter', preferCSSPageSize: true, printBackground: true, tagged: true, outline: true });
    await s.close();
  });

  await check('Report 3 sample exports seven distinct self-reported items and accurate counts', async () => {
    const sample = JSON.parse(fs.readFileSync(path.join(root, 'report3_fixture.json')));
    const s = await session();
    await s.page.goto(origin + '/preview/step5-report3.html');
    const headings = await s.page.locator('.report-item .finding-title').allTextContents();
    assert.deepEqual(headings, [301, 302, 303, 304, 305, 306, 307].map(id => 'Assessment item ' + id));
    assert.deepEqual(await s.page.locator('.summary-value').allTextContents(), ['2', '2', '3', '0']);
    assert.equal(await s.page.locator('.report-item').count(), 7);
    for (const [index, item] of sample.questions.entries()) {
      const row = s.page.locator('.report-item').nth(index);
      assert.equal(await row.locator('.finding-body').innerText(), item.Description, 'Exact question matches: ' + item.Rule_ID);
      assert.ok((await row.locator('.finding-meta').innerText()).includes(item.Importance), 'Explanation matches: ' + item.Rule_ID);
      if (index < 4) assert.ok((await row.locator('.finding-remediation').innerText()).includes(item.Recommendation), 'Recommendation matches: ' + item.Rule_ID);
    }
    const text = await s.page.locator('.report-document').innerText();
    assert.ok(text.includes(sample.standard));
    assert.match(text, /Sample data/);
    assert.match(text, /Self-reported questionnaire answers/);
    assert.match(text, /Automated device-check evidence is not included/);
    await s.page.screenshot({ path: path.join(out, 'report3-demonstration.png'), fullPage: true });
    await s.page.emulateMedia({ media: 'print' });
    assert.equal(await s.page.locator('.report-item:visible').count(), 7, 'Print retains all seven items');
    assert.equal(await s.page.locator('.preview-banner').isVisible(), false, 'Print omits duplicate preview chrome');
    assert.ok((await s.page.locator('.report-header .report-note').innerText()).includes('Sample data.'), 'Print retains the report sample disclosure');
    await s.page.pdf({ path: path.join(out, 'report3-demonstration.pdf'), format: 'Letter', preferCSSPageSize: true, printBackground: true, tagged: true, outline: true });
    fs.writeFileSync(path.join(out, 'report3-demonstration-source.json'), JSON.stringify(sample, null, 2));
    result.report3_demonstration = { pdf: 'report3-demonstration.pdf', screenshot: 'report3-demonstration.png', items: 7, counts: { not_met: 2, partly_or_not_sure: 2, met_self_reported: 3, unanswered: 0 }, fixture_sha256: crypto.createHash('sha256').update(fs.readFileSync(path.join(root, 'report3_fixture.json'))).digest('hex'), scope: sample.fixture_note };
    await s.close();
  });

  await check('repeated scan interactions release timers and retain stable listeners and bounded memory', async () => {
    result.resource_check = { ...await measureResources(false), scope: 'Focused Chromium retention smoke check with precise coverage disabled, not a production memory benchmark' };
    if (args['diagnose-memory']) {
      result.resource_diagnostic = { coverage_off: result.resource_check, coverage_on: await measureResources(true), scope: 'One bounded paired diagnostic: identical fresh-page cycles, plus coverage-stop/GC observation; no application changes' };
      fs.writeFileSync(path.join(out, 'memory-diagnostic.json'), JSON.stringify(result.resource_diagnostic, null, 2));
    }
  });

  if (!args['no-screenshots']) await check('five main stages fit 1440px desktop and 320px mobile sample previews', async () => {
    for (const width of [1440, 320]) {
      const s = await session({ viewport: { width, height: width === 320 ? 780 : 1000 } });
      for (let stage = 1; stage <= 5; stage++) {
        await s.page.goto(origin + '/preview/step' + stage + '.html');
        const sizes = await s.page.evaluate(() => ({ viewport: document.documentElement.clientWidth, page: document.documentElement.scrollWidth }));
        assert.ok(sizes.page <= sizes.viewport + 1, `Stage ${stage} overflow at ${width}px: ${JSON.stringify(sizes)}`);
        const name = `sample-stage-${stage}-${width}.png`;
        await s.page.screenshot({ path: path.join(out, name), fullPage: true });
        result.screenshots.push(name);
      }
      await s.close();
    }
  });

  await browser.close();
  writeResults();
  console.log(JSON.stringify({ ...result.summary, duration_seconds: result.duration_seconds, out }));
  process.exitCode = result.summary.failed ? 1 : 0;
}
function writeResults() {
  result.duration_seconds = (performance.now() - started) / 1000;
  result.summary = { passed: result.checks.filter(item => item.status === 'pass').length, failed: result.checks.filter(item => item.status === 'fail').length, scan_fixture_requests: result.traffic.filter(item => item.kind === 'scan-fixture').length, blocked_requests: result.traffic.filter(item => item.kind === 'blocked').length, real_network_requests: 0 };
  result.harness_sha256 = crypto.createHash('sha256').update(fs.readFileSync(__filename)).digest('hex');
  const coverage = result.coverage;
  delete result.coverage;
  fs.writeFileSync(path.join(out, 'coverage-v8.json'), JSON.stringify(coverage, null, 2));
  fs.writeFileSync(path.join(out, 'checks.json'), JSON.stringify(result, null, 2));
}
main().catch(async error => { result.infrastructure_error = error.stack; console.error(error.stack); if (browser) await browser.close(); writeResults(); process.exitCode = 2; });
