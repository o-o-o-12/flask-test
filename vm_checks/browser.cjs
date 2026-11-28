"use strict";

// Positive user journeys against the real local Flask server; no route stubs.
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const { chromium } = require(path.join(process.cwd(), "frontend_checks/node_modules/playwright"));

const base = new URL(process.env.VM_BASE_URL || "http://127.0.0.1:5123").origin;
assert.equal(new URL(base).hostname, "127.0.0.1", "VM probe only runs against its disposable loopback server");
const appDir = process.env.VM_APP_DIR || "flask-test";
const nested = appDir === "flask-test-main/flask-test";
const out = path.resolve(process.env.VM_EVIDENCE_DIR || "vm-evidence");
const password = "VmFixturePassword42!"; // Disposable fixture only.
const report = {
  app_directory: appDir,
  base_url: base,
  started_utc: new Date().toISOString(),
  scope: "Actual Chromium UI, HTTP, native scan responses, and a real disposable MySQL fixture. No interception or mocked app implementation.",
  stages: [], page_errors: [], console_errors: [], http_errors: [], scans: [],
};
fs.mkdirSync(out, { recursive: true });
let browser, page;

const slug = text => text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
async function stage(name, expected, action) {
  const item = { name, expected, started_utc: new Date().toISOString() };
  try {
    item.observed = await action();
    item.passed = true;
  } catch (error) {
    item.passed = false;
    item.error = String(error.stack || error);
    if (page) {
      item.url = page.url();
      item.page_text = await page.locator("body").innerText({ timeout: 2000 }).catch(() => "unavailable");
      item.screenshot = `${slug(name)}-failure.png`;
      await page.screenshot({ path: path.join(out, item.screenshot), fullPage: true, timeout: 5000 }).catch(() => {});
    }
  }
  report.stages.push(item);
  console.log(`${item.passed ? "PASS" : "FAIL"} ${name}${item.error ? ": " + item.error.split("\n")[0] : ""}`);
  return item.passed;
}

function blocked(name, dependency) {
  report.stages.push({ name, passed: false, blocked_by: dependency });
  console.log(`BLOCKED ${name}: ${dependency}`);
}

async function begin() {
  const response = await page.goto(base + "/", { waitUntil: "domcontentloaded" });
  assert.equal(response.status(), 200, "Start page must return HTTP 200");
  await page.locator("#category_select").selectOption({ label: "VM fixture standard" });
  await page.locator("#start-btn").click();
  await page.waitForURL(url => url.pathname === "/scan", { timeout: 8000 });
  assert.equal(await page.locator("[data-scan-group]").count(), 3);
}

async function questions() {
  await page.getByRole("link", { name: /Continue to questions/ }).click();
  await page.waitForURL(url => url.pathname === "/section/0", { timeout: 8000 });
}

async function commitAnswer(buttonName) {
  await page.getByRole("button", { name: buttonName }).click();
  if (nested) {
    await page.locator("#pw-dialog").waitFor({ state: "visible", timeout: 5000 });
    await page.locator("#pw").fill(password);
    await page.locator("#pw-confirm").fill(password);
    await page.locator("#save-pw-btn").click();
  }
}

async function verifyResults() {
  await page.waitForURL(url => url.pathname === "/results", { timeout: 8000 });
  const counts = await page.locator(".summary-grid .summary-value").allTextContents();
  assert.deepEqual(counts.map(s => s.trim()), ["1", "2", "1", "0"]);
  return { url: page.url(), counts: counts.map(s => s.trim()) };
}

async function scan(index) {
  const group = page.locator("[data-scan-group]").nth(index);
  const run = group.locator("[data-scan-run]");
  const endpoint = await run.getAttribute("data-url");
  const evidence = { endpoint, request_sent: false, response: null };
  report.scans.push(evidence);
  let capture;
  const onRequest = request => {
    if (new URL(request.url()).origin === base && new URL(request.url()).pathname === endpoint) evidence.request_sent = true;
  };
  const onResponse = response => {
    if (new URL(response.url()).origin === base && new URL(response.url()).pathname === endpoint) {
      capture = response.text().then(body => {
        evidence.response = { status: response.status(), body: body.slice(0, 16000) };
      }).catch(error => { evidence.response = { status: response.status(), body_error: String(error) }; });
    }
  };
  page.on("request", onRequest);
  page.on("response", onResponse);
  try {
    await run.click();
    // A click with no request or visual transition is reported as an unbound UI,
    // rather than silently invoking the endpoint outside the user's workflow.
    await page.waitForFunction(({ index }) => {
      const group = document.querySelectorAll("[data-scan-group]")[index];
      return group.querySelector("[data-scan-output]").textContent !== "This group has not been checked.";
    }, { index }, { timeout: 4000 });
    await page.waitForFunction(({ index }) => {
      const group = document.querySelectorAll("[data-scan-group]")[index];
      return group.getAttribute("aria-busy") === "false";
    }, { index }, { timeout: 30000 });
    if (capture) await capture;
    evidence.ui_status = await group.locator("[data-scan-status]").innerText();
    evidence.ui_output = await group.locator("[data-scan-output]").innerText();
    assert.equal(evidence.request_sent, true, "Click must call the real scan endpoint");
    assert.ok(evidence.response, "The real scan request must return a response");
    assert.equal(evidence.response.status, 200, "Native scan endpoint must return HTTP 200");
    assert.equal(evidence.ui_status, "Response received", "UI must show a usable native response");
    return evidence;
  } finally {
    if (capture) await capture;
    evidence.ui_status ||= await group.locator("[data-scan-status]").innerText().catch(() => "unavailable");
    evidence.ui_output ||= await group.locator("[data-scan-output]").innerText().catch(() => "unavailable");
    page.off("request", onRequest);
    page.off("response", onResponse);
  }
}

async function viewCompleted() {
  await page.goto(base + "/", { waitUntil: "domcontentloaded" });
  const select = page.locator("#category_select3");
  const options = await select.locator("option").evaluateAll(elements => elements.filter(e => !e.disabled && e.value).map(e => ({ value: e.value, label: e.textContent })));
  assert.ok(options.length, "Completed assessment must be offered");
  assert.equal(await select.isEnabled(), true, "Completed selector must work when there are no incomplete saves");
  await select.selectOption(options[0].value);
  await page.locator("#view-btn").click();
  await page.locator("#password2").fill(password);
  await page.locator("#category-form3 button[name=action][value=view]").filter({ visible: true }).click();
  await page.waitForURL(url => url.pathname === "/results", { timeout: 8000 });
  return { completed_id: options[0].value, url: page.url() };
}

async function main() {
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  page = await context.newPage();
  page.setDefaultTimeout(8000);
  page.setDefaultNavigationTimeout(10000);
  page.on("pageerror", error => report.page_errors.push({ url: page.url(), message: String(error) }));
  page.on("console", message => { if (message.type() === "error") report.console_errors.push({ url: page.url(), message: message.text() }); });
  page.on("response", response => { if (response.status() >= 400) report.http_errors.push({ url: response.url(), status: response.status() }); });
  report.chromium = browser.version();

  const started = await stage("Start assessment", "Start page and chosen standard reach Scan over HTTP", async () => { await begin(); return { url: page.url() }; });
  if (started) {
    for (let i = 0; i < 3; i++) await stage(["Protection scan", "Updates scan", "Access scan"][i], "Actual button calls native Windows endpoint and displays a usable response", () => scan(i));
  } else for (const name of ["Protection scan", "Updates scan", "Access scan"]) blocked(name, "Start assessment");

  const completed = await stage("Questionnaire submission", "Four selected answers reach results with counts 1,2,1,0", async () => {
    // This path remains independently testable even after a failed scan.
    if (new URL(page.url()).pathname !== "/scan") await begin();
    await questions();
    const answers = ["-2", "0", "1", "2"];
    for (let i = 0; i < answers.length; i++) {
      await page.locator(`input[type=radio][name="${101 + i}"][value="${answers[i]}"]`).check();
      if (i < 3) {
        await page.getByRole("button", { name: /Next question/ }).click();
        await page.waitForURL(url => url.pathname === `/section/${i + 1}`);
      } else await commitAnswer(/Review results/);
    }
    return verifyResults();
  });
  if (completed) {
    const reportLoaded = await stage("Report content", "Report contains the chosen standard and each of the four recorded questions", async () => {
      await page.getByRole("link", { name: "Continue to report" }).click();
      await page.waitForURL(url => url.pathname === "/report");
      const text = await page.locator(".report-document").innerText();
      assert.ok(text.includes("VM fixture standard"));
      for (let id = 101; id <= 104; id++) assert.ok(text.includes(`VM question ${id}`), `Missing question ${id}`);
      await page.screenshot({ path: path.join(out, "report.png"), fullPage: true });
      return { url: page.url(), question_ids: [101, 102, 103, 104] };
    });
    if (reportLoaded) {
      await stage("Print button", "Real print button fires the browser beforeprint event", async () => {
        await page.evaluate(() => { window.__vmPrintEvents = 0; window.addEventListener("beforeprint", () => { window.__vmPrintEvents++; }); });
        await page.locator("[data-print-report]").click();
        await page.waitForFunction(() => window.__vmPrintEvents > 0, null, { timeout: 2000 });
        return { beforeprint_events: await page.evaluate(() => window.__vmPrintEvents) };
      });
      await stage("PDF rendering", "Actual Chromium produces a nonempty PDF of the real report", async () => {
        const filename = path.join(out, "report.pdf");
        await page.pdf({ path: filename, format: "A4", printBackground: true });
        const bytes = fs.readFileSync(filename);
        assert.equal(bytes.subarray(0, 5).toString(), "%PDF-");
        assert.ok(bytes.length > 1000);
        return { file: "report.pdf", bytes: bytes.length, scope: "Chromium print rendering; no physical printer or OS Save dialog tested" };
      });
    } else {
      blocked("Print button", "Report content");
      blocked("PDF rendering", "Report content");
    }
    if (nested) await stage("View completed assessment", "Completed result can be selected and viewed using the correct fixture password", viewCompleted);
  } else {
    for (const name of ["Report content", "Print button", "PDF rendering"]) blocked(name, "Questionnaire submission");
    if (nested) blocked("View completed assessment", "Questionnaire submission");
  }

  const saved = await stage("Save incomplete assessment", "First answer is saved and exit page appears", async () => {
    await begin();
    await questions();
    await page.locator('input[type=radio][name="101"][value="-2"]').check();
    await commitAnswer("Save and exit");
    await page.getByRole("heading", { name: "You can take it from here." }).waitFor();
    return { url: page.url() };
  });
  if (saved) await stage("Resume incomplete assessment", "Saved assessment reopens with its first answer restored", async () => {
    await page.getByRole("link", { name: "Return to Start" }).click();
    const select = page.locator("#category_select2");
    const values = await select.locator("option").evaluateAll(es => es.filter(e => !e.disabled && e.value).map(e => e.value));
    assert.ok(values.length, "Saved row must appear in the actual Start page");
    await select.selectOption(values.at(-1));
    await page.locator("#resume-btn").click();
    if (nested) {
      await page.locator("#password").fill(password);
      await page.locator("#password-section button[type=submit]").click();
    }
    await page.waitForURL(url => url.pathname === "/scan", { timeout: 8000 });
    await questions();
    assert.equal(await page.locator('input[type=radio][name="101"][value="-2"]').isChecked(), true);
    return { save_id: values.at(-1), restored_answer: "-2", url: page.url() };
  }); else blocked("Resume incomplete assessment", "Save incomplete assessment");

  await stage("Browser JavaScript runtime", "No unhandled application JavaScript errors during any positive journey", async () => {
    assert.equal(report.page_errors.length, 0, JSON.stringify(report.page_errors));
    return { unhandled_errors: 0 };
  });
}

main().catch(error => {
  report.fatal_error = String(error.stack || error);
  console.error(report.fatal_error);
}).finally(async () => {
  if (browser) await browser.close().catch(() => {});
  report.finished_utc = new Date().toISOString();
  report.passed = !report.fatal_error && report.stages.length > 0 && report.stages.every(stage => stage.passed);
  fs.writeFileSync(path.join(out, "browser-results.json"), JSON.stringify(report, null, 2) + "\n");
  process.exitCode = report.passed ? 0 : 1;
});
