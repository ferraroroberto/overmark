// The Screens tab's scenes: one large button per scene that runs it (the phone's way in), a row
// per scene that opens its sheet, and the sheet's step editor. Runs go to /api/scenes; edits go
// to /api/layouts with the rest of layouts.json, through layouts.js.

import { createRowMenu } from '/static/_vendored/controls/row-menu/row-menu.js';
import { showToast } from '/static/_vendored/surfaces/toast/toast.js';
import { $, api, captureHotkey, comboText, glyph, sheetToast, showCombo, wireClose } from '/static/common.js';
import { currentLayouts, onLayouts, sendLayouts } from '/static/screens/layouts.js';

// The step kinds, as layouts.json spells them, and how the sheet names them.
const KINDS = [
  ['display_profile', 'Display profile'],
  ['workspace', 'Workspace'],
  ['pin', 'Pin a window'],
  ['unpin_all', 'Unpin all'],
  ['keep_awake', 'Keep-awake'],
  ['preset', 'Drawing preset'],
  ['recording', 'Recording'],
  ['share_sweep', 'Sweep'],
];
// A new step of each kind starts with these arguments.
const FRESH = {
  display_profile: () => ({ profile: firstName(currentLayouts().display_profiles) }),
  workspace: () => ({ workspace: firstName(currentLayouts().workspaces) }),
  pin: () => ({ program: '', title: '*' }),
  unpin_all: () => ({}),
  keep_awake: () => ({ on: true }),
  preset: () => ({ preset: 1, draw: false }),
  recording: () => ({ action: 'start' }),
  share_sweep: () => ({}),
};
const STATUS_TEXT = { pending: 'Waiting', running: 'Running', done: 'Done', skipped: 'Skipped', failed: 'Failed' };
// While a scene runs, its outcome is read again this often, and only while the page is shown.
const RUNNING_POLL_MS = 2000;

let choices = null;
let presetCount = 0;
let report = { scenes: [], running: null }; // GET /api/scenes: each scene's steps and last run
let draftSteps = []; // the open sheet's steps, edited here until Done sends them
let sceneCombo = '';
let pollTimer = 0;
const stepMenu = createRowMenu(); // each step's Move up, Move down and Remove

function firstName(items) {
  return items.length ? items[0].name : '';
}

function lastRunOf(name) {
  const entry = report.scenes.find((scene) => scene.name === name);
  return entry ? entry.last_run : null;
}

// A run as one line: what its steps ended as, or how far a running one has got. The server
// derives the counts and the step under way.
function runText(run) {
  if (!run) return 'Not run yet';
  if (run.running) return 'Running: step ' + (run.current_step + 1) + ' of ' + run.steps.length;
  const counts = Object.entries(run.counts).filter(([, n]) => n).map(([status, n]) => n + ' ' + status);
  return counts.join(', ') + ' · ' + new Date(run.finished_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// The tile's colour cue: under way, or finished with a failure.
function runTone(run) {
  if (!run) return '';
  if (run.running) return 'busy';
  return run.counts.failed ? 'warn' : '';
}

// ----- the list and the run buttons --------------------------------------------------------

function renderScenes() {
  const layouts = currentLayouts();
  if (!layouts) return;
  const scenes = layouts.scenes;
  $('scenePads').hidden = !scenes.length;
  $('scenePads').replaceChildren(...scenes.map((scene) => {
    const pad = document.createElement('button');
    pad.type = 'button';
    pad.className = 'button-surface scene-pad';
    pad.dataset.track = 'settings.scene-run';
    const run = lastRunOf(scene.name);
    pad.dataset.tone = runTone(run);
    const name = document.createElement('span');
    name.className = 'scene-pad-name';
    name.textContent = scene.name;
    const status = document.createElement('span');
    status.className = 'scene-pad-status';
    status.textContent = runText(run);
    pad.append(glyph('icon', 'play'), name, status);
    pad.addEventListener('click', () => runScene(scene.name, null));
    return pad;
  }));
  $('sceneList').querySelectorAll('[data-scene]').forEach((row) => row.remove());
  $('sceneNewRow').before(...scenes.map(sceneRow));
  $('sceneNewRow').hidden = Boolean(choices) && scenes.length >= choices.max_scenes;
}

function sceneRow(scene, index) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row';
  row.setAttribute('aria-haspopup', 'dialog');
  row.dataset.track = 'settings.scene';
  row.dataset.scene = String(index);
  const text = document.createElement('span');
  text.className = 'settings-row-text';
  const label = document.createElement('span');
  label.className = 'settings-row-label';
  label.textContent = scene.name;
  const hint = document.createElement('span');
  hint.className = 'settings-row-hint';
  hint.textContent = scene.steps.length + ' step' + (scene.steps.length === 1 ? '' : 's');
  text.append(label, hint);
  const value = document.createElement('span');
  value.className = 'settings-row-value';
  showCombo(value, scene.hotkey, 'No hotkey');
  row.append(glyph('icon settings-row-icon', 'rocket'), text, value, glyph('icon settings-row-chevron', 'chevron-right'));
  row.addEventListener('click', () => openScene(index));
  return row;
}

async function readReport() {
  try {
    report = await api('GET', '/api/scenes');
  } catch (err) {
    showToast('Could not read the scenes: ' + err.message, 'error');
    return;
  }
  renderScenes();
  renderLastRun();
  watchRunning();
}

// Reads the outcome again while a scene runs and the page is shown; a hidden page reads it
// once it is shown again.
function watchRunning() {
  clearTimeout(pollTimer);
  if (report.running && !document.hidden) pollTimer = setTimeout(readReport, RUNNING_POLL_MS);
}

async function runScene(name, dialog) {
  try {
    await api('POST', '/api/scenes/' + encodeURIComponent(name) + '/run');
    showToast('Running "' + name + '"');
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) || undefined });
  }
  await readReport();
}

// ----- the sheet -------------------------------------------------------------------------

function sheetIndex() {
  const value = $('sceneSheet').dataset.index;
  return value === '' ? null : Number(value);
}

function option(value, text, selected) {
  const item = document.createElement('option');
  item.value = String(value);
  item.textContent = text;
  item.selected = selected;
  return item;
}

function selectField(caption, options, value, onChange) {
  const row = document.createElement('label');
  row.className = 'settings-row row-control';
  const text = document.createElement('span');
  text.className = 'settings-row-label';
  text.textContent = caption;
  const select = document.createElement('select');
  select.className = 'settings-row-select';
  const known = options.some(([optionValue]) => String(optionValue) === String(value));
  // A name that no longer exists stays shown, so the step's failure has a visible cause.
  const shown = known ? options : [[value, value + ' (not found)'], ...options];
  select.append(...shown.map(([optionValue, label]) => option(optionValue, label, String(optionValue) === String(value))));
  select.addEventListener('change', () => onChange(select.value));
  row.append(text, select, glyph('icon settings-row-chevron', 'chevron-down'));
  return row;
}

function textField(caption, value, onChange) {
  const row = document.createElement('label');
  row.className = 'settings-row row-control';
  const text = document.createElement('span');
  text.className = 'settings-row-label';
  text.textContent = caption;
  const input = document.createElement('input');
  input.className = 'row-control-input';
  input.type = 'text';
  input.maxLength = 260;
  input.autocomplete = 'off';
  input.value = value;
  input.addEventListener('input', () => onChange(input.value));
  row.append(text, input);
  return row;
}

// The fields a step of each kind shows.
function stepFields(step) {
  const layouts = currentLayouts();
  const names = (items) => items.map((item) => [item.name, item.name]);
  switch (step.kind) {
    case 'display_profile':
      return [selectField('Profile', names(layouts.display_profiles), step.profile, (v) => { step.profile = v; })];
    case 'workspace':
      return [selectField('Workspace', names(layouts.workspaces), step.workspace, (v) => { step.workspace = v; })];
    case 'pin':
      return [
        textField('Program', step.program, (v) => { step.program = v; }),
        textField('Title', step.title, (v) => { step.title = v; }),
      ];
    case 'keep_awake':
      return [selectField('Display', [['on', 'Keep awake'], ['off', 'Let it sleep']], step.on ? 'on' : 'off', (v) => { step.on = v === 'on'; })];
    case 'preset': {
      const presets = Array.from({ length: presetCount }, (_, i) => [i + 1, 'Preset ' + (i + 1)]);
      return [
        selectField('Preset', presets, step.preset, (v) => { step.preset = Number(v); }),
        selectField('Then', [['pick', 'Only pick it'], ['draw', 'Start drawing']], step.draw ? 'draw' : 'pick', (v) => { step.draw = v === 'draw'; }),
      ];
    }
    case 'recording':
      return [selectField('Action', [['start', 'Start'], ['stop', 'Stop']], step.action, (v) => { step.action = v; })];
    default:
      return [];
  }
}

function move(index, by) {
  const [step] = draftSteps.splice(index, 1);
  draftSteps.splice(index + by, 0, step);
  renderSteps();
}

function stepBlock(step, index) {
  const block = document.createElement('li');
  block.className = 'workspace-spot scene-step';
  const head = document.createElement('div');
  head.className = 'workspace-spot-head';
  const name = document.createElement('span');
  name.className = 'workspace-spot-name';
  name.textContent = 'Step ' + (index + 1);
  const kindRow = document.createElement('label');
  kindRow.className = 'settings-row row-control';
  const caption = document.createElement('span');
  caption.className = 'settings-row-label';
  caption.textContent = 'Type';
  const kind = document.createElement('select');
  kind.className = 'settings-row-select scene-step-kind';
  kind.setAttribute('aria-label', 'Step ' + (index + 1));
  kind.dataset.track = 'settings.scene-step-kind';
  kind.append(...KINDS.map(([value, label]) => option(value, label, value === step.kind)));
  kind.addEventListener('change', () => {
    draftSteps[index] = { kind: kind.value, ...FRESH[kind.value]() };
    renderSteps();
  });
  const actions = document.createElement('button');
  actions.type = 'button';
  actions.className = 'icon-button';
  actions.setAttribute('aria-label', 'Step ' + (index + 1) + ' actions');
  actions.dataset.track = 'settings.scene-step-menu';
  actions.append(glyph('icon', 'ellipsis-vertical'));
  const menu = stepMenu.attach(index, actions, [
    { label: 'Move up', ariaLabel: 'Move step ' + (index + 1) + ' up', glyph: 'arrow-up', disabled: index === 0,
      dataset: { track: 'settings.scene-step-up' }, onTap: () => move(index, -1) },
    { label: 'Move down', ariaLabel: 'Move step ' + (index + 1) + ' down', glyph: 'arrow-down', disabled: index === draftSteps.length - 1,
      dataset: { track: 'settings.scene-step-down' }, onTap: () => move(index, 1) },
    { label: 'Remove step', ariaLabel: 'Remove step ' + (index + 1), glyph: 'trash-2', danger: true,
      dataset: { track: 'settings.scene-step-remove' }, onTap: () => { draftSteps.splice(index, 1); renderSteps(); } },
  ]);
  menu.dataset.surface = 'settings.scene-step-menu';
  head.append(name, actions);
  kindRow.append(caption, kind, glyph('icon settings-row-chevron', 'chevron-down'));
  const fields = document.createElement('div');
  fields.className = 'row-control-group';
  fields.dataset.rowSurface = 'edit';
  fields.append(kindRow, ...stepFields(step));
  block.append(head, fields);
  return block;
}

function renderSteps() {
  $('sceneSteps').replaceChildren(...draftSteps.map(stepBlock));
  stepMenu.endRender();
  $('sceneAddStep').hidden = Boolean(choices) && draftSteps.length >= choices.max_scene_steps;
}

function renderLastRun() {
  const index = sheetIndex();
  if (!$('sceneSheet').open || index === null) return;
  const scene = currentLayouts().scenes[index];
  const run = scene ? lastRunOf(scene.name) : null;
  $('sceneLastWhen').textContent = runText(run);
  $('sceneLastRun').replaceChildren(...(run ? run.steps : []).map((step) => {
    const item = document.createElement('li');
    item.className = 'scene-outcome';
    item.dataset.status = step.status;
    const what = document.createElement('span');
    what.className = 'scene-outcome-label';
    what.textContent = step.label;
    const status = document.createElement('span');
    status.className = 'scene-outcome-status';
    status.textContent = STATUS_TEXT[step.status] + (step.reason ? ': ' + step.reason : '');
    item.append(what, status);
    return item;
  }));
}

function armDelete(armed) {
  const button = $('sceneDelete');
  button.dataset.armed = armed ? 'true' : '';
  button.lastChild.textContent = armed ? 'Click again to delete' : 'Delete';
}

// index null opens the sheet for a new scene.
function openScene(index) {
  const dialog = $('sceneSheet');
  const scene = index === null ? null : currentLayouts().scenes[index];
  dialog.dataset.index = index === null ? '' : String(index);
  $('sceneSheetTitle').textContent = scene ? scene.name : 'New scene';
  $('sceneName').value = scene ? scene.name : '';
  sceneCombo = scene ? scene.hotkey : '';
  $('sceneHotkey').value = comboText(sceneCombo);
  draftSteps = scene ? structuredClone(scene.steps) : [];
  $('sceneExisting').hidden = !scene;
  renderSteps();
  armDelete(false);
  dialog.showModal();
  renderLastRun();
}

// The scene the sheet describes, or null (with a toast) when it is not ready to send.
function draftScene(dialog) {
  const name = $('sceneName').value.trim();
  if (!name) {
    showToast('Give the scene a name.', 'error', { host: sheetToast(dialog) });
    return null;
  }
  return { name, hotkey: sceneCombo, steps: draftSteps };
}

async function sceneDone() {
  const dialog = $('sceneSheet');
  const scene = draftScene(dialog);
  if (!scene) return;
  const index = sheetIndex();
  const draft = structuredClone(currentLayouts());
  if (index === null) draft.scenes.push(scene);
  else if (JSON.stringify(scene) === JSON.stringify(draft.scenes[index])) { dialog.close(); return; }
  else draft.scenes[index] = scene;
  if (await sendLayouts('PUT', '/api/layouts', draft, dialog, index === null ? 'Scene saved' : 'Saved')) dialog.close();
}

async function sceneDelete() {
  if ($('sceneDelete').dataset.armed !== 'true') { armDelete(true); return; }
  const dialog = $('sceneSheet');
  const draft = structuredClone(currentLayouts());
  draft.scenes.splice(sheetIndex(), 1);
  if (await sendLayouts('PUT', '/api/layouts', draft, dialog, 'Scene deleted')) dialog.close();
}

export function bindScenes() {
  const dialog = $('sceneSheet');
  wireClose(dialog);
  $('sceneNewRow').addEventListener('click', () => openScene(null));
  $('sceneSheetDone').addEventListener('click', sceneDone);
  $('sceneName').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); sceneDone(); } });
  captureHotkey($('sceneHotkey'), (combo) => {
    sceneCombo = combo;
    $('sceneHotkey').value = comboText(combo);
  });
  $('sceneHotkeyClear').addEventListener('click', () => { sceneCombo = ''; $('sceneHotkey').value = ''; });
  $('sceneAddStep').addEventListener('click', () => {
    draftSteps.push({ kind: 'keep_awake', ...FRESH.keep_awake() });
    renderSteps();
  });
  // The saved scene runs, not the sheet's unsaved edits.
  $('sceneRun').addEventListener('click', () => runScene(currentLayouts().scenes[sheetIndex()].name, dialog));
  $('sceneDelete').addEventListener('click', sceneDelete);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && report.running) readReport(); });
  onLayouts(renderScenes);
}

export function loadScenes(pageChoices, presets) {
  choices = pageChoices;
  presetCount = presets;
  readReport();
}
