// Check the Play page time-study helpers (site/play/study.js) without a browser.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const repo = process.argv[2];
const study = await import(pathToFileURL(join(repo, 'site/play/study.js')).href);
const scorer = await import(pathToFileURL(join(repo, 'site/play/scorer.js')).href);
const data = JSON.parse(readFileSync(join(repo, 'site/play/data/variants.json'), 'utf8'));

const memory = new Map();
const storage = { getItem: (k) => (memory.has(k) ? memory.get(k) : null), setItem: (k, v) => memory.set(k, v) };
const rows = [];
for (const variant of data.variants) {
  const score = scorer.scoreVariant(variant.goal, variant.start_state, variant.start_state);
  const record = study.buildStudyRecord(variant, score, 42.06, 3, '2026-12-21T00:00:00Z');
  study.saveStudyRecord(record, storage);
  rows.push({ id: variant.id, record, verdict: study.studyVerdict(record), lines: study.studyLines(record).length });
}
process.stdout.write(JSON.stringify({ rows, stored: study.loadStudyRecords(storage).length }));
