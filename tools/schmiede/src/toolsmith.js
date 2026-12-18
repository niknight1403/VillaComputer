#!/usr/bin/env node
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const pkg = require('../package.json');
const catalog = Object.freeze([
  { id: 'inventory', description: 'Detect project manifests and declared quality scripts', readOnly: true },
  { id: 'json-check', description: 'Validate known JSON manifests', readOnly: true },
  { id: 'git-check', description: 'Run git whitespace checks against tracked changes', readOnly: true }
]);
const manifests = ['package.json','tsconfig.json','app.json','pyproject.toml','requirements.txt','android/build.gradle','android/build.gradle.kts','build.gradle','build.gradle.kts','Cargo.toml','go.mod','pnpm-lock.yaml','package-lock.json','yarn.lock'];
// tsconfig.json permits JSONC and is deliberately not parsed as strict JSON.
function readJson(root, name) {
  const file = path.join(root, name);
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.size > 16 * 1024 * 1024) throw Error('Not a regular bounded file: ' + name);
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}
function present(root, name) {
  // Do not follow symlinks out of the selected workspace.
  let current = root;
  for (const part of name.split('/')) {
    current = path.join(current, part);
    try { if (fs.lstatSync(current).isSymbolicLink()) return false; }
    catch (e) { if (e.code === 'ENOENT') return false; throw e; }
  }
  return fs.statSync(current).isFile();
}
function run(id, project = '.') {
  if (!catalog.some(t => t.id === id)) throw Error('Unknown tool: ' + id);
  const root = fs.realpathSync(project);
  if (!fs.statSync(root).isDirectory()) throw Error('Project must be a directory');
  const files = manifests.filter(name => present(root, name));
  if (id === 'inventory') {
    const p = files.includes('package.json') ? readJson(root,'package.json') : {};
    const scripts = Object.keys(p.scripts || {}).filter(k => /^(build|test|check|lint|typecheck)(:|$)/.test(k));
    return { ok: files.length > 0, tool: id, project: path.basename(root), files, scripts };
  }
  if (id === 'json-check') {
    const checked = files.filter(n => ['package.json','app.json','package-lock.json'].includes(n));
    const failed = [];
    for (const name of checked) { try { readJson(root,name); } catch { failed.push(name); } }
    return { ok: failed.length === 0, tool: id, checked, failed, skipped: checked.length === 0 };
  }
  const commands = [['diff','--check'],['diff','--cached','--check']];
  const results = commands.map(args => {
    const r = spawnSync('git',['-c','core.hooksPath=/dev/null',...args],{cwd:root,timeout:15000,maxBuffer:1024*1024,encoding:'utf8'});
    return { command: args.join(' '), status: r.status, ok: r.status === 0 && !r.error };
  });
  return { ok: results.every(r=>r.ok), tool:id, results };
}
function main(args) {
  const [id, project, ...rest] = args;
  if (rest.length) throw Error('Usage: toolsmith <catalog|all|tool-id> [project]');
  if (id === 'catalog') return { version:pkg.version, tools:catalog };
  if (id === 'all') {
    const results = catalog.map(t=>run(t.id,project));
    return { version:pkg.version, ok:results.every(r=>r.ok), results };
  }
  return run(id,project);
}
if (require.main === module) {
  try {
    const result = main(process.argv.slice(2));
    console.log(JSON.stringify(result,null,2));
    if (result.ok === false) process.exitCode = 1;
  } catch (e) { console.error(e.message); process.exitCode = 1; }
}
module.exports = { catalog, run, main };
