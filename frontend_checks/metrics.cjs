#!/usr/bin/env node
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const { babelParse } = require(path.join(path.dirname(require.resolve('playwright/package.json')), 'lib/transform/babelBundle.js'));
const args = Object.fromEntries(process.argv.slice(2).map((x, i, a) => x.startsWith('--') ? [x.slice(2), a[i + 1]] : []).filter(x => x.length));
const out = path.resolve(args.out || path.join(os.tmpdir(), 'safeguard-frontend-checks/results'));
const sourcePath = path.resolve(args.source || path.join(__dirname, '../flask-test/static/js/script.js'));
const source = fs.readFileSync(sourcePath, 'utf8');
const sha256 = crypto.createHash('sha256').update(source).digest('hex');
const checks = JSON.parse(fs.readFileSync(path.join(out, 'checks.json')));
if (checks.infrastructure_error || checks.summary.failed || !checks.summary.passed || checks.source_sha256 !== sha256) throw new Error('A green browser baseline for this exact source is required');
const entries = JSON.parse(fs.readFileSync(path.join(out, 'coverage-v8.json')));
if (!entries.length || entries.some(entry => entry.source !== source)) throw new Error('Real V8 coverage is missing or source bytes differ');
const covered = new Uint8Array(source.length);
for (const entry of entries) {
  const snapshot = new Uint8Array(source.length);
  const ranges = entry.functions.flatMap(fn => fn.ranges).sort((a, b) => (b.endOffset - b.startOffset) - (a.endOffset - a.startOffset));
  for (const range of ranges) snapshot.fill(range.count > 0 ? 1 : 0, range.startOffset, range.endOffset);
  for (let index = 0; index < source.length; index++) covered[index] ||= snapshot[index];
}
const ast = babelParse(source, sourcePath, false);
const functionTypes = new Set(['FunctionDeclaration', 'FunctionExpression', 'ArrowFunctionExpression', 'ObjectMethod', 'ClassMethod']);
const decisions = new Set(['IfStatement', 'ForStatement', 'ForInStatement', 'ForOfStatement', 'WhileStatement', 'DoWhileStatement', 'ConditionalExpression', 'CatchClause', 'LogicalExpression']);
const functions = [];
function visit(node, current, parent) {
  if (!node || typeof node !== 'object') return;
  if (functionTypes.has(node.type)) {
    if (current) current.children.push([node.start, node.end]);
    current = { name: node.id?.name || (parent?.type === 'VariableDeclarator' ? parent.id.name : '') || `anonymous@${node.loc.start.line}:${node.loc.start.column}`, line: node.loc.start.line, start: node.start, end: node.end, complexity: 1, children: [] };
    functions.push(current);
  }
  if (current && (decisions.has(node.type) || (node.type === 'SwitchCase' && node.test))) current.complexity++;
  for (const [key, child] of Object.entries(node)) {
    if (['loc', 'start', 'end', 'extra', 'comments', 'leadingComments', 'trailingComments', 'innerComments'].includes(key)) continue;
    if (Array.isArray(child)) for (const part of child) visit(part, current, node);
    else if (child && typeof child === 'object') visit(child, current, node);
  }
}
visit(ast, null, null);
for (const fn of functions) {
  let units = 0;
  let hits = 0;
  for (let index = fn.start; index < fn.end; index++) {
    if (/\s/.test(source[index]) || fn.children.some(([start, end]) => index >= start && index < end)) continue;
    units++;
    hits += covered[index];
  }
  fn.coverage_percent = units ? 100 * hits / units : 0;
  fn.crap = fn.complexity ** 2 * (1 - fn.coverage_percent / 100) ** 3 + fn.complexity;
  fn.covered_units = hits;
  fn.total_units = units;
  delete fn.children;
}
const totalUnits = [...source].filter(char => !/\s/.test(char)).length;
let coveredUnits = 0;
for (let index = 0; index < source.length; index++) if (!/\s/.test(source[index]) && covered[index]) coveredUnits++;
const breaches = functions.filter(fn => fn.crap >= 30);
const report = { source_sha256: sha256, candidate_sha: checks.candidate_sha, coverage_method: 'Union of actual V8 precise character ranges, most-specific range wins in each snapshot; non-whitespace UTF-16 units; nested functions excluded from parent. This is not branch or line coverage.', complexity_method: '1 + branch/loop/conditional/catch/logical/non-default-case; nested functions separate', covered_units: coveredUnits, total_units: totalUnits, coverage_percent: coveredUnits / totalUnits * 100, functions, max_complexity: Math.max(...functions.map(fn => fn.complexity)), crap_threshold_exclusive: 30, breaches, passed: breaches.length === 0 };
fs.writeFileSync(path.join(out, 'metrics.json'), JSON.stringify(report, null, 2));
console.log(JSON.stringify({ functions: functions.length, max_complexity: report.max_complexity, coverage_percent: report.coverage_percent, crap_breaches: breaches.length }));
process.exitCode = report.passed ? 0 : 1;
