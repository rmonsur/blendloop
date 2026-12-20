// You vs BlendLoop: locked voxel placement challenge (site/play).
// No API calls: scoring is local (scorer.js) and BlendLoop's run is a playback
// of the logged loop.json rounds from locked/out-post-freeze/.

import { playRecorded } from './playback.js';
import { cloneState, scoreVariant } from './scorer.js';
import { createViewer } from './viewer.js';

const TIMER_SECONDS = 60;
const TIMER_TICK_MS = 100;
const HOUSE_ROTATE_DEG = 15;
const DEFAULT_LABEL =
  'Your attempt: drag an object to move it on the ground, select the House and press Q or E to rotate it 15 degrees';
const REPLAY_LABEL = 'Recorded BlendLoop run: playback of logged loop.json (not live)';
const REPLAY_DONE_LABEL =
  'Recorded BlendLoop run finished: press Reset scene to try your own attempt';

const dom = {
  variant: document.getElementById('variant'),
  reset: document.getElementById('reset'),
  score: document.getElementById('score'),
  rotateLeft: document.getElementById('rotate-left'),
  rotateRight: document.getElementById('rotate-right'),
  replay: document.getElementById('replay'),
  timer: document.getElementById('timer'),
  reference: document.getElementById('reference'),
  view: document.getElementById('view'),
  viewLabel: document.getElementById('view-label'),
  readout: document.getElementById('readout'),
};

const app = {
  data: null,
  variant: null,
  viewer: null,
  state: null,
  selected: null,
  dragging: null,
  timerId: null,
  timerEndsAt: null,
  remaining: TIMER_SECONDS,
  scored: false,
  replaying: false,
  replayToken: 0,
};

function setReadout(lines) {
  dom.readout.replaceChildren();
  for (const { text, className } of lines) {
    const paragraph = document.createElement('p');
    paragraph.textContent = text;
    if (className) paragraph.className = className;
    dom.readout.appendChild(paragraph);
  }
}

function updateTimerDisplay() {
  dom.timer.textContent = `${Math.max(0, app.remaining).toFixed(1)} s`;
}

function updateButtons() {
  const interactive = !app.replaying && !app.scored;
  const houseSelected = interactive && app.selected === 'House';
  dom.rotateLeft.disabled = !houseSelected;
  dom.rotateRight.disabled = !houseSelected;
  dom.replay.disabled = app.replaying;
  dom.variant.disabled = app.replaying;
  dom.reset.disabled = app.replaying;
  dom.score.disabled = app.replaying;
  dom.view.classList.toggle('dragging', Boolean(app.dragging));
}

function stopTimer() {
  if (app.timerId !== null) {
    window.clearInterval(app.timerId);
    app.timerId = null;
  }
  app.timerEndsAt = null;
}

function startTimer() {
  if (app.timerId !== null || app.scored || app.replaying) return;
  app.timerEndsAt = performance.now() + app.remaining * 1000;
  app.timerId = window.setInterval(() => {
    app.remaining = Math.max(0, (app.timerEndsAt - performance.now()) / 1000);
    updateTimerDisplay();
    if (app.remaining <= 0) scoreAttempt();
  }, TIMER_TICK_MS);
}

function stopReplay() {
  app.replayToken += 1;
  app.replaying = false;
}

function resetScene() {
  stopTimer();
  stopReplay();
  app.remaining = TIMER_SECONDS;
  app.scored = false;
  app.selected = null;
  app.dragging = null;
  app.state = cloneState(app.variant.start_state);
  app.viewer.select(null);
  app.viewer.setState(app.state);
  dom.viewLabel.textContent = DEFAULT_LABEL;
  updateTimerDisplay();
  updateButtons();
  const startScore = scoreVariant(app.variant.goal, app.variant.start_state, app.variant.start_state);
  setReadout([
    { text: `Variant ${app.variant.id}: start mean position error is ${startScore.mean_position_error_m.start} m. Move the objects to match the reference image.`, className: 'muted' },
    { text: 'The 60 second timer starts on your first drag or House rotation.', className: 'muted' },
  ]);
}

function withObjectLocation(state, name, location) {
  const next = cloneState(state);
  next.objects[name].location = location;
  return next;
}

function withHouseRotation(state, deltaDeg) {
  const next = cloneState(state);
  const entry = next.objects.House;
  const yaw = Number(entry.rotation_euler_deg[2] || 0) + deltaDeg;
  entry.rotation_euler_deg = [entry.rotation_euler_deg[0] || 0, entry.rotation_euler_deg[1] || 0, yaw];
  return next;
}

function rotateHouse(deltaDeg) {
  if (app.replaying || app.scored || app.selected !== 'House') return;
  startTimer();
  app.state = withHouseRotation(app.state, deltaDeg);
  app.viewer.setState(app.state);
}

function renderScore(score) {
  const recorded = app.variant.recorded;
  const attemptVerdict = score.success ? 'success' : 'fail';
  const recordedVerdict = recorded.success ? 'success' : 'fail';
  setReadout([
    { text: 'Your attempt', className: '' },
    { text: `ratio ${score.ratio} (${attemptVerdict}) — mean position error ${score.mean_position_error_m.start} m -> ${score.mean_position_error_m.final} m`, className: `result-line ${attemptVerdict}` },
    { text: `House yaw error ${score.house_yaw_error_deg} deg (${score.house_yaw_matched ? 'matched' : 'not matched'}); within 0.5 m: ${score.objects_within_hit_radius.final}/${score.objects_within_hit_radius.of}; moved wrongly: ${score.moved_wrongly.length ? score.moved_wrongly.join(', ') : 'none'}`, className: 'muted' },
    { text: 'Recorded BlendLoop run (not live)', className: '' },
    { text: `ratio ${recorded.ratio} (${recordedVerdict}) — ${recorded.rounds_completed} rounds, $${Number(recorded.est_usd_total).toFixed(4)}, stop: ${recorded.stop_reason}, system ${recorded.system}`, className: `result-line ${recordedVerdict}` },
    { text: `House yaw error ${recorded.house_yaw_error_deg} deg. Recorded from ${recorded.source}; this page plays back the logged run and calls no model.`, className: 'muted' },
  ]);
}

function scoreAttempt() {
  if (app.replaying || !app.variant) return;
  stopTimer();
  app.scored = true;
  app.dragging = null;
  const score = scoreVariant(app.variant.goal, app.variant.start_state, app.state);
  updateButtons();
  renderScore(score);
}

function onPointerDown(event) {
  if (app.replaying || app.scored) return;
  const hit = app.viewer.hitTest(event);
  if (!hit) {
    app.selected = null;
    app.viewer.select(null);
    updateButtons();
    return;
  }
  app.selected = hit.name;
  app.viewer.select(hit.name);
  startTimer();
  const node = app.viewer.nodePosition(hit.name);
  const ground = app.viewer.groundPoint(event);
  if (node && ground) {
    app.dragging = { name: hit.name, offsetX: node.x - ground.x, offsetZ: node.z - ground.z };
    dom.view.setPointerCapture(event.pointerId);
  }
  updateButtons();
}

function onPointerMove(event) {
  if (!app.dragging || app.replaying || app.scored) return;
  const ground = app.viewer.groundPoint(event);
  if (!ground) return;
  const name = app.dragging.name;
  const current = app.state.objects[name].location;
  const x = ground.x + app.dragging.offsetX;
  const y = -(ground.z + app.dragging.offsetZ);
  app.state = withObjectLocation(app.state, name, [x, y, current[2]]);
  app.viewer.setState(app.state);
}

function onPointerUp(event) {
  if (app.dragging && dom.view.hasPointerCapture(event.pointerId)) {
    dom.view.releasePointerCapture(event.pointerId);
  }
  app.dragging = null;
  updateButtons();
}

function onKeyDown(event) {
  if (event.key === 'q' || event.key === 'Q') rotateHouse(-HOUSE_ROTATE_DEG);
  if (event.key === 'e' || event.key === 'E') rotateHouse(HOUSE_ROTATE_DEG);
}

function selectVariant(variantId) {
  app.variant = app.data.variants.find((entry) => entry.id === variantId) || app.data.variants[0];
  dom.variant.value = app.variant.id;
  dom.reference.src = app.variant.reference_image;
  dom.reference.alt = `Locked reference render for ${app.variant.id}`;
  resetScene();
}

async function init() {
  const response = await fetch('data/variants.json');
  app.data = await response.json();
  app.viewer = createViewer(dom.view, app.data.camera, app.data.movable_objects);
  const loaded = await app.viewer.loadGlb('assets/voxel_island.glb');
  if (loaded !== app.data.movable_objects.length) {
    throw new Error(`voxel island glb is missing movable objects (${loaded}/${app.data.movable_objects.length})`);
  }
  for (const variant of app.data.variants) {
    const option = document.createElement('option');
    option.value = variant.id;
    option.textContent = variant.id;
    dom.variant.appendChild(option);
  }
  const ui = {
    stopTimer, setReadout, updateButtons,
    setViewLabel: (text) => { dom.viewLabel.textContent = text; },
    REPLAY_LABEL, REPLAY_DONE_LABEL,
  };
  dom.variant.addEventListener('change', () => selectVariant(dom.variant.value));
  dom.reset.addEventListener('click', resetScene);
  dom.score.addEventListener('click', scoreAttempt);
  dom.rotateLeft.addEventListener('click', () => rotateHouse(-HOUSE_ROTATE_DEG));
  dom.rotateRight.addEventListener('click', () => rotateHouse(HOUSE_ROTATE_DEG));
  dom.replay.addEventListener('click', () => playRecorded(app, ui));
  dom.view.addEventListener('pointerdown', onPointerDown);
  dom.view.addEventListener('pointermove', onPointerMove);
  dom.view.addEventListener('pointerup', onPointerUp);
  dom.view.addEventListener('pointercancel', onPointerUp);
  window.addEventListener('keydown', onKeyDown);
  selectVariant(app.data.variants[0].id);
  function frame() {
    app.viewer.render();
    window.requestAnimationFrame(frame);
  }
  window.requestAnimationFrame(frame);
}

init().catch((error) => {
  setReadout([{ text: `Could not load the challenge: ${error.message}`, className: 'fail' }]);
});
