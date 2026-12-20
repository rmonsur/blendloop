// Recompute score.py scores for all 10 committed locked-variant result states
// with the browser scorer (site/play/scorer.js) and print them as JSON.
// Usage: node tests/js/check_scorer.mjs <repo-root>

import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const repo = process.argv[2];
const scorer = await import(pathToFileURL(path.join(repo, 'site/play/scorer.js')).href);

function load(rel) {
  return JSON.parse(fs.readFileSync(path.join(repo, rel), 'utf-8'));
}

const lock = load('demo/voxel_diorama/locked/goals/LOCK.json');
const out = {};
for (const outName of ['out', 'out-post-freeze']) {
  for (const variant of Object.keys(lock.variants).sort()) {
    const base = `demo/voxel_diorama/locked/${outName}/${variant}`;
    const goal = load(`demo/voxel_diorama/locked/goals/${variant}.json`);
    const start = load(`${base}/start_state.json`);
    const final = load(`${base}/final_state.json`);
    const result = load(`${base}/result.json`);
    out[`${outName}/${variant}`] = {
      computed: scorer.scoreVariant(goal, start, final, lock.hit_radius_m, lock.yaw_hit_deg),
      committed: result.scores,
    };
  }
}
process.stdout.write(JSON.stringify(out));
