// Exercise site/play/playback.js in node with a stubbed rAF: replay every
// recorded variant and report whether the final state matches the recorded
// final_state and the readout labels are present.
// Usage: node tests/js/check_playback.mjs <repo-root>

import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const repo = process.argv[2];
globalThis.window = { requestAnimationFrame: (cb) => cb(performance.now() + 100000) };
const playback = await import(pathToFileURL(path.join(repo, 'site/play/playback.js')).href);
const scorer = await import(pathToFileURL(path.join(repo, 'site/play/scorer.js')).href);
const data = JSON.parse(fs.readFileSync(path.join(repo, 'site/play/data/variants.json'), 'utf-8'));

const results = [];
for (const variant of data.variants) {
  const readouts = [];
  const labels = [];
  const app = {
    data,
    variant,
    state: scorer.cloneState(variant.start_state),
    viewer: { last: null, setState(state) { this.last = state; }, select() {} },
    replayToken: 0,
    replaying: false,
    scored: false,
    dragging: null,
    selected: null,
  };
  const ui = {
    stopTimer() {},
    setReadout(lines) { readouts.push(lines); },
    setViewLabel(text) { labels.push(text); },
    updateButtons() {},
    REPLAY_LABEL: 'Recorded BlendLoop run: playback of logged loop.json (not live)',
    REPLAY_DONE_LABEL: 'done',
  };
  await playback.playRecorded(app, ui);
  results.push({
    id: variant.id,
    finalMatches: JSON.stringify(app.state) === JSON.stringify(variant.recorded.final_state),
    firstReadout: readouts[0][0].text,
    lastReadout: readouts[readouts.length - 1].map((line) => line.text).join(' | '),
    labels,
    recordedRatio: variant.recorded.ratio,
  });
}
process.stdout.write(JSON.stringify(results));
