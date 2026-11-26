"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const frontendRequire = createRequire(path.resolve(__dirname, "../frontend_checks/package.json"));
const { chromium } = frontendRequire("playwright");

const [origin, otherOrigin, reportPath] = process.argv.slice(2);
if (!origin || !otherOrigin || !reportPath) {
  throw new Error("Usage: node proxy_checks/browser_policy.cjs PROXY_ORIGIN LOCAL_OTHER_ORIGIN REPORT_PATH");
}

const evidence = { status: "running", scope: "real Chromium through real NGINX; rendered UI and synthetic local routes", checks: [] };
const deadline = setTimeout(() => {
  evidence.status = "failed";
  evidence.error = "Browser policy verification exceeded 90 seconds";
  fs.writeFileSync(reportPath, JSON.stringify(evidence, null, 2) + "\n");
  process.exit(1);
}, 90000);

async function main() {
  let browser;
  try {
    browser = await chromium.launch({ headless: true });
    evidence.chromium_version = browser.version();
    evidence.playwright_version = frontendRequire("playwright/package.json").version;
    const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const unexpectedNetwork = [];
    await context.route("**/*", route => {
      const target = new URL(route.request().url());
      if ([origin, otherOrigin].includes(target.origin)) return route.continue();
      unexpectedNetwork.push(target.href);
      return route.abort();
    });
    const violations = [];
    const errors = [];
    const blockedPolicyRequests = [];
    const scriptOrFormRequests = [];
    // Keep live evidence references so a failed assertion still records events.
    evidence.observed_policy_violations = violations;
    evidence.blocked_requests = blockedPolicyRequests;
    evidence.negative_request_events = scriptOrFormRequests;
    await context.exposeBinding("recordPolicyViolation", (_source, record) => violations.push(record));
    await context.addInitScript(() => {
      document.addEventListener("securitypolicyviolation", event => {
        window.recordPolicyViolation({
          document: location.pathname,
          directive: event.effectiveDirective,
          blocked: event.blockedURI,
        });
      });
    });
    context.on("request", request => {
      if (/\/_proxy-checks\/external(?:\.js|-submit)$/.test(new URL(request.url()).pathname)) {
        scriptOrFormRequests.push(request.url());
      }
    });
    const page = await context.newPage();
    page.setDefaultTimeout(7000);
    page.on("pageerror", error => errors.push(error.message));
    page.on("requestfailed", request => blockedPolicyRequests.push({ url: request.url(), failure: request.failure()?.errorText }));

    const first = await page.goto(origin + "/");
    assert.equal(first.status(), 200);
    assert.match(first.headers()["content-security-policy"], /frame-ancestors 'none'/);
    await page.locator('[data-theme-toggle]').first().click();
    assert.equal(await page.locator("html").getAttribute("data-theme"), "light");
    await page.selectOption("#category_select", { index: 1 });
    await Promise.all([page.waitForURL(origin + "/scan"), page.click("#start-btn")]);
    evidence.checks.push("Start form POST and theme work under enforced CSP");

    const scan = page.locator("[data-scan-group]").first();
    const scanReply = page.waitForResponse(response => new URL(response.url()).pathname === "/firewallantivirus");
    await scan.locator("[data-scan-run]").click();
    assert.equal((await scanReply).status(), 200);
    await page.waitForFunction(() => document.querySelector("[data-scan-status]").textContent === "Response received");
    assert.match(await scan.locator("[data-scan-output]").innerText(), /SYNTHETIC RESPONSE/);
    await Promise.all([page.waitForURL(origin + "/section/0"), page.getByRole("link", { name: /Continue to questions/ }).click()]);
    evidence.checks.push("Scan fetch and protected /start link work through the proxy");

    const requestsBefore = await context.request.get(origin + "/_proxy-checks/submissions").then(response => response.json());
    await page.locator('button[value="next"]').click();
    assert.equal(await page.locator('input[type="radio"]').first().evaluate(input => input.validity.valueMissing), true);
    const requestsAfter = await context.request.get(origin + "/_proxy-checks/submissions").then(response => response.json());
    assert.equal(requestsAfter.length, requestsBefore.length, "Invalid native form reached the mock upstream");
    assert.equal(new URL(page.url()).pathname, "/section/0");
    await Promise.all([page.waitForURL(origin + "/save"), page.locator('button[value="save"]').click()]);
    evidence.checks.push("Native required validation and Save POST→GET redirect work");

    await page.goto(origin + "/section/0");
    for (let step = 0; step < 4; step += 1) {
      assert.equal(new URL(page.url()).pathname, `/section/${step}`);
      await page.locator('input[type="radio"][value="2"]').check();
      const action = step === 3 ? "submit" : "next";
      const next = step === 3 ? "/results" : `/section/${step + 1}`;
      await Promise.all([page.waitForURL(origin + next), page.locator(`button[value="${action}"]`).click()]);
    }
    await page.getByRole("heading", { name: "Questionnaire summary" }).waitFor();
    await Promise.all([page.waitForURL(origin + "/report"), page.getByRole("link", { name: "Continue to report" }).click()]);
    await page.locator(".report-document").waitFor();
    const stylesheetState = await page.evaluate(() => ({
      loaded: Array.from(document.styleSheets, sheet => sheet.href),
      background: getComputedStyle(document.body).backgroundColor,
    }));
    assert.ok(stylesheetState.loaded.some(url => url?.endsWith("/static/css/main.css")));
    assert.ok(stylesheetState.loaded.some(url => url?.endsWith("/static/css/report.css")));
    assert.notEqual(stylesheetState.background, "rgba(0, 0, 0, 0)");
    await page.evaluate(() => {
      window.policyPrintRequests = 0;
      window.print = () => { window.policyPrintRequests += 1; };
    });
    await page.locator("[data-print-report]").click();
    assert.equal(await page.evaluate(() => window.policyPrintRequests), 1);
    assert.deepEqual(violations, [], "Unexpected CSP violations in the real frontend flow");
    assert.deepEqual(errors, [], "Unexpected frontend JavaScript error");
    evidence.checks.push("Four native questions reach Results and Report; real CSS and print-button intent work without CSP violations");
    evidence.compatibility_violations = [...violations];

    evidence.expected_negative_violations = violations;
    await page.goto(origin + "/_proxy-checks/negative");
    await page.waitForFunction(() => typeof window.externalPolicyProbeExecuted === "undefined");
    // CSP must prevent this navigation; wait for its violation below, not a load.
    await page.locator("#external-form button").click({ noWaitAfter: true });
    await page.waitForFunction(() => document.querySelector("#external-form") !== null);
    const violationDeadline = Date.now() + 3000;
    while (!violations.some(record => record.directive === "form-action") && Date.now() < violationDeadline) {
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.ok(violations.some(record => record.directive === "script-src-elem" || record.directive === "script-src"));
    assert.ok(violations.some(record => record.directive === "form-action"));
    assert.equal(new URL(page.url()).pathname, "/_proxy-checks/negative");
    assert.equal(await page.evaluate(() => window.externalPolicyProbeExecuted), undefined);
    const probeHits = await context.request.get(origin + "/_proxy-checks/probe-hits").then(response => response.json());
    assert.deepEqual(probeHits, { script: 0, form: 0 }, "A CSP-blocked target reached the disposable upstream");
    evidence.checks.push("Controlled other-origin script and form target blocked by browser CSP");

    const framePage = await context.newPage();
    const frameFailures = [];
    evidence.frame_block_evidence = frameFailures;
    framePage.on("console", message => {
      if (message.type() === "error" && /frame-ancestors|X-Frame-Options|refused to (?:frame|display|load)/i.test(message.text())) {
        frameFailures.push(message.text());
      }
    });
    await framePage.goto(otherOrigin + "/_proxy-checks/frame-parent");
    const frameDeadline = Date.now() + 5000;
    while (!frameFailures.length && Date.now() < frameDeadline) {
      await new Promise(resolve => setTimeout(resolve, 20));
    }
    assert.ok(frameFailures.length, "Chromium did not report blocking protected-page framing");
    for (const frame of framePage.frames().filter(frame => frame !== framePage.mainFrame())) {
      assert.equal(await frame.locator(".report-document").count(), 0, "Protected report rendered inside a foreign frame");
    }
    evidence.checks.push("Controlled foreign-origin iframe cannot render the protected report");
    assert.deepEqual(unexpectedNetwork, [], "Attempted network access outside the two disposable local origins");
    evidence.expected_negative_violations = violations;
    evidence.frame_block_evidence = frameFailures;
    evidence.blocked_requests = blockedPolicyRequests;
    evidence.negative_request_events = scriptOrFormRequests;
    evidence.status = "passed";
  } catch (error) {
    evidence.status = "failed";
    evidence.error = error.stack || String(error);
    process.exitCode = 1;
  } finally {
    if (browser) await browser.close();
    clearTimeout(deadline);
    fs.mkdirSync(path.dirname(reportPath), { recursive: true });
    fs.writeFileSync(reportPath, JSON.stringify(evidence, null, 2) + "\n");
    console.log(JSON.stringify({ status: evidence.status, checks: evidence.checks, error: evidence.error }));
  }
}

main();
