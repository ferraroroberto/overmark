// The Screens tab's layouts.json lists: display profiles and workspaces, each with its sheet,
// and the file's export and import. Every change goes to /api/layouts and the page shows
// what the app saved; scenes.js edits the file's scenes through the same calls.

import { bindNumberRow, readNumberRow, showNumberRow } from '/static/_vendored/controls/row-control/number-row.js';
import { setSwitch } from '/static/_vendored/controls/switch/switch.js';
import { showToast } from '/static/_vendored/surfaces/toast/toast.js';
import { $, api, captureHotkey, comboText, glyph, setBlocked, sheetToast, showCombo, wireClose } from '/static/common.js';

let choices = null; // the settings answer's limits: how many profiles and workspaces fit
let layouts = null; // the display profiles and workspaces the app holds, as layouts.json spells them
let summaries = []; // one line per profile: its screens' modes
let workspaceSummaries = []; // one line per workspace: its window count
const listeners = []; // told the layouts each time the app answers with them

export function onLayouts(listener) { listeners.push(listener); }

export function currentLayouts() { return layouts; }

// ----- display profiles ------------------------------------------------------------------

function showLayouts(data) {
  setBlocked(data.altgr_blocked);
  layouts = data.layouts;
  summaries = data.summaries;
  workspaceSummaries = data.workspace_summaries;
  renderProfiles();
  renderWorkspaces();
  listeners.forEach((listener) => listener(layouts));
}

// Sends a change to layouts.json; resolves true when the app took it.
export async function sendLayouts(method, url, body, dialog, done) {
  try {
    showLayouts(await api(method, url, body));
    showToast(done);
    return true;
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) || undefined });
    return false;
  }
}

// One row of a saved list (a display profile or a workspace): its name, a summary line and its
// hotkey; clicking it opens the item's sheet.
function layoutRow(item, hint, iconName, track, open) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row';
  row.setAttribute('aria-haspopup', 'dialog');
  row.dataset.track = track;
  const text = document.createElement('span');
  text.className = 'settings-row-text';
  const label = document.createElement('span');
  label.className = 'settings-row-label';
  label.textContent = item.name;
  const sub = document.createElement('span');
  sub.className = 'settings-row-hint';
  sub.textContent = hint || '';
  text.append(label, sub);
  const value = document.createElement('span');
  value.className = 'settings-row-value';
  showCombo(value, item.hotkey, 'No hotkey');
  row.append(glyph('icon settings-row-icon', iconName), text, value, glyph('icon settings-row-chevron', 'chevron-right'));
  row.addEventListener('click', open);
  return row;
}

function profileRow(profile, index) {
  const row = layoutRow(profile, profile.screens.length > 1 ? profile.screens.length + ' screens' : summaries[index], 'monitor', 'settings.profile', () => openProfile(index));
  row.dataset.profile = String(index);
  return row;
}

function renderProfiles() {
  if (!layouts) return;
  const profiles = layouts.display_profiles;
  // The profiles' rows lead the card; the new, export and import rows stay below them.
  $('profileList').querySelectorAll('[data-profile]').forEach((row) => row.remove());
  $('profileNewRow').before(...profiles.map(profileRow));
  $('profileNewRow').hidden = Boolean(choices) && profiles.length >= choices.max_profiles;
}

let profileCombo = '';

function armDelete(armed) {
  const button = $('profileDelete');
  button.dataset.armed = armed ? 'true' : '';
  button.lastChild.textContent = armed ? 'Click again to delete' : 'Delete';
}

// index null opens the sheet for a new profile: a name, then the screens as they are.
function openProfile(index) {
  const dialog = $('profileSheet');
  const profile = index === null ? null : layouts.display_profiles[index];
  dialog.dataset.index = index === null ? '' : String(index);
  $('profileSheetTitle').textContent = profile ? profile.name : 'New display profile';
  $('profileName').value = profile ? profile.name : '';
  $('profileExisting').hidden = !profile;
  $('profileSheetDone').textContent = profile ? 'Done' : 'Save the screens';
  profileCombo = profile ? profile.hotkey : '';
  $('profileHotkey').value = comboText(profileCombo);
  $('profileSummary').textContent = profile ? summaries[index] : '';
  armDelete(false);
  dialog.showModal();
}

function sheetIndex() {
  const value = $('profileSheet').dataset.index;
  return value === '' ? null : Number(value);
}

async function profileDone() {
  const dialog = $('profileSheet');
  const index = sheetIndex();
  const name = $('profileName').value.trim();
  if (!name) {
    showToast('Give the profile a name.', 'error', { host: sheetToast(dialog) });
    return;
  }
  if (index === null) {
    if (await sendLayouts('POST', '/api/layouts/capture', { name }, dialog, 'Profile saved')) dialog.close();
    return;
  }
  const current = layouts.display_profiles[index];
  if (name === current.name && profileCombo === current.hotkey) { dialog.close(); return; }
  const draft = structuredClone(layouts);
  draft.display_profiles[index].name = name;
  draft.display_profiles[index].hotkey = profileCombo;
  if (await sendLayouts('PUT', '/api/layouts', draft, dialog, 'Saved')) dialog.close();
}

async function profileApply() {
  const dialog = $('profileSheet');
  try {
    await api('POST', '/api/layouts/apply', { index: sheetIndex() });
    dialog.close();
    showToast('Applied: keep or revert it on the PC within 15 seconds.');
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) });
  }
}

async function profileRecapture() {
  const dialog = $('profileSheet');
  if (await sendLayouts('POST', '/api/layouts/capture', { index: sheetIndex() }, dialog, 'Screens saved into the profile')) {
    $('profileSummary').textContent = summaries[sheetIndex()];
  }
}

async function profileDelete() {
  if ($('profileDelete').dataset.armed !== 'true') { armDelete(true); return; }
  const dialog = $('profileSheet');
  const draft = structuredClone(layouts);
  draft.display_profiles.splice(sheetIndex(), 1);
  if (await sendLayouts('PUT', '/api/layouts', draft, dialog, 'Profile deleted')) dialog.close();
}

async function importLayouts() {
  const input = $('profileImportFile');
  const file = input.files && input.files[0];
  input.value = '';
  if (!file) return;
  let body;
  try {
    body = JSON.parse(await file.text());
  } catch (_) {
    showToast(file.name + ' is not a JSON file.', 'error');
    return;
  }
  const count = (key) => (Array.isArray(body && body[key]) ? body[key].length : 0);
  const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');
  const imported = plural(count('display_profiles'), 'display profile') + ', ' + plural(count('workspaces'), 'workspace') + ' and ' + plural(count('scenes'), 'scene');
  await sendLayouts('PUT', '/api/layouts', body, null, 'Imported ' + imported);
}

function bindProfiles() {
  wireClose($('profileSheet'));
  $('profileNewRow').addEventListener('click', () => openProfile(null));
  $('profileSheetDone').addEventListener('click', profileDone);
  $('profileName').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); profileDone(); } });
  captureHotkey($('profileHotkey'), (combo) => {
    profileCombo = combo;
    $('profileHotkey').value = comboText(combo);
  });
  $('profileHotkeyClear').addEventListener('click', () => { profileCombo = ''; $('profileHotkey').value = ''; });
  $('profileApply').addEventListener('click', profileApply);
  $('profileRecapture').addEventListener('click', profileRecapture);
  $('profileDelete').addEventListener('click', profileDelete);
  $('profileImportRow').addEventListener('click', () => $('profileImportFile').click());
  $('profileImportFile').addEventListener('change', importLayouts);
}

// ----- workspaces ------------------------------------------------------------------------

function workspaceRow(workspace, index) {
  const row = layoutRow(workspace, workspaceSummaries[index], 'layout-grid', 'settings.workspace', () => openWorkspace(index));
  row.dataset.workspace = String(index);
  return row;
}

function renderWorkspaces() {
  if (!layouts) return;
  const workspaces = layouts.workspaces;
  // The workspaces' rows lead the card; the new row stays below them.
  $('workspaceList').querySelectorAll('[data-workspace]').forEach((row) => row.remove());
  $('workspaceNewRow').before(...workspaces.map(workspaceRow));
  $('workspaceNewRow').hidden = Boolean(choices) && workspaces.length >= choices.max_workspaces;
}

let workspaceCombo = '';
let workspaceSpots = []; // the open sheet's windows, edited here until Done sends them

function programName(exe) {
  return exe.split(/[\\/]/).pop();
}

function armWorkspaceDelete(armed) {
  const button = $('workspaceDelete');
  button.dataset.armed = armed ? 'true' : '';
  button.lastChild.textContent = armed ? 'Click again to delete' : 'Delete';
}

function spotField(spot, key, caption, track) {
  const row = document.createElement('label');
  row.className = 'settings-row row-control';
  const text = document.createElement('span');
  text.className = 'settings-row-label';
  text.textContent = caption;
  const input = document.createElement('input');
  input.className = 'row-control-input';
  input.type = 'text';
  input.maxLength = 1000;
  input.autocomplete = 'off';
  input.value = spot[key];
  input.dataset.track = track;
  input.addEventListener('input', () => { spot[key] = input.value; });
  row.append(text, input);
  return row;
}

function spotBlock(spot, index) {
  const block = document.createElement('div');
  block.className = 'workspace-spot';
  const head = document.createElement('div');
  head.className = 'workspace-spot-head';
  const name = document.createElement('span');
  name.className = 'workspace-spot-name';
  name.textContent = programName(spot.exe);
  const where = document.createElement('span');
  where.className = 'workspace-spot-where';
  where.textContent = 'Screen ' + spot.monitor + (spot.maximized ? ', maximised' : '');
  const remove = document.createElement('button');
  remove.type = 'button';
  remove.className = 'icon-button';
  remove.setAttribute('aria-label', 'Leave ' + programName(spot.exe) + ' out of the workspace');
  remove.dataset.track = 'settings.workspace-spot-remove';
  remove.append(glyph('icon', 'trash-2'));
  remove.addEventListener('click', () => {
    workspaceSpots.splice(index, 1);
    renderSpots();
  });
  head.append(name, where, remove);
  const fields = document.createElement('div');
  fields.className = 'row-control-group';
  fields.dataset.rowSurface = 'edit';
  fields.append(
    spotField(spot, 'title', 'Title', 'settings.workspace-spot-title'),
    spotField(spot, 'args', 'Arguments', 'settings.workspace-spot-args'),
  );
  block.append(head, fields);
  return block;
}

function renderSpots() {
  $('workspaceSpots').replaceChildren(...workspaceSpots.map(spotBlock));
}

// index null opens the sheet for a new workspace: a name, then the open windows as they are.
function openWorkspace(index) {
  const dialog = $('workspaceSheet');
  const workspace = index === null ? null : layouts.workspaces[index];
  dialog.dataset.index = index === null ? '' : String(index);
  $('workspaceSheetTitle').textContent = workspace ? workspace.name : 'New workspace';
  $('workspaceName').value = workspace ? workspace.name : '';
  $('workspaceExisting').hidden = !workspace;
  $('workspaceSheetDone').textContent = workspace ? 'Done' : 'Save the open windows';
  workspaceCombo = workspace ? workspace.hotkey : '';
  $('workspaceHotkey').value = comboText(workspaceCombo);
  setSwitch($('workspaceMoveExisting'), workspace ? workspace.move_existing : true);
  showNumberRow($('workspaceTimeout'), workspace ? workspace.timeout_s : '');
  workspaceSpots = workspace ? structuredClone(workspace.windows) : [];
  renderSpots();
  armWorkspaceDelete(false);
  dialog.showModal();
}

function workspaceIndex() {
  const value = $('workspaceSheet').dataset.index;
  return value === '' ? null : Number(value);
}

// The toast after a capture names the windows it had to leave out.
function capturedText(data, done) {
  const left = data.left_out || [];
  return left.length ? done + '; left out: ' + left.join(', ') : done;
}

async function workspaceDone() {
  const dialog = $('workspaceSheet');
  const index = workspaceIndex();
  const name = $('workspaceName').value.trim();
  if (!name) {
    showToast('Give the workspace a name.', 'error', { host: sheetToast(dialog) });
    return;
  }
  // A refused wait time shows its reason under its row.
  const timeout = index === null ? null : readNumberRow($('workspaceTimeout'));
  if (timeout === undefined) return;
  try {
    if (index === null) {
      const data = await api('POST', '/api/layouts/workspaces/capture', { name });
      showLayouts(data);
      showToast(capturedText(data, 'Workspace saved'));
      dialog.close();
      return;
    }
    const draft = structuredClone(layouts);
    const edited = draft.workspaces[index];
    edited.name = name;
    edited.hotkey = workspaceCombo;
    edited.move_existing = $('workspaceMoveExisting').getAttribute('aria-checked') === 'true';
    edited.timeout_s = timeout;
    edited.windows = workspaceSpots;
    if (JSON.stringify(edited) !== JSON.stringify(layouts.workspaces[index])) {
      showLayouts(await api('PUT', '/api/layouts', draft));
      showToast('Saved');
    }
    dialog.close();
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) });
  }
}

async function workspaceApply() {
  const dialog = $('workspaceSheet');
  try {
    await api('POST', '/api/layouts/workspaces/apply', { index: workspaceIndex() });
    dialog.close();
    showToast('Opening the workspace: a notice on the PC says how it went.');
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) });
  }
}

async function workspaceRecapture() {
  const dialog = $('workspaceSheet');
  try {
    const data = await api('POST', '/api/layouts/workspaces/capture', { index: workspaceIndex() });
    showLayouts(data);
    workspaceSpots = structuredClone(layouts.workspaces[workspaceIndex()].windows);
    renderSpots();
    showToast(capturedText(data, 'Open windows saved into the workspace'));
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) });
  }
}

async function workspaceDelete() {
  if ($('workspaceDelete').dataset.armed !== 'true') { armWorkspaceDelete(true); return; }
  const dialog = $('workspaceSheet');
  const draft = structuredClone(layouts);
  draft.workspaces.splice(workspaceIndex(), 1);
  if (await sendLayouts('PUT', '/api/layouts', draft, dialog, 'Workspace deleted')) dialog.close();
}

function bindWorkspaces() {
  wireClose($('workspaceSheet'));
  const move = $('workspaceMoveExisting');
  bindNumberRow($('workspaceTimeout'), () => {});
  $('workspaceNewRow').addEventListener('click', () => openWorkspace(null));
  $('workspaceSheetDone').addEventListener('click', workspaceDone);
  $('workspaceName').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); workspaceDone(); } });
  captureHotkey($('workspaceHotkey'), (combo) => {
    workspaceCombo = combo;
    $('workspaceHotkey').value = comboText(combo);
  });
  $('workspaceHotkeyClear').addEventListener('click', () => { workspaceCombo = ''; $('workspaceHotkey').value = ''; });
  move.addEventListener('click', (event) => {
    event.preventDefault();
    setSwitch(move, move.getAttribute('aria-checked') !== 'true');
  });
  $('workspaceApply').addEventListener('click', workspaceApply);
  $('workspaceRecapture').addEventListener('click', workspaceRecapture);
  $('workspaceDelete').addEventListener('click', workspaceDelete);
}

export async function loadLayouts(pageChoices) {
  choices = pageChoices;
  try {
    showLayouts(await api('GET', '/api/layouts'));
  } catch (err) {
    showToast('Could not read layouts.json: ' + err.message, 'error');
  }
}

export function bindLayouts() {
  bindProfiles();
  bindWorkspaces();
}
