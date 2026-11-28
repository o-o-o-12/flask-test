#!/usr/bin/env node
'use strict';
// Focused accessibility evidence for the real rendered templates. All HTTP is intercepted.
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { execFileSync } = require('node:child_process');
const { chromium } = require('playwright');
const axe = require('axe-core');

const args = Object.fromEntries(process.argv.slice(2).flatMap((value, index, values) => value.startsWith('--') ? [[value.slice(2), values[index + 1]]] : []));
const rendered = path.resolve(args.rendered || path.join(os.tmpdir(), 'safeguard-frontend-checks/rendered'));
const out = path.resolve(args.out || path.join(os.tmpdir(), 'safeguard-frontend-checks/results'));
const details = path.join(out, 'accessibility');
const origin = 'http://safeguard-offline.invalid';
const scanPaths = new Set(['/firewallantivirus', '/update', '/access']);
const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const calibration = '<!doctype html><html lang="en"><head><title>Audit calibration</title></head><body style="background:white;color:black"><main><h1>Audit calibration</h1><p style="color:#aaa">Known low-contrast text.</p><button></button></main></body></html>';
const focusCalibration = '<!doctype html><html lang="en" style="scroll-behavior:smooth"><head><title>Focus calibration</title></head><body><main><h1>Focus calibration</h1><button style="margin-top:1500px">Below-fold target</button></main>OVERLAY</body></html>';
const forcedColorCalibration = '<!doctype html><html lang="en"><head><title>Forced-color calibration</title></head><body style="background:#101820;color:#f4f7fb"><main><h1>Forced-color calibration</h1><p id="forced">The browser supplies this text color.</p><p id="unforced" style="forced-color-adjust:none;color:#aaa;background:white">Intentionally unreadable non-forced text.</p></main></body></html>';
const report = {
  started: new Date().toISOString(),
  candidate_sha: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: path.dirname(__dirname), encoding: 'utf8' }).trim(),
  source_sha256: JSON.parse(fs.readFileSync(path.join(rendered, 'manifest.json'))).sources,
  axe_version: axe.version,
  wcag_tags: tags,
  checks: [], traffic: [],
  scope: 'Offline rendered templates; actual Chromium accessibility tree, computed styles, axe rules and keyboard input. This is not full WCAG conformance, a screen-reader certification or PDF/UA validation.',
  references: [
    'https://developer.chrome.com/docs/devtools/accessibility/reference',
    'https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html',
    'https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast',
    'https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum',
    'https://www.w3.org/WAI/WCAG22/Understanding/focus-visible',
    'https://github.com/dequelabs/axe-core/issues/3978',
    'https://playwright.dev/docs/api/class-page#page-pdf'
  ]
};
fs.mkdirSync(details, { recursive: true });
let browser;

function write(name, value) {
  fs.writeFileSync(path.join(details, name + '.json'), JSON.stringify(value, null, 2));
}

function luminance(rgb) {
  const linear = rgb.map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
  return linear.reduce((sum, value, index) => sum + value * [0.2126, 0.7152, 0.0722][index], 0);
}

function contrast(first, second) {
  const levels = [luminance(first), luminance(second)].sort((a, b) => a - b);
  return (levels[1] + 0.05) / (levels[0] + 0.05);
}

function hue(rgb) {
  const [red, green, blue] = rgb;
  const maximum = Math.max(...rgb);
  const delta = maximum - Math.min(...rgb);
  if (delta === 0) return null;
  const sections = [(green - blue) / delta, (blue - red) / delta + 2, (red - green) / delta + 4];
  return (sections[rgb.indexOf(maximum)] * 60 + 360) % 360;
}

async function renderedColor(page, selector) {
  return page.locator(selector).first().evaluate(element => {
    const color = getComputedStyle(element).color;
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    return { css: color, rgb: Array.from(context.getImageData(0, 0, 1, 1).data).slice(0, 3), label: element.textContent.trim() };
  });
}

async function check(name, test) {
  const item = { name, started: new Date().toISOString() };
  report.checks.push(item);
  try {
    item.evidence = await test();
    item.status = 'pass';
  } catch (error) {
    item.status = 'fail';
    item.error = error.stack;
  }
  write('progress', report);
  console.log(item.status.toUpperCase() + ' ' + name + (item.error ? ': ' + item.error.split('\n')[0] : ''));
}

async function localRoute(route, scanGate) {
  const request = route.request();
  const url = new URL(request.url());
  const entry = { method: request.method(), path: url.pathname };
  report.traffic.push(entry);
  if (url.origin !== origin || request.method() !== 'GET') {
    entry.kind = 'blocked';
    await route.abort('blockedbyclient');
    return;
  }
  if (scanPaths.has(url.pathname)) {
    entry.kind = 'controlled-scan-fixture';
    await scanGate;
    await route.fulfill({ contentType: 'text/plain', body: 'Sample response for accessibility review.' });
    return;
  }
  if (url.pathname === '/audit-calibration.html') {
    entry.kind = 'known-negative-calibration';
    await route.fulfill({ contentType: 'text/html', body: calibration });
    return;
  }
  if (url.pathname.startsWith('/focus-') && url.pathname.endsWith('-calibration.html')) {
    entry.kind = 'known-focus-calibration';
    const overlay = url.pathname === '/focus-obscured-calibration.html' ? '<div aria-hidden="true" style="position:fixed;inset:0;background:white;z-index:10"></div>' : '';
    await route.fulfill({ contentType: 'text/html', body: focusCalibration.replace('OVERLAY', overlay) });
    return;
  }
  if (url.pathname === '/forced-color-calibration.html') {
    entry.kind = 'known-forced-color-calibration';
    await route.fulfill({ contentType: 'text/html', body: forcedColorCalibration });
    return;
  }
  const file = path.resolve(rendered, '.' + url.pathname);
  if (!file.startsWith(rendered + path.sep) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
    entry.kind = 'blocked';
    await route.abort('blockedbyclient');
    return;
  }
  entry.kind = 'local-fixture';
  const contentType = { '.html': 'text/html', '.js': 'application/javascript', '.css': 'text/css', '.json': 'application/json' }[path.extname(file)] || 'application/octet-stream';
  await route.fulfill({ body: fs.readFileSync(file), contentType });
}

async function withPage(options, work) {
  const context = await browser.newContext({ viewport: { width: options.width || 1440, height: 1000 }, serviceWorkers: 'block' });
  let releaseScan;
  const scanGate = new Promise(resolve => { releaseScan = resolve; });
  await context.route('**/*', route => localRoute(route, scanGate));
  const page = await context.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const cdp = await context.newCDPSession(page);
  await cdp.send('DOM.enable');
  await cdp.send('CSS.enable');
  await cdp.send('Accessibility.enable');
  try {
    const value = await work({ page, cdp, releaseScan });
    assert.deepEqual(errors, [], 'Application JavaScript has no uncaught errors');
    return value;
  } finally {
    releaseScan();
    await cdp.detach();
    await context.close();
  }
}

function themeSnapshot() {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  const rgba = color => {
    context.clearRect(0, 0, 1, 1); context.fillStyle = color; context.fillRect(0, 0, 1, 1);
    return Array.from(context.getImageData(0, 0, 1, 1).data, value => value / 255);
  };
  const buttons = Array.from(document.querySelectorAll('.button-primary,.button-secondary')).filter(element => !element.disabled && element.getClientRects().length).map(element => {
    const style = getComputedStyle(element);
    return { label: element.textContent.trim(), color: style.color, background_color: style.backgroundColor, foreground: rgba(style.color), background: rgba(style.backgroundColor), transition_property: style.transitionProperty, transition_duration: style.transitionDuration };
  });
  const animations = document.getAnimations().map(animation => ({ property: animation.transitionProperty || null, state: animation.playState, current_time: animation.currentTime, duration: animation.effect?.getComputedTiming().duration }));
  return { theme: document.documentElement.dataset.theme, buttons, animations };
}

async function load(page, stage, theme) {
  await page.goto(origin + '/runtime/' + stage + '.html');
  if (await page.locator('html').getAttribute('data-theme') !== theme) await page.locator('[data-theme-toggle]').click();
  await page.evaluate(() => document.fonts.ready);
  const entry = { stage, requested_theme: theme, before: await page.evaluate(themeSnapshot) };
  report.theme_loads ||= [];
  report.theme_loads.push(entry);
  write('theme-readiness', report.theme_loads);
  const started = performance.now();
  try {
    // Observe finite native CSS transitions; do not disable, finish or alter them.
    await page.waitForFunction(() => document.getAnimations().every(animation => ['finished', 'idle'].includes(animation.playState)), null, { timeout: 2500, polling: 'raf' });
    entry.after = await page.evaluate(themeSnapshot);
    entry.elapsed_ms = Math.round(performance.now() - started);
    assert.equal(entry.after.theme, theme);
    for (const state of [entry.before, entry.after]) {
      for (const button of state.buttons) {
        button.contrast = contrast(button.foreground.slice(0, 3), button.background.slice(0, 3));
        assert.ok(button.contrast >= 4.5, 'Button text stays readable across theme readiness: ' + button.label + ' = ' + button.contrast);
      }
    }
  } finally {
    write('theme-readiness', report.theme_loads);
  }
}

async function audit(page, name) {
  await page.addScriptTag({ content: axe.source });
  const result = await page.evaluate(values => window.axe.run(document, { runOnly: { type: 'tag', values } }), tags);
  write(name + '-axe', result);
  return {
    violations: result.violations.map(item => ({ id: item.id, impact: item.impact, nodes: item.nodes.map(node => ({ target: node.target, failureSummary: node.failureSummary })) })),
    passed_rules: result.passes.length,
    manual_review: result.incomplete.map(item => ({ id: item.id, nodes: item.nodes.map(node => node.target) }))
  };
}

async function devtoolsEvidence(cdp, name) {
  const tree = await cdp.send('Accessibility.getFullAXTree');
  write(name + '-ax-tree', tree);
  const exposed = tree.nodes.filter(node => !node.ignored);
  const controls = exposed.filter(node => ['button', 'link', 'combobox', 'radio', 'checkbox'].includes(node.role?.value));
  const { root } = await cdp.send('DOM.getDocument', { depth: 0 });
  const styles = [];
  const selectors = ['body', '.summary-item[data-status="bad"] .summary-value', '.summary-item[data-status="partial"] .summary-value', '.summary-item[data-status="good"] .summary-value', '.status-bad', '.status-partial', '.status-good', '[data-scan-status]', '.report-document'];
  for (const selector of selectors) {
    const { nodeId } = await cdp.send('DOM.querySelector', { nodeId: root.nodeId, selector });
    if (!nodeId) continue;
    const { computedStyle } = await cdp.send('CSS.getComputedStyleForNode', { nodeId });
    styles.push({ selector, values: Object.fromEntries(computedStyle.filter(item => /^(color|-webkit-text-fill-color|forced-color-adjust|background-color|font-size|font-weight|line-height|border-.*-color|outline-color|outline-width|display)$/.test(item.name)).map(item => [item.name, item.value])) });
  }
  write(name + '-computed-styles', styles);
  const headings = exposed.filter(node => node.role?.value === 'heading').map(node => ({ text: node.name?.value, level: node.properties?.find(property => property.name === 'level')?.value.value }));
  const bodyStyle = styles.find(item => item.selector === 'body').values;
  return { exposed_nodes: exposed.length, main_landmarks: exposed.filter(node => node.role?.value === 'main').length, unnamed_controls: controls.filter(node => !node.name?.value.trim()).map(node => node.role.value), controls: controls.length, headings, body_color: bodyStyle.color, body_background: bodyStyle['background-color'] };
}

async function layoutEvidence(page) {
  return page.evaluate(() => {
    const visible = element => element.getClientRects().length && getComputedStyle(element).visibility !== 'hidden';
    const targets = Array.from(document.querySelectorAll('button:not(:disabled), select:not(:disabled), a[href], summary, label.answer-option')).filter(visible).filter(element => !element.classList.contains('skip-link'));
    const sizes = targets.map(element => { const box = element.getBoundingClientRect(); return { label: (element.textContent || element.getAttribute('aria-label') || element.tagName).trim().slice(0, 90), width: box.width, height: box.height }; });
    return { viewport: document.documentElement.clientWidth, scroll_width: document.documentElement.scrollWidth, targets: sizes, undersized: sizes.filter(box => box.width < 24 || box.height < 24) };
  });
}

// Browser-resolved sRGB values, not raw design-token guesses. This is only the focus-ring check;
// axe supplies whole-page text-contrast checks and preserves its incomplete results for review.
function focusSnapshot() {
  const element = document.activeElement;
  const style = getComputedStyle(element);
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = 1;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  const rgba = color => {
    context.clearRect(0, 0, 1, 1);
    context.fillStyle = color;
    context.fillRect(0, 0, 1, 1);
    return Array.from(context.getImageData(0, 0, 1, 1).data, value => value / 255);
  };
  const parents = [];
  for (let parent = element.parentElement; parent; parent = parent.parentElement) parents.unshift(parent);
  const background = parents.reduce((back, parent) => {
    const color = rgba(getComputedStyle(parent).backgroundColor);
    return back.map((value, index) => color[index] * color[3] + value * (1 - color[3]));
  }, [1, 1, 1]);
  const ring = rgba(style.outlineColor);
  const rect = element.getBoundingClientRect();
  const center = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
  const controls = Array.from(document.querySelectorAll('a[href],button,input,select,summary'));
  return {
    index: controls.indexOf(element), tag: element.tagName, label: (element.textContent || element.getAttribute('aria-label') || element.name || '').trim().slice(0, 90),
    focus_visible: element.matches(':focus-visible'), outline_width: parseFloat(style.outlineWidth), outline_style: style.outlineStyle,
    ring: ring.slice(0, 3).map((value, index) => value * ring[3] + background[index] * (1 - ring[3])), background,
    rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }, viewport: { width: innerWidth, height: innerHeight }, scroll: { x: scrollX, y: scrollY },
    center_hit: center ? { tag: center.tagName, id: center.id, class: center.className } : null,
    unobscured: element === center || element.contains(center), skip_link: element.classList.contains('skip-link')
  };
}

// A Tab key can begin a native smooth scroll. Observe its completion without scrolling or
// changing focus ourselves; a stationary, covered control must still fail the same hit test.
async function settledFocus(page) {
  const before = await page.evaluate(focusSnapshot);
  const motion = await page.evaluate(async () => {
    const started = performance.now();
    const samples = [];
    let stableFrames = 0;
    let previous;
    while (performance.now() - started < 2500 && stableFrames < 3) {
      await new Promise(requestAnimationFrame);
      const rect = document.activeElement.getBoundingClientRect();
      const sample = { ms: Math.round(performance.now() - started), x: rect.x, y: rect.y, scroll_x: scrollX, scroll_y: scrollY };
      const unchanged = previous && ['x', 'y', 'scroll_x', 'scroll_y'].every(key => Math.abs(sample[key] - previous[key]) < 0.1);
      stableFrames = unchanged ? stableFrames + 1 : 0;
      samples.push(sample);
      previous = sample;
    }
    return { stable_frames: stableFrames, elapsed_ms: Math.round(performance.now() - started), samples };
  });
  const after = await page.evaluate(focusSnapshot);
  after.before_settle = before;
  after.motion = motion;
  assert.ok(motion.stable_frames >= 3, 'Native focus scrolling settles within the bounded wait');
  assert.equal(after.index, before.index, 'Waiting does not change focus');
  return after;
}

async function keyboardEvidence(page, name) {
  const expected = await page.locator('a[href],button,input,select,summary').evaluateAll(elements => elements.map((element, index) => ({ element, index })).filter(({ element }) => !element.disabled && element.type !== 'radio' && element.getClientRects().length).map(({ index }) => index));
  const seen = new Set();
  const focus = [];
  for (let step = 0; step < 50; step++) {
    await page.keyboard.press('Tab');
    const snapshot = await settledFocus(page);
    if (snapshot.index < 0) continue;
    if (seen.has(snapshot.index)) break;
    seen.add(snapshot.index);
    snapshot.contrast = contrast(snapshot.ring, snapshot.background);
    focus.push(snapshot);
  }
  write(name + '-keyboard', focus);
  assert.ok(focus[0]?.skip_link, 'First keyboard stop is the skip link');
  assert.ok(expected.every(index => seen.has(index)), 'Every enabled non-radio control is reachable by Tab');
  for (const item of focus) {
    assert.ok(item.focus_visible && item.outline_width >= 2 && item.outline_style !== 'none', 'Visible keyboard focus: ' + item.label);
    assert.ok(item.contrast >= 3, 'Focus ring contrast is at least 3:1: ' + item.label + ' = ' + item.contrast);
    assert.ok(item.unobscured, 'Focused control is not obscured: ' + item.label);
  }
  return { tab_stops: focus.length, minimum_focus_contrast: Math.min(...focus.map(item => item.contrast)) };
}

async function pageCheck(stage, theme, width) {
  const name = stage + '-' + theme + '-' + width;
  return withPage({ width }, async ({ page, cdp }) => {
    await load(page, stage, theme);
    const axeResult = await audit(page, name);
    const devtools = await devtoolsEvidence(cdp, name);
    const layout = await layoutEvidence(page);
    write(name + '-layout', layout);
    assert.deepEqual(axeResult.violations, [], JSON.stringify(axeResult.violations));
    assert.equal(devtools.main_landmarks, 1);
    assert.equal(devtools.headings.filter(heading => heading.level === 1).length, 1, 'One visible page title is exposed to assistive technology');
    assert.deepEqual(devtools.unnamed_controls, []);
    assert.ok(layout.scroll_width <= layout.viewport + 1, 'No horizontal page overflow');
    assert.deepEqual(layout.undersized, [], 'Targets meet 24px minimum');
    // Reset focus with a real navigation; theme persists through the application's own storage.
    await load(page, stage, theme);
    const keyboard = await keyboardEvidence(page, name);
    return { axe: axeResult, devtools, layout: { viewport: layout.viewport, scroll_width: layout.scroll_width, targets: layout.targets.length }, keyboard };
  });
}

async function runningCheck(theme) {
  return withPage({}, async ({ page, cdp, releaseScan }) => {
    await load(page, 'step2', theme);
    const group = page.locator('[data-scan-group]').first();
    await group.locator('[data-scan-run]').click();
    await page.locator('[data-scan-group][aria-busy="true"]').waitFor();
    try {
      assert.equal(await group.locator('[data-scan-status]').innerText(), 'Checking');
      const axeResult = await audit(page, 'running-' + theme);
      const devtools = await devtoolsEvidence(cdp, 'running-' + theme);
      const state = await group.locator('[data-scan-status]').evaluate(element => ({ color: getComputedStyle(element).color, running_token: getComputedStyle(element).getPropertyValue('--color-running').trim(), label: element.textContent.trim() }));
      assert.ok(state.running_token, 'Running state has an explicit orange semantic token');
      const tokenColor = await group.locator('[data-scan-status]').evaluate(element => {
        const probe = document.createElement('span'); probe.style.color = 'var(--color-running)'; element.appendChild(probe);
        const value = getComputedStyle(probe).color; probe.remove(); return value;
      });
      assert.equal(state.color, tokenColor, 'Actual checking label consumes running color');
      state.rendered = await renderedColor(page, '[data-scan-group] [data-scan-status]');
      state.hue = hue(state.rendered.rgb);
      assert.ok(state.hue >= 15 && state.hue <= 45, 'Checking is visibly orange: ' + state.hue);
      assert.deepEqual(axeResult.violations, []);
      await page.screenshot({ path: path.join(out, 'sample-scan-running-' + theme + '.png'), fullPage: true });
      write('running-' + theme + '-state', state);
      return { axe: axeResult, devtools, state };
    } finally {
      releaseScan();
      await group.locator('[data-scan-status]').filter({ hasText: 'Response received' }).waitFor();
      assert.equal(await group.getAttribute('aria-busy'), 'false');
    }
  });
}

// axe-core issue 3978: in forced colors it mixes authored -webkit-text-fill-color
// with a forced background. Keep that raw audit, but gate contrast on the browser's
// used `color` and ancestor backgrounds. This path has its own failing canary.
async function forcedColorEvidence(page, name) {
  const evidence = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 1;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    const rgba = color => {
      context.clearRect(0, 0, 1, 1);
      context.fillStyle = color;
      context.fillRect(0, 0, 1, 1);
      return Array.from(context.getImageData(0, 0, 1, 1).data, value => value / 255);
    };
    const records = [];
    const collect = (element, text, rect) => {
      const style = getComputedStyle(element);
      if (!rect.width || !rect.height || style.visibility !== 'visible') return;
      const ancestry = [];
      for (let parent = element; parent; parent = parent.parentElement) ancestry.unshift(parent);
      const backgrounds = ancestry.map(parent => getComputedStyle(parent));
      const unsupported = backgrounds.filter(item => item.backgroundImage !== 'none' || Number(item.opacity) !== 1).map(item => ({ background_image: item.backgroundImage, opacity: item.opacity }));
      const background = backgrounds.reduce((back, item) => {
        const color = rgba(item.backgroundColor);
        return back.map((value, index) => color[index] * color[3] + value * (1 - color[3]));
      }, [1, 1, 1]);
      const color = rgba(style.color);
      const foreground = background.map((value, index) => color[index] * color[3] + value * (1 - color[3]));
      const large = parseFloat(style.fontSize) >= 24 || parseFloat(style.fontSize) >= 18.6667 && Number(style.fontWeight) >= 700;
      records.push({ text: text.trim().slice(0, 120), id: element.id, tag: element.tagName, color: style.color, webkit_text_fill_color: style.webkitTextFillColor, forced_color_adjust: style.forcedColorAdjust, foreground, background, threshold: large ? 3 : 4.5, unsupported });
    };
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const element = node.parentElement;
      if (!node.textContent.trim() || !element || element.closest('script,style,noscript,option,[aria-hidden="true"],:disabled,[aria-disabled="true"]')) continue;
      const range = document.createRange(); range.selectNodeContents(node);
      collect(element, node.textContent, range.getBoundingClientRect());
    }
    for (const element of document.querySelectorAll('select:not(:disabled)')) {
      collect(element, element.selectedOptions[0]?.textContent || element.value, element.getBoundingClientRect());
    }
    return { body_color: getComputedStyle(document.body).color, forced_colors: matchMedia('(forced-colors: active)').matches, records };
  });
  evidence.records.forEach(item => { item.contrast = contrast(item.foreground, item.background); });
  evidence.failures = evidence.records.filter(item => item.contrast < item.threshold || item.unsupported.length);
  evidence.minimum_contrast = Math.min(...evidence.records.map(item => item.contrast));
  write(name + '-used-color-contrast', evidence);
  return evidence;
}

async function mediaCheck(stage) {
  return withPage({ width: 320 }, async ({ page, cdp }) => {
    await load(page, stage, 'dark');
    await page.emulateMedia({ forcedColors: 'active', reducedMotion: 'reduce' });
    const media = await page.evaluate(() => ({ forced_colors: matchMedia('(forced-colors: active)').matches, reduced_motion: matchMedia('(prefers-reduced-motion: reduce)').matches, scroll_behavior: getComputedStyle(document.documentElement).scrollBehavior }));
    const axeResult = await audit(page, stage + '-forced-colors');
    const devtools = await devtoolsEvidence(cdp, stage + '-forced-colors');
    const layout = await layoutEvidence(page);
    const usedColors = await forcedColorEvidence(page, stage + '-forced-colors');
    await page.screenshot({ path: path.join(out, 'sample-' + stage + '-forced-colors.png'), fullPage: true });
    write(stage + '-forced-colors-media', { media, layout, used_color_records: usedColors.records.length, minimum_used_color_contrast: usedColors.minimum_contrast });
    assert.ok(media.forced_colors && media.reduced_motion);
    assert.equal(media.scroll_behavior, 'auto');
    assert.deepEqual(axeResult.violations.filter(item => item.id !== 'color-contrast'), [], 'All non-contrast axe rules remain enforced in forced colors');
    assert.ok(usedColors.forced_colors && usedColors.records.length > 0);
    assert.equal(usedColors.body_color, devtools.body_color, 'DOM used color agrees with Chrome DevTools');
    assert.deepEqual(usedColors.failures, [], 'Forced-color text meets unchanged WCAG contrast thresholds using browser-used colors');
    assert.ok(layout.scroll_width <= layout.viewport + 1);
    return { media, axe: axeResult, devtools, used_color_contrast: { records: usedColors.records.length, minimum: usedColors.minimum_contrast }, contrast_note: 'Raw axe contrast results retained as diagnostics for upstream issue 3978. Browser-used-color checks supply this gate.' };
  });
}

async function focusCalibrationCheck() {
  return withPage({}, async ({ page }) => {
    const results = {};
    for (const state of ['scroll', 'obscured']) {
      await page.goto(origin + '/focus-' + state + '-calibration.html');
      await page.keyboard.press('Tab');
      results[state] = await settledFocus(page);
      write('focus-' + state + '-calibration', results[state]);
    }
    assert.ok(results.scroll.scroll.y > 0 && results.scroll.unobscured, 'Native Tab scroll brings the below-fold target into view');
    assert.equal(results.obscured.unobscured, false, 'A real fixed overlay remains an obstruction after scrolling settles');
    return results;
  });
}

async function forcedColorCalibrationCheck() {
  return withPage({}, async ({ page, cdp }) => {
    await page.goto(origin + '/forced-color-calibration.html');
    await page.emulateMedia({ forcedColors: 'active' });
    const rawAxe = await audit(page, 'forced-color-calibration');
    const devtools = await devtoolsEvidence(cdp, 'forced-color-calibration');
    const usedColors = await forcedColorEvidence(page, 'forced-color-calibration');
    assert.equal(usedColors.body_color, devtools.body_color);
    assert.ok(usedColors.records.find(item => item.id === 'forced').contrast >= 4.5, 'Browser-forced text is correctly measured as readable');
    assert.ok(usedColors.failures.some(item => item.id === 'unforced'), 'Low-contrast forced-color-adjust:none canary must fail');
    assert.equal(usedColors.failures.length, 1);
    return { raw_axe: rawAxe, devtools, detected_expected_failure: usedColors.failures };
  });
}

async function printCheck() {
  return withPage({}, async ({ page, cdp }) => {
    await load(page, 'step5', 'dark');
    const before = await page.locator('.report-item').allTextContents();
    await page.emulateMedia({ media: 'print' });
    assert.equal(await page.locator('[data-print-report]').isVisible(), false);
    assert.deepEqual(await page.locator('.report-item').allTextContents(), before, 'Print retains every finding and recommendation');
    assert.equal(await page.locator('.report-item:visible').count(), before.length);
    const axeResult = await audit(page, 'report-print');
    const devtools = await devtoolsEvidence(cdp, 'report-print');
    assert.deepEqual(axeResult.violations, []);
    assert.equal(devtools.main_landmarks, 1);
    assert.ok(devtools.headings.some(heading => heading.level === 1 && /assessment/i.test(heading.text)), 'Printed report exposes a meaningful level-one title');
    return { retained_findings: before.length, axe: axeResult, devtools, export: 'Existing browser packet writes sample-report.pdf with tagged:true and outline:true; native user print behavior may differ.' };
  });
}

async function statusColorsCheck() {
  return withPage({}, async ({ page }) => {
    await load(page, 'step4', 'dark');
    const colors = {};
    for (const [name, selector] of [['problem', '.status-bad'], ['warning', '.status-partial'], ['good', '.summary-item[data-status="good"] .summary-value']]) {
      colors[name] = await renderedColor(page, selector);
      colors[name].hue = hue(colors[name].rgb);
    }
    write('semantic-status-colors', colors);
    assert.ok(colors.problem.hue <= 20 || colors.problem.hue >= 345, 'Problems are visibly red');
    assert.ok(colors.warning.hue >= 35 && colors.warning.hue <= 80, 'Warnings are visibly yellow');
    assert.ok(colors.good.hue >= 90 && colors.good.hue <= 170, 'Good results are visibly green');
    assert.match(colors.problem.label, /not met/i);
    assert.match(colors.warning.label, /partly|not sure/i);
    assert.match(await page.locator('.summary-item[data-status="good"]').innerText(), /met.*self.report/i);
    return colors;
  });
}

async function keyboardActivationCheck() {
  return withPage({}, async ({ page }) => {
    await load(page, 'step1', 'dark');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    assert.equal(await page.locator('[data-theme-toggle]').evaluate(element => element === document.activeElement), true);
    await page.keyboard.press('Space');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'light', 'Theme works with Space');
    await page.keyboard.press('Space');
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'dark');
    await load(page, 'step3-saved', 'dark');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    await page.keyboard.press('Tab');
    assert.equal(await page.locator('input:focus').getAttribute('value'), '1', 'Saved radio is in the tab sequence');
    await page.keyboard.press('ArrowRight');
    assert.equal(await page.locator('input:checked').getAttribute('value'), '2', 'Arrow key changes radio choice');
    await page.keyboard.press('Tab');
    assert.equal(await page.locator('summary').evaluate(element => element === document.activeElement), true);
    await page.keyboard.press('Space');
    assert.equal(await page.locator('details').getAttribute('open'), '', 'Question help works with Space');
    return { theme_space: true, radio_arrow: true, help_space: true };
  });
}

function finish() {
  report.finished = new Date().toISOString();
  report.harness_sha256 = crypto.createHash('sha256').update(fs.readFileSync(__filename)).digest('hex');
  report.summary = { passed: report.checks.filter(item => item.status === 'pass').length, failed: report.checks.filter(item => item.status === 'fail').length, blocked_requests: report.traffic.filter(item => item.kind === 'blocked').length, real_network_requests: 0 };
  fs.writeFileSync(path.join(out, 'accessibility-results.json'), JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report.summary));
}

async function main() {
  assert.equal(contrast([0, 0, 0], [1, 1, 1]), 21);
  assert.equal(contrast([0.5, 0.5, 0.5], [0.5, 0.5, 0.5]), 1);
  const executablePath = args.browser || process.env.SAFEGUARD_TEST_BROWSER;
  browser = await chromium.launch({ ...(executablePath ? { executablePath } : {}), headless: true, args: ['--disable-background-networking', '--disable-component-update', '--no-first-run'] });
  report.chromium_version = browser.version();
  await check('known negative fixture proves the audit detects low contrast and unnamed buttons', () => withPage({}, async ({ page }) => {
    await page.goto(origin + '/audit-calibration.html');
    const result = await audit(page, 'known-negative');
    const ids = result.violations.map(item => item.id);
    assert.ok(ids.includes('color-contrast'), 'Low-contrast canary must be detected');
    assert.ok(ids.includes('button-name'), 'Unnamed-button canary must be detected');
    return { detected_expected_violations: ids };
  }));
  await check('focus measurement waits for native scrolling and still detects a real overlay', focusCalibrationCheck);
  await check('forced-color measurement detects an unreadable opt-out canary', forcedColorCalibrationCheck);
  for (const theme of ['dark', 'light']) {
    for (const width of [1440, 320]) {
      for (let stage = 1; stage <= 5; stage++) await check(`stage ${stage}, ${theme}, ${width}px: axe, DevTools, targets, reflow and keyboard`, () => pageCheck('step' + stage, theme, width));
    }
    await check('running scan remains named, orange and readable: ' + theme, () => runningCheck(theme));
  }
  for (const stage of ['step1', 'step3', 'step5']) await check(stage + ': forced colors and reduced motion', () => mediaCheck(stage));
  await check('semantic status colors match visible labels', statusColorsCheck);
  await check('native controls operate with Space and arrow keys', keyboardActivationCheck);
  await check('print view retains readable, structured findings', printCheck);
  await browser.close();
  finish();
  process.exitCode = report.summary.failed || report.summary.blocked_requests ? 1 : 0;
}

main().catch(async error => {
  report.infrastructure_error = error.stack;
  console.error(error.stack);
  if (browser) await browser.close();
  finish();
  process.exitCode = 2;
});
