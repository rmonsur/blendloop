// Playback of BlendLoop's recorded locked-voxel run in the site/play viewer.
// Replays logged loop.json rounds only; no model or API calls.

import { applyEditsToState, cloneState, scoreVariant } from './scorer.js';

const ROUND_ANIM_MS = 900;
const FINAL_ANIM_MS = 500;

/**
 * @param {object} app
 * @param {object} from
 * @param {object} to
 * @param {number} durationMs
 * @param {number} token
 * @returns {Promise<void>}
 */
export function animateState(app, from, to, durationMs, token) {
  return new Promise((resolve) => {
    const started = performance.now();
    const names = app.data.movable_objects;
    function step(now) {
      if (token !== app.replayToken) {
        resolve();
        return;
      }
      const progress = Math.min(1, (now - started) / Math.max(1, durationMs));
      const eased = progress * progress * (3 - 2 * progress);
      const next = cloneState(to);
      for (const name of names) {
        const a = from.objects[name] || {};
        const b = to.objects[name] || {};
        const locA = a.location || [0, 0, 0];
        const locB = b.location || [0, 0, 0];
        const rotA = a.rotation_euler_deg || [0, 0, 0];
        const rotB = b.rotation_euler_deg || [0, 0, 0];
        next.objects[name].location = locA.map((value, index) => value + (locB[index] - value) * eased);
        next.objects[name].rotation_euler_deg = rotA.map((value, index) => value + (rotB[index] - value) * eased);
      }
      app.state = next;
      app.viewer.setState(next);
      if (progress < 1) {
        window.requestAnimationFrame(step);
      } else {
        resolve();
      }
    }
    window.requestAnimationFrame(step);
  });
}

/**
 * @param {object} app
 * @param {{stopTimer: Function, setReadout: Function, setViewLabel: Function, updateButtons: Function, REPLAY_LABEL: string, REPLAY_DONE_LABEL: string}} ui
 * @returns {Promise<void>}
 */
export async function playRecorded(app, ui) {
  if (app.replaying || !app.variant) return;
  ui.stopTimer();
  app.scored = false;
  app.replaying = true;
  app.dragging = null;
  app.selected = null;
  app.viewer.select(null);
  const token = app.replayToken;
  ui.setViewLabel(ui.REPLAY_LABEL);
  ui.updateButtons();
  const recorded = app.variant.recorded;
  const startState = app.variant.start_state;
  let previous = cloneState(startState);
  for (const round of recorded.rounds) {
    if (token !== app.replayToken) return;
    ui.setReadout([
      { text: `Recorded BlendLoop run: round ${round.round_idx + 1}/${recorded.rounds.length}`, className: '' },
      { text: `V ${Number(round.v_score).toFixed(4)} · served ${round.served_model} · ${Number(round.tps).toFixed(1)} tok/s · total $${round.cumulative_usd.toFixed(4)}`, className: 'result-line' },
      { text: round.edits.length ? `edits: ${round.edits.map((edit) => edit.object).join(', ')}` : 'no change accepted this round', className: 'muted' },
    ]);
    const target = applyEditsToState(startState, round.edits);
    await animateState(app, previous, target, ROUND_ANIM_MS, token);
    previous = target;
  }
  if (token !== app.replayToken) return;
  await animateState(app, previous, recorded.final_state, FINAL_ANIM_MS, token);
  if (token !== app.replayToken) return;
  app.state = cloneState(recorded.final_state);
  app.viewer.setState(app.state);
  app.replaying = false;
  ui.setViewLabel(ui.REPLAY_DONE_LABEL);
  ui.updateButtons();
  const finalScore = scoreVariant(app.variant.goal, startState, recorded.final_state);
  const verdict = recorded.success ? 'success' : 'fail';
  ui.setReadout([
    { text: 'Recorded BlendLoop run (not live)', className: '' },
    { text: `ratio ${recorded.ratio} (${verdict}) — mean position error ${finalScore.mean_position_error_m.start} m -> ${finalScore.mean_position_error_m.final} m`, className: `result-line ${recorded.success ? 'pass' : 'fail'}` },
    { text: `${recorded.rounds_completed} rounds · $${Number(recorded.est_usd_total).toFixed(4)} · stop: ${recorded.stop_reason} · system ${recorded.system} · source ${recorded.source}`, className: 'muted' },
    { text: 'This was a playback of the logged run; no model was called. Press Reset scene to make your own attempt.', className: 'muted' },
  ]);
}
