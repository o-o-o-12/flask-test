#!/usr/bin/env node
'use strict';
// Four targeted mutants, only after a green exact-source baseline; never mutate the checkout.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const { execFileSync, spawnSync } = require('node:child_process');
const args = Object.fromEntries(process.argv.slice(2).map((x, i, a) => x.startsWith('--') ? [x.slice(2), a[i + 1]] : []).filter(x => x.length));
const repo = path.dirname(__dirname);
const out = path.resolve(args.out || path.join(os.tmpdir(), 'safeguard-frontend-checks/results'));
const baseline = JSON.parse(fs.readFileSync(path.join(out, 'checks.json')));
const metrics = JSON.parse(fs.readFileSync(path.join(out, 'metrics.json')));
const candidate = execFileSync('git', ['rev-parse', 'HEAD'], { cwd: repo, encoding: 'utf8' }).trim();
if (execFileSync('git', ['status', '--porcelain'], { cwd: repo, encoding: 'utf8' }).trim()) throw new Error('Mutation requires a clean committed candidate');
if (baseline.infrastructure_error || baseline.summary.failed || !baseline.summary.passed || !metrics.passed || baseline.candidate_sha !== candidate) throw new Error('A green exact-commit browser and metrics baseline is required');
const sourcePath = 'flask-test/static/js/script.js';
const source = fs.readFileSync(path.join(repo, sourcePath), 'utf8');
if (crypto.createHash('sha256').update(source).digest('hex') !== baseline.source_sha256) throw new Error('Source differs from measured baseline');
const mutants = [
  { id: 'preview-guard', from: 'if (document.body.dataset.preview === "true") {', to: 'if (false) {', check: 'preview controls produce zero fetches' },
  { id: 'same-origin', from: 'url.origin !== window.location.origin', to: 'false', check: 'missing and foreign scan URLs' },
  { id: 'html-result-validation', from: 'if (!isUsableResult(text)) {', to: 'if (false) {', check: 'HTML, traceback, empty and HTTP failure' },
  { id: 'timeout-cleanup', from: 'window.clearTimeout(timeout);', to: 'void timeout;', check: 'repeated scan interactions' }
];
console.log(JSON.stringify({ baseline_seconds: baseline.duration_seconds, mutants: mutants.length, conservative_eta_seconds: baseline.duration_seconds * mutants.length, budget_seconds: 240 }));
const output = path.join(out, 'mutations');
fs.mkdirSync(output, { recursive: true });
const archive = execFileSync('git', ['archive', '--format=tar', candidate], { cwd: repo, maxBuffer: 64 * 1024 * 1024 });
const rawCoverage = JSON.parse(fs.readFileSync(path.join(out, 'coverage-v8.json')));
const started = Date.now();
const results = [];
for (const mutant of mutants) {
  if (Date.now() - started > 240000) { results.push({ id: mutant.id, status: 'unverified-budget-stop' }); continue; }
  const offset = source.indexOf(mutant.from);
  if (offset < 0 || source.indexOf(mutant.from, offset + 1) >= 0) { results.push({ id: mutant.id, status: 'inconclusive-anchor-not-unique' }); continue; }
  const covered = rawCoverage.some(entry => {
    const ranges = entry.functions.flatMap(fn => fn.ranges).filter(range => range.startOffset <= offset && range.endOffset > offset).sort((a, b) => (a.endOffset - a.startOffset) - (b.endOffset - b.startOffset));
    return ranges[0]?.count > 0;
  });
  if (!covered) { results.push({ id: mutant.id, status: 'inconclusive-uncovered-target' }); continue; }
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'safeguard-mutant-'));
  const mutantOut = path.join(output, mutant.id);
  fs.mkdirSync(mutantOut, { recursive: true });
  try {
    execFileSync('tar', ['-x', '-C', scratch], { input: archive });
    fs.writeFileSync(path.join(scratch, sourcePath), source.replace(mutant.from, mutant.to));
    execFileSync(args.python || 'python', [path.join(__dirname, 'render_fixtures.py'), '--app', path.join(scratch, 'flask-test'), '--out', path.join(scratch, 'rendered')], { timeout: 20000 });
    const command = [path.join(__dirname, 'browser_checks.cjs'), '--rendered', path.join(scratch, 'rendered'), '--out', mutantOut, '--only', mutant.check, '--no-screenshots'];
    if (args.browser) command.push('--browser', args.browser);
    const run = spawnSync(process.execPath, command, { cwd: repo, encoding: 'utf8', timeout: Math.min(90000, Math.max(1, 240000 - (Date.now() - started))), maxBuffer: 2 * 1024 * 1024 });
    fs.writeFileSync(path.join(mutantOut, 'run.log'), (run.stdout || '') + (run.stderr || ''));
    const checkPath = path.join(mutantOut, 'checks.json');
    const child = fs.existsSync(checkPath) ? JSON.parse(fs.readFileSync(checkPath)) : null;
    const status = run.error || run.signal || run.status === 2 || child?.infrastructure_error ? 'inconclusive-tool-error-or-timeout' : run.status === 1 && child?.summary.failed > 0 ? 'killed' : run.status === 0 && child?.summary.passed > 0 ? 'survived' : 'inconclusive-no-test-result';
    results.push({ id: mutant.id, status, tested_behavior: mutant.check, exit_code: run.status });
  } catch (error) { results.push({ id: mutant.id, status: 'inconclusive-tool-error', error: error.message }); }
  finally { fs.rmSync(scratch, { recursive: true, force: true }); }
}
const report = { candidate_sha: candidate, scope: 'Four authored critical-path mutants; not a full Stryker campaign', budget_seconds: 240, duration_seconds: (Date.now() - started) / 1000, results, passed: results.length === mutants.length && results.every(item => item.status === 'killed') };
fs.writeFileSync(path.join(output, 'summary.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify(report));
process.exitCode = report.passed ? 0 : 1;
