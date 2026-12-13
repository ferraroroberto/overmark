// Overmark settings page: read the settings, render every control, save each change.
//
// Every save sends the whole settings object and the server answers with what it applied,
// so the page always shows what the running app holds. A refused save shows the server's
// reason and puts the controls back.

import { setSwitch } from '/static/_vendored/switch/switch.js';
import { showToast } from '/static/_vendored/toast/toast.js';
import { buildReadoutText } from '/static/_vendored/page-foot/page-foot.js';
import { defaultFetchJson, defaultPostJson, initRestartSheet, openRestartSheet } from '/static/_vendored/page-foot/restart-sheet.js';
import { initStartupUpdate } from '/static/_vendored/page-foot/startup-update.js';
import { bindAutoUpdate } from '/static/_vendored/auto-update/auto-update.js';
import { bindTextSize } from '/static/_vendored/text-size/text-size.js';
import { requestSignIn } from '/static/_vendored/sign-in/sign-in.js';
import { bindSecuritySettings } from '/static/_vendored/security-settings/security-settings.js';
import { initNavTabs } from '/static/_vendored/nav/nav-tabs.js';

const $ = (id) => document.getElementById(id);
const APP = 'overmark'; // the localStorage prefix the boot script reads
const THEME_KEY = APP + '.theme';
const TAB_KEY = APP + '.tab';
const MODIFIERS = ['Control', 'Alt', 'Shift', 'Meta', 'OS'];
const NAMED_KEYS = {
  Space: 'space', Pause: 'pause', Insert: 'insert', Home: 'home', End: 'end',
  ArrowLeft: 'left', ArrowUp: 'up', ArrowRight: 'right', ArrowDown: 'down',
};
const FOLLOW_AFTER_MS = 10000; // how long the old server stays silent before the page moves on

let settings = null; // the last settings the app confirmed
let choices = null;
let devices = { microphones: [], system_audio: [], screens: [] };
let layouts = null; // the display profiles the app holds, as layouts.json spells them
let summaries = []; // one line per profile: its screens' modes
let restartToHttps = false; // the next restart serves HTTPS, on another origin than this page
let silentSince = 0;

// ----- helpers ---------------------------------------------------------------------------

// Another device signs in once; the server answers with a session cookie, which this page's calls
// and the vendored footer's send on their own, so the sheet has no token to keep.
function signIn() {
  return requestSignIn({
    endpoint: '/api/login',
    hint: 'Enter the password to change these settings.',
    onToken: () => {},
  });
}

async function api(method, url, body) {
  const init = { method, cache: 'no-store', credentials: 'same-origin' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  let res = await fetch(url, init);
  if (res.status === 401) {
    await signIn();
    res = await fetch(url, init);
  }
  let data = null;
  try { data = await res.json(); } catch (_) { data = null; }
  if (!res.ok) {
    const reason = data && (data.error || data.detail);
    throw new Error(typeof reason === 'string' ? reason : 'The app refused the change (' + res.status + ').');
  }
  return data;
}

function getPath(obj, path) {
  return path.split('.').reduce((node, key) => (node == null ? undefined : node[key]), obj);
}

function setPath(obj, path, value) {
  const keys = path.split('.');
  const last = keys.pop();
  keys.reduce((node, key) => node[key], obj)[last] = value;
}

function comboText(combo) {
  return combo ? combo.split('+').map((part) => part.length === 1 ? part.toUpperCase() : part[0].toUpperCase() + part.slice(1)).join(' + ') : '';
}

function fillSelect(select, options, current) {
  select.replaceChildren(...options.map(([value, label]) => {
    const option = document.createElement('option');
    option.value = String(value);
    option.textContent = label;
    return option;
  }));
  select.value = String(current);
}

function sheetToast(dialog) {
  return dialog ? dialog.querySelector('.sheet-toast') : null;
}

// Saves the settings `change` produces. Resolves true when the app applied it.
async function save(change, dialog) {
  const draft = structuredClone(settings);
  change(draft);
  try {
    const data = await api('PUT', '/api/settings', draft);
    settings = data.settings;
    render();
    showToast('Saved');
    return true;
  } catch (err) {
    render();
    showToast(err.message, 'error', { host: sheetToast(dialog) || undefined });
    return false;
  }
}

// ----- render ----------------------------------------------------------------------------

function screenOptions(current) {
  const options = [['all', 'All screens in one video'], ['active', 'Screen under the pointer']];
  devices.screens.forEach((label, i) => options.push([String(i + 1), label]));
  if (typeof current === 'number' && current > devices.screens.length) {
    options.push([String(current), 'Screen ' + current + ' (not connected)']);
  }
  return options;
}

function deviceOptions(list, current, emptyLabel) {
  const names = current && !list.includes(current) ? [current, ...list] : list;
  if (!names.length) return [['', emptyLabel]];
  return names.map((name) => [name, name]);
}

// A preset's row that opens a sheet: number and name, a value, a chevron.
function presetRow(preset, index, track, ...content) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row';
  row.setAttribute('aria-haspopup', 'dialog');
  row.dataset.track = track;
  const label = document.createElement('span');
  label.className = 'settings-row-label';
  label.textContent = (index + 1) + '  ' + preset.name;
  const value = document.createElement('span');
  value.className = 'settings-row-value';
  value.append(...content);
  const chevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  chevron.setAttribute('class', 'icon settings-row-chevron');
  chevron.setAttribute('aria-hidden', 'true');
  chevron.innerHTML = '<use href="#i-chevron-right"></use>';
  row.append(label, value, chevron);
  return row;
}

function renderPresets() {
  $('presetList').replaceChildren(...settings.presets.map((preset, index) => {
    const swatch = document.createElement('span');
    swatch.className = 'preset-swatch';
    swatch.style.background = preset.color;
    const row = presetRow(preset, index, 'settings.preset', swatch, preset.thickness_px + ' px');
    row.addEventListener('click', () => openPreset(index));
    return row;
  }));
}

function renderPresetHotkeys() {
  $('presetHotkeyList').replaceChildren(...settings.presets.map((preset, index) => {
    const key = 'preset_' + (index + 1);
    const combo = comboText(settings.hotkey[key]) || 'None';
    const row = presetRow(preset, index, 'settings.hotkey-preset', combo);
    row.dataset.hotkey = key;
    row.dataset.title = 'Preset ' + (index + 1) + ' hotkey';
    row.dataset.optional = 'true';
    row.addEventListener('click', () => openHotkey(row));
    return row;
  }));
}

function render() {
  if (!settings) return;
  document.querySelectorAll('.toggle[data-path]').forEach((btn) => setSwitch(btn, Boolean(getPath(settings, btn.dataset.path))));
  document.querySelectorAll('input[data-path]').forEach((input) => {
    if (document.activeElement !== input) input.value = getPath(settings, input.dataset.path);
  });
  // The fixed rows only: renderPresetHotkeys fills its own.
  document.querySelectorAll('[data-hotkey] .settings-row-value').forEach((el) => {
    el.textContent = comboText(settings.hotkey[el.parentElement.dataset.hotkey]) || 'None';
  });
  document.querySelectorAll('[data-text]').forEach((row) => {
    const value = getPath(settings, row.dataset.text);
    const el = row.querySelector('.settings-row-value');
    el.textContent = value || row.dataset.placeholder || '';
    el.title = value || '';
  });

  const rec = settings.recording;
  fillSelect($('screenSelect'), screenOptions(rec.screen), rec.screen);
  fillSelect($('fpsSelect'), choices.frame_rates.map((fps) => [fps, fps + ' fps']), rec.frame_rate);
  fillSelect($('backendSelect'), choices.backends, rec.backend);
  fillSelect($('containerSelect'), choices.containers, rec.container);
  fillSelect($('qualitySelect'), choices.qualities, rec.quality);
  const qualities = [...new Set([...choices.jpeg_qualities, settings.snap.jpeg_quality])].sort((a, b) => a - b);
  fillSelect($('jpegSelect'), qualities.map((q) => [q, String(q)]), settings.snap.jpeg_quality);
  fillSelect($('awakeModeSelect'), choices.awake_modes, settings.keep_awake.mode);
  fillSelect($('gridColumnsSelect'), choices.grid_columns.map((n) => [n, String(n)]), settings.windows.grid_columns);
  fillSelect($('gridRowsSelect'), choices.grid_rows.map((n) => [n, String(n)]), settings.windows.grid_rows);
  fillSelect($('micSelect'), deviceOptions(devices.microphones, rec.microphone.device, 'No microphone found'), rec.microphone.device);
  const outputs = devices.system_audio;
  const outputOptions = outputs.length ? [['', 'Default output'], ...deviceOptions(outputs, rec.system_audio.device, '')] : deviceOptions([], rec.system_audio.device, 'No output found');
  fillSelect($('systemAudioSelect'), outputOptions, rec.system_audio.device);

  $('micDeviceRow').hidden = !rec.microphone.enabled;
  $('systemAudioDeviceRow').hidden = !rec.system_audio.enabled;
  const noOutput = !outputs.length && !rec.system_audio.enabled;
  $('systemAudioSwitch').disabled = noOutput;
  $('systemAudioHint').textContent = noOutput ? 'No output device found' : 'What the computer plays';
  $('fadeDelayRow').hidden = !settings.fade.enabled;
  $('snapAsFileRow').hidden = !settings.snap.copy_to_clipboard;
  const nudge = settings.keep_awake.mode === 'nudge';
  $('awakeIntervalRow').hidden = !nudge;
  $('awakeDistanceRow').hidden = !nudge;
  renderPresets();
  renderPresetHotkeys();
}

// ----- inline controls -------------------------------------------------------------------

function bindInline() {
  document.querySelectorAll('.toggle[data-path]').forEach((btn) => {
    btn.addEventListener('click', (event) => {
      event.preventDefault();
      const path = btn.dataset.path;
      const next = !getPath(settings, path);
      save((draft) => {
        setPath(draft, path, next);
        // Switching the microphone on picks the first one found, as the device list shows it.
        if (path === 'recording.microphone.enabled' && next && !draft.recording.microphone.device) {
          draft.recording.microphone.device = devices.microphones[0] || '';
        }
      });
    });
  });
  document.querySelectorAll('select[data-path]').forEach((select) => {
    select.addEventListener('change', () => {
      let value = select.value;
      if (select.dataset.kind === 'int') value = Number(value);
      if (select.dataset.kind === 'screen' && /^\d+$/.test(value)) value = Number(value);
      save((draft) => setPath(draft, select.dataset.path, value));
    });
  });
  document.querySelectorAll('input[data-path]').forEach((input) => {
    input.addEventListener('change', () => {
      const value = Number(input.value);
      const low = input.min === '' ? -Infinity : Number(input.min);
      const high = input.max === '' ? Infinity : Number(input.max);
      const whole = input.dataset.whole === 'true';
      if (input.value === '' || Number.isNaN(value) || value < low || value > high || (whole && !Number.isInteger(value))) {
        const range = high === Infinity ? low + ' or more' : 'from ' + low + ' to ' + high;
        showToast(input.dataset.what + ' must be ' + (whole ? 'a whole number ' : '') + range + '.', 'error');
        render();
        return;
      }
      save((draft) => setPath(draft, input.dataset.path, value));
    });
  });
}

// ----- sheets ----------------------------------------------------------------------------

function wireClose(dialog) {
  dialog.querySelectorAll('[data-close]').forEach((btn) => btn.addEventListener('click', () => dialog.close()));
}

function openText(row) {
  const dialog = $('textSheet');
  const input = $('textSheetInput');
  const path = row.dataset.text;
  $('textSheetTitle').textContent = row.dataset.title;
  input.value = getPath(settings, path) || '';
  input.placeholder = row.dataset.placeholder || '';
  $('textSheetHint').textContent = row.dataset.tokens === 'true'
    ? 'Tokens: ' + choices.name_tokens.map((t) => '{' + t + '}').join(', ') + '.'
    : (row.dataset.placeholder ? 'Empty: ' + row.dataset.placeholder + '.' : '');
  $('textSheetBrowse').hidden = row.dataset.browse !== 'true';
  dialog.dataset.path = path;
  dialog.showModal();
}

async function textDone() {
  const dialog = $('textSheet');
  const path = dialog.dataset.path;
  const value = $('textSheetInput').value.trim();
  if (value === (getPath(settings, path) || '')) { dialog.close(); return; }
  if (await save((draft) => setPath(draft, path, value), dialog)) {
    dialog.close();
    if (path === 'recording.ffmpeg_path') loadDevices();
  }
}

async function browseFolder() {
  const button = $('textSheetBrowse');
  button.setAttribute('aria-busy', 'true');
  button.disabled = true;
  try {
    const data = await api('POST', '/api/pick-folder', { start: $('textSheetInput').value.trim() });
    if (data.folder) $('textSheetInput').value = data.folder;
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast($('textSheet')) });
  } finally {
    button.removeAttribute('aria-busy');
    button.disabled = false;
  }
}

let pendingCombo = '';

function openHotkey(row) {
  const dialog = $('hotkeySheet');
  dialog.dataset.key = row.dataset.hotkey;
  $('hotkeySheetTitle').textContent = row.dataset.title;
  pendingCombo = settings.hotkey[row.dataset.hotkey];
  $('hotkeyCapture').value = comboText(pendingCombo);
  $('hotkeyClear').hidden = row.dataset.optional !== 'true';
  dialog.showModal();
  $('hotkeyCapture').focus();
}

// The combination a key press makes, in config.json's spelling, or '' for a modifier alone.
function comboFromEvent(event) {
  if (MODIFIERS.includes(event.key)) return '';
  let key;
  if (/^Key[A-Z]$/.test(event.code)) key = event.code.slice(3).toLowerCase();
  else if (/^Digit\d$/.test(event.code)) key = event.code.slice(5);
  else if (/^F\d{1,2}$/.test(event.code)) key = event.code.toLowerCase();
  else key = NAMED_KEYS[event.code] || event.key.toLowerCase();
  const mods = [];
  if (event.ctrlKey) mods.push('ctrl');
  if (event.altKey) mods.push('alt');
  if (event.shiftKey) mods.push('shift');
  if (event.metaKey) mods.push('win');
  return [...mods, key].join('+');
}

function captureKey(event) {
  const plain = !event.ctrlKey && !event.altKey && !event.metaKey && !event.shiftKey;
  if (plain && (event.key === 'Escape' || event.key === 'Tab' || event.key === 'Enter')) return;
  event.preventDefault();
  const combo = comboFromEvent(event);
  if (!combo) return;
  pendingCombo = combo;
  $('hotkeyCapture').value = comboText(combo);
}

function clearHotkey() {
  pendingCombo = '';
  $('hotkeyCapture').value = '';
  $('hotkeyCapture').focus();
}

async function hotkeyDone() {
  const dialog = $('hotkeySheet');
  const key = dialog.dataset.key;
  if (pendingCombo === settings.hotkey[key]) { dialog.close(); return; }
  if (await save((draft) => { draft.hotkey[key] = pendingCombo; }, dialog)) dialog.close();
}

function syncPresetRows() {
  $('presetPercentRow').hidden = $('presetTransparent').getAttribute('aria-checked') !== 'true';
  $('presetOutlineRow').hidden = $('presetOutline').getAttribute('aria-checked') !== 'true';
}

function openPreset(index) {
  const dialog = $('presetSheet');
  const preset = settings.presets[index];
  dialog.dataset.index = String(index);
  $('presetSheetTitle').textContent = 'Preset ' + (index + 1);
  $('presetName').value = preset.name;
  $('presetColor').value = preset.color.toLowerCase();
  $('presetThickness').value = preset.thickness_px;
  $('presetPercent').max = String(choices.max_transparency);
  $('presetPercent').value = preset.transparency.percent;
  setSwitch($('presetTransparent'), preset.transparency.enabled);
  $('presetOutlinePx').value = preset.outline.thickness_px;
  setSwitch($('presetOutline'), preset.outline.enabled);
  syncPresetRows();
  dialog.showModal();
}

function numberIn(id, what, low, high) {
  const value = Number($(id).value);
  if ($(id).value === '' || Number.isNaN(value) || value < low || value > high) {
    throw new Error(what + ' must be from ' + low + ' to ' + high + '.');
  }
  return value;
}

async function presetDone() {
  const dialog = $('presetSheet');
  const index = Number(dialog.dataset.index);
  let preset;
  try {
    preset = {
      name: $('presetName').value.trim() || settings.presets[index].name,
      color: $('presetColor').value.toUpperCase(),
      thickness_px: numberIn('presetThickness', 'Thickness', 1, 120),
      transparency: {
        enabled: $('presetTransparent').getAttribute('aria-checked') === 'true',
        percent: Math.round(numberIn('presetPercent', 'Transparency', 0, choices.max_transparency)),
      },
      outline: {
        enabled: $('presetOutline').getAttribute('aria-checked') === 'true',
        thickness_px: numberIn('presetOutlinePx', 'Outline', 0, 12),
      },
    };
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) });
    return;
  }
  if (await save((draft) => { draft.presets[index] = preset; }, dialog)) dialog.close();
}

function openKeys() {
  const rows = Object.entries(settings.keys).map(([action, combo]) => {
    const row = document.createElement('div');
    row.className = 'row';
    const label = document.createElement('span');
    label.textContent = choices.key_labels[action] || action;
    const value = document.createElement('kbd');
    value.textContent = comboText(combo);
    row.append(label, value);
    return row;
  });
  const note = document.createElement('p');
  note.className = 'sheet-hint';
  note.textContent = 'These keys work only while drawing. They are set in config.json.';
  $('keysList').replaceChildren(...rows, note);
  $('keysSheet').showModal();
}

function bindSheets() {
  ['textSheet', 'hotkeySheet', 'presetSheet', 'keysSheet'].forEach((id) => wireClose($(id)));
  document.querySelectorAll('[data-text]').forEach((row) => row.addEventListener('click', () => openText(row)));
  document.querySelectorAll('[data-hotkey]').forEach((row) => row.addEventListener('click', () => openHotkey(row)));
  $('keysRow').addEventListener('click', openKeys);
  $('textSheetDone').addEventListener('click', textDone);
  $('textSheetInput').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); textDone(); } });
  $('textSheetBrowse').addEventListener('click', browseFolder);
  $('hotkeyCapture').addEventListener('keydown', captureKey);
  $('hotkeyClear').addEventListener('click', clearHotkey);
  $('hotkeySheetDone').addEventListener('click', hotkeyDone);
  $('presetSheetDone').addEventListener('click', presetDone);
  ['presetTransparent', 'presetOutline'].forEach((id) => {
    $(id).addEventListener('click', (event) => {
      event.preventDefault();
      setSwitch($(id), $(id).getAttribute('aria-checked') !== 'true');
      syncPresetRows();
    });
  });
}

// ----- display profiles ------------------------------------------------------------------

function showLayouts(data) {
  layouts = data.layouts;
  summaries = data.summaries;
  renderProfiles();
}

// Sends a change to the profiles; resolves true when the app took it.
async function sendLayouts(method, url, body, dialog, done) {
  try {
    showLayouts(await api(method, url, body));
    showToast(done);
    return true;
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) || undefined });
    return false;
  }
}

function profileRow(profile, index) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row';
  row.setAttribute('aria-haspopup', 'dialog');
  row.dataset.track = 'settings.profile';
  row.dataset.profile = String(index);
  const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  icon.setAttribute('class', 'icon settings-row-icon');
  icon.setAttribute('aria-hidden', 'true');
  icon.innerHTML = '<use href="#i-monitor"></use>';
  const text = document.createElement('span');
  text.className = 'settings-row-text';
  const label = document.createElement('span');
  label.className = 'settings-row-label';
  label.textContent = profile.name;
  const hint = document.createElement('span');
  hint.className = 'settings-row-hint';
  hint.textContent = summaries[index] || '';
  text.append(label, hint);
  const value = document.createElement('span');
  value.className = 'settings-row-value';
  value.textContent = comboText(profile.hotkey) || 'No hotkey';
  const chevron = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  chevron.setAttribute('class', 'icon settings-row-chevron');
  chevron.setAttribute('aria-hidden', 'true');
  chevron.innerHTML = '<use href="#i-chevron-right"></use>';
  row.append(icon, text, value, chevron);
  row.addEventListener('click', () => openProfile(index));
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
  $('profileSummary').textContent = profile ? 'Screens: ' + summaries[index] + '.' : '';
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
    $('profileSummary').textContent = 'Screens: ' + summaries[sheetIndex()] + '.';
  }
}

async function profileDelete() {
  if ($('profileDelete').dataset.armed !== 'true') { armDelete(true); return; }
  const dialog = $('profileSheet');
  const draft = structuredClone(layouts);
  draft.display_profiles.splice(sheetIndex(), 1);
  if (await sendLayouts('PUT', '/api/layouts', draft, dialog, 'Profile deleted')) dialog.close();
}

function captureProfileKey(event) {
  const plain = !event.ctrlKey && !event.altKey && !event.metaKey && !event.shiftKey;
  if (plain && (event.key === 'Escape' || event.key === 'Tab' || event.key === 'Enter')) return;
  event.preventDefault();
  const combo = comboFromEvent(event);
  if (!combo) return;
  profileCombo = combo;
  $('profileHotkey').value = comboText(combo);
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
  const count = Array.isArray(body && body.display_profiles) ? body.display_profiles.length : 0;
  await sendLayouts('PUT', '/api/layouts', body, null, 'Imported ' + count + ' display profile' + (count === 1 ? '' : 's'));
}

function bindProfiles() {
  wireClose($('profileSheet'));
  $('profileNewRow').addEventListener('click', () => openProfile(null));
  $('profileSheetDone').addEventListener('click', profileDone);
  $('profileName').addEventListener('keydown', (event) => { if (event.key === 'Enter') { event.preventDefault(); profileDone(); } });
  $('profileHotkey').addEventListener('keydown', captureProfileKey);
  $('profileHotkeyClear').addEventListener('click', () => { profileCombo = ''; $('profileHotkey').value = ''; });
  $('profileApply').addEventListener('click', profileApply);
  $('profileRecapture').addEventListener('click', profileRecapture);
  $('profileDelete').addEventListener('click', profileDelete);
  $('profileImportRow').addEventListener('click', () => $('profileImportFile').click());
  $('profileImportFile').addEventListener('change', importLayouts);
}

async function loadLayouts() {
  try {
    showLayouts(await api('GET', '/api/layouts'));
  } catch (err) {
    showToast('Could not read the display profiles: ' + err.message, 'error');
  }
}

// ----- theme, build line, start ----------------------------------------------------------

// Every pane's header carries the same toggle, so they all show the one theme.
function showTheme() {
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  document.querySelectorAll('[data-theme-toggle]').forEach((toggle) => {
    toggle.setAttribute('aria-label', dark ? 'Switch to light theme' : 'Switch to dark theme');
    toggle.querySelector('use').setAttribute('href', dark ? '#i-sun' : '#i-moon');
  });
}

function bindTheme() {
  showTheme();
  document.querySelectorAll('[data-theme-toggle]').forEach((toggle) => toggle.addEventListener('click', () => {
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try { localStorage.setItem(THEME_KEY, next); } catch (_) { /* a private window keeps it for this visit */ }
    showTheme();
  }));
}

// A deep link (#draw, #record, #screens, #general) opens that tab, so the tray and other apps can
// point at one; the address then follows the open tab. Any other hash keeps the stored tab.
function tabFromHash() {
  const name = decodeURIComponent(location.hash.slice(1));
  return name && document.querySelector('.tabs .tab[data-tab="' + CSS.escape(name) + '"]') ? name : null;
}

function bindTabs() {
  // Read before the nav opens its stored tab, whose onChange rewrites the address.
  const linked = tabFromHash();
  const nav = initNavTabs({
    storageKey: TAB_KEY,
    defaultTab: 'draw',
    onChange: (tab) => history.replaceState(null, '', '#' + tab),
  });
  if (linked && linked !== nav.getTab()) nav.setTab(linked);
  window.addEventListener('hashchange', () => {
    const tab = tabFromHash();
    if (tab && tab !== nav.getTab()) nav.setTab(tab);
  });
}

async function loadVersion() {
  try {
    const body = await api('GET', '/api/version');
    $('buildReadout').textContent = buildReadoutText(body.git_sha || 'unknown', body.built_at || '');
    $('aboutBuild').textContent = body.git_sha || 'unknown';
  } catch (_) {
    $('buildReadout').textContent = '';
    $('aboutBuild').textContent = 'unknown';
  }
  initRestartSheet({ fetchJson: restartFetch });
  initStartupUpdate();
  bindAutoUpdate($('autoUpdateRow'));
}

// The Access row says where Overmark can be opened from, in the server's own words.
async function loadAccess() {
  try {
    const access = await api('GET', '/api/access');
    $('accessHint').textContent = access.hint;
    restartToHttps = access.restart_to_https;
  } catch (_) { /* the row keeps its default line; the page already shows what failed */ }
}

// The restart sheet waits for the new build on this page's own origin. A restart that moves the
// server to HTTPS never answers there, so once the old one has gone quiet, open the new address.
async function restartFetch(url) {
  try {
    const data = await defaultFetchJson(url);
    silentSince = 0;
    return data;
  } catch (err) {
    if (restartToHttps && !err.status) {
      silentSince = silentSince || Date.now();
      if (Date.now() - silentSince >= FOLLOW_AFTER_MS) location.replace('https://' + location.host + '/');
    }
    throw err;
  }
}

// A stored password changes what the Access row says, so read it again after a save.
async function savePassword(url, body) {
  const answer = await defaultPostJson(url, body);
  if (answer.status === 200) await loadAccess();
  return answer;
}

async function loadDevices() {
  try {
    const query = '?ffmpeg_path=' + encodeURIComponent(settings.recording.ffmpeg_path || '');
    devices = await api('GET', '/api/devices' + query);
    render();
  } catch (err) {
    showToast('Could not list screens and audio devices: ' + err.message, 'error');
  }
}

async function start() {
  bindTabs();
  bindTheme();
  bindTextSize($('textSizeControl'), APP);
  bindInline();
  bindSheets();
  bindProfiles();
  try {
    const data = await api('GET', '/api/settings');
    settings = data.settings;
    choices = data.choices;
    $('awakeInterval').min = String(choices.min_interval_s);
    $('awakeInterval').max = String(choices.max_interval_s);
    $('awakeDistance').max = String(choices.max_distance_px);
    $('bitrateInput').max = String(choices.max_bitrate_kbps);
    render();
  } catch (err) {
    showToast('Could not read the settings: ' + err.message, 'error', { ms: 0 });
  }
  $('settingsBody').removeAttribute('aria-busy');
  loadVersion();
  loadAccess();
  bindSecuritySettings($('securityPasswordRow'), {
    fetchJson: (url) => api('GET', url),
    postJson: savePassword,
    restart: openRestartSheet,
  });
  if (settings) {
    loadDevices();
    loadLayouts();
  }
}

start();
