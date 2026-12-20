// Time-to-match study mode for the Play page (site/play).
// The clock counts up from the first move and stops when the person presses
// "I'm done". The result is kept in this browser only (localStorage) and can be
// copied as one JSON line for bench/manual_baseline/results.jsonl. No network.

export const STUDY_STORAGE_KEY = 'blendloop-study-results-v1';
export const STUDY_SCHEMA = 'blendloop-manual-baseline-v1';
export const BLENDLOOP_BUDGET_S = 60;

export function buildStudyRecord(variant, score, elapsedS, moves, nowIso) {
  return {
    schema: STUDY_SCHEMA,
    variant: variant.id,
    elapsed_s: Number(elapsedS.toFixed(1)),
    moves,
    ratio: score.ratio,
    success: score.success,
    mean_position_error_m: score.mean_position_error_m,
    objects_within_hit_radius: score.objects_within_hit_radius,
    house_yaw_error_deg: score.house_yaw_error_deg,
    moved_wrongly: score.moved_wrongly,
    blendloop_recorded: {
      ratio: variant.recorded.ratio,
      success: variant.recorded.success,
      rounds: variant.recorded.rounds_completed,
      usd: Number(Number(variant.recorded.est_usd_total).toFixed(4)),
      budget_s: BLENDLOOP_BUDGET_S,
    },
    finished_utc: nowIso,
  };
}

export function studyVerdict(record) {
  const you = record.ratio;
  const loop = record.blendloop_recorded.ratio;
  if (you === null || loop === null) return 'not comparable';
  if (you < loop) return 'you got closer than BlendLoop';
  if (you > loop) return 'BlendLoop got closer than you';
  return 'tie';
}

export function studyLines(record) {
  const loop = record.blendloop_recorded;
  return [
    { text: 'Your attempt (time study)', className: '' },
    {
      text: `${record.elapsed_s} s and ${record.moves} moves; error ratio ${record.ratio} (${record.success ? 'closer than the start' : 'not closer than the start'})`,
      className: `result-line ${record.success ? 'success' : 'fail'}`,
    },
    { text: 'Recorded BlendLoop run on the same puzzle (not live)', className: '' },
    {
      text: `at most ${loop.budget_s} s of loop time, ${loop.rounds} rounds, $${loop.usd.toFixed(4)}; error ratio ${loop.ratio} (${loop.success ? 'closer than the start' : 'not closer than the start'})`,
      className: `result-line ${loop.success ? 'success' : 'fail'}`,
    },
    { text: `Result: ${studyVerdict(record)}. Lower ratio is better; 1.0 means no closer than the start.`, className: 'muted' },
    { text: 'Press "Copy result" to copy this attempt as one line of JSON. It is stored only in this browser.', className: 'muted' },
  ];
}

export function saveStudyRecord(record, storage = window.localStorage) {
  const existing = JSON.parse(storage.getItem(STUDY_STORAGE_KEY) || '[]');
  const next = [...existing, record];
  storage.setItem(STUDY_STORAGE_KEY, JSON.stringify(next));
  return next;
}

export function loadStudyRecords(storage = window.localStorage) {
  return JSON.parse(storage.getItem(STUDY_STORAGE_KEY) || '[]');
}

export function challengeLines(score, recorded) {
  const attemptVerdict = score.success ? 'success' : 'fail';
  const recordedVerdict = recorded.success ? 'success' : 'fail';
  return [
    { text: 'Your attempt', className: '' },
    { text: `ratio ${score.ratio} (${attemptVerdict}) — mean position error ${score.mean_position_error_m.start} m -> ${score.mean_position_error_m.final} m`, className: `result-line ${attemptVerdict}` },
    { text: `House yaw error ${score.house_yaw_error_deg} deg (${score.house_yaw_matched ? 'matched' : 'not matched'}); within 0.5 m: ${score.objects_within_hit_radius.final}/${score.objects_within_hit_radius.of}; moved wrongly: ${score.moved_wrongly.length ? score.moved_wrongly.join(', ') : 'none'}`, className: 'muted' },
    { text: 'Recorded BlendLoop run (not live)', className: '' },
    { text: `ratio ${recorded.ratio} (${recordedVerdict}) — ${recorded.rounds_completed} rounds, $${Number(recorded.est_usd_total).toFixed(4)}, stop: ${recorded.stop_reason}, system ${recorded.system}`, className: `result-line ${recordedVerdict}` },
    { text: `House yaw error ${recorded.house_yaw_error_deg} deg. Recorded from ${recorded.source}; this page plays back the logged run and calls no model.`, className: 'muted' },
  ];
}
