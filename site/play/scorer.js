// JavaScript port of demo/voxel_diorama/locked/score.py::score_variant.
// Pure functions; no DOM, no three.js. Tested against committed result.json.

export const MOVED_WRONGLY_M = 0.1;
const DEGREES_IN_CIRCLE = 360.0;

function roundTo(value, digits) {
  return Number(Number(value).toFixed(digits));
}

export function yawError(a, b) {
  const diff = Math.abs(a - b) % DEGREES_IN_CIRCLE;
  return Math.min(diff, DEGREES_IN_CIRCLE - diff);
}

export function distance3(a, b) {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
}

export function positionErrors(goalObjects, state) {
  const errors = {};
  for (const name of Object.keys(goalObjects)) {
    errors[name] = distance3(goalObjects[name].location, state.objects[name].location);
  }
  return errors;
}

export function scoreVariant(goal, startState, finalState, hitRadiusM = 0.5, yawHitDeg = 10.0) {
  const objects = goal.objects;
  const names = Object.keys(objects);
  const startErr = positionErrors(objects, startState);
  const finalErr = positionErrors(objects, finalState);
  const startMean = names.reduce((sum, name) => sum + startErr[name], 0) / names.length;
  const finalMean = names.reduce((sum, name) => sum + finalErr[name], 0) / names.length;
  const houseGoalYaw = objects.House.rotation_euler_deg[2];
  const houseFinalYaw = finalState.objects.House.rotation_euler_deg[2];
  const houseYawError = yawError(houseGoalYaw, houseFinalYaw);
  const movedSet = new Set(goal.moved || []);
  const movedWrongly = names
    .filter((name) => !movedSet.has(name)
      && distance3(startState.objects[name].location, finalState.objects[name].location) > MOVED_WRONGLY_M)
    .sort();
  const ratio = startMean > 0 ? finalMean / startMean : null;
  const movedObjects = {};
  for (const name of goal.moved || []) {
    movedObjects[name] = {
      start_m: roundTo(startErr[name], 3),
      final_m: roundTo(finalErr[name], 3),
    };
  }
  return {
    mean_position_error_m: { start: roundTo(startMean, 4), final: roundTo(finalMean, 4) },
    ratio: ratio === null ? null : roundTo(ratio, 4),
    success: ratio !== null && ratio < 1.0,
    objects_within_hit_radius: {
      start: names.filter((name) => startErr[name] <= hitRadiusM).length,
      final: names.filter((name) => finalErr[name] <= hitRadiusM).length,
      of: names.length,
    },
    moved_objects: movedObjects,
    house_yaw_error_deg: roundTo(houseYawError, 2),
    house_yaw_matched: houseYawError <= yawHitDeg,
    moved_wrongly: movedWrongly,
  };
}

export function cloneState(state) {
  return JSON.parse(JSON.stringify(state));
}

export function applyEditsToState(startState, edits) {
  const state = cloneState(startState);
  for (const edit of edits || []) {
    if (!edit || edit.op !== 'set_transform') {
      throw new Error('unsupported edit in replay: ' + JSON.stringify(edit));
    }
    const entry = state.objects[edit.object];
    if (!entry) {
      throw new Error('unknown object in replay edit: ' + edit.object);
    }
    for (const field of ['location', 'rotation_euler_deg', 'scale']) {
      if (Array.isArray(edit[field])) {
        entry[field] = edit[field].map(Number);
      }
    }
  }
  return state;
}
