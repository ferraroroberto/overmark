// The General tab's settings file: export every setting and layout, import such a file after
// the sheet says what it replaces, and undo the last import. The app checks the whole file
// before it changes anything; a refusal is shown here and nothing has changed.

import { showToast } from '/static/_vendored/surfaces/toast/toast.js';
import { $, api, sheetToast, wireClose } from '/static/common.js';

const DONE_KEY = 'overmark.settings-file-done';
let pending = null;


function when(stamp) {
  const date = stamp ? new Date(stamp) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleString() : '';
}

function line(text) {
  const p = document.createElement('p');
  p.className = 'sheet-hint';
  p.textContent = text;
  return p;
}

function layoutLine(part) {
  const what = part.label.toLowerCase();
  if (part.now === part.incoming && !part.changed) return part.label + ': ' + part.now + ', as they are';
  return part.label + ': ' + part.now + ' now, ' + part.incoming + ' in the file (' + what + ' are replaced)';
}

function showSummary(summary) {
  const lines = [];
  const stamp = when(summary.exported_at);
  if (stamp) lines.push(line('Exported ' + stamp + '.'));
  if (summary.unchanged) {
    lines.push(line('Nothing in this file differs from the settings now.'));
  } else {
    lines.push(line(summary.settings_changed.length
      ? 'Settings that change: ' + summary.settings_changed.join(', ') + '.'
      : 'No settings change.'));
    summary.layouts.forEach((part) => lines.push(line(layoutLine(part))));
    lines.push(line('Overmark keeps the settings you have now, so you can undo this once.'));
  }
  $('settingsFileSummary').replaceChildren(...lines);
  $('settingsFileApply').hidden = summary.unchanged;
}

async function chosen() {
  const input = $('settingsFileInput');
  const file = input.files && input.files[0];
  input.value = '';
  if (!file) return;
  try {
    pending = JSON.parse(await file.text());
  } catch (_) {
    showToast(file.name + ' is not a JSON file.', 'error');
    return;
  }
  try {
    showSummary(await api('POST', '/api/settings-file/check', pending));
  } catch (err) {
    pending = null;
    showToast(err.message, 'error');
    return;
  }
  $('settingsFileSheet').showModal();
}

// The page shows every setting from what it read at load, so it starts over from the app's.
function reloadWith(message) {
  sessionStorage.setItem(DONE_KEY, message);
  location.reload();
}

async function apply() {
  const dialog = $('settingsFileSheet');
  try {
    const answer = await api('POST', '/api/settings-file/import', pending);
    if (answer.imported) reloadWith('Settings imported. Undo it from the settings file group.');
    else { dialog.close(); showToast('Nothing differed, so nothing changed.'); }
  } catch (err) {
    showToast(err.message, 'error', { host: sheetToast(dialog) || undefined });
  }
}

async function undo() {
  try {
    await api('POST', '/api/settings-file/undo');
    reloadWith('The settings before the import are back.');
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function showUndo() {
  try {
    const state = await api('GET', '/api/settings-file');
    const stamp = state.undo ? when(state.undo.saved_at) : '';
    $('settingsFileUndoRow').hidden = !state.undo;
    $('settingsFileUndoHint').textContent = stamp
      ? 'Brings back the settings kept on ' + stamp
      : 'Brings back the settings kept before the last import';
  } catch (_) {
    $('settingsFileUndoRow').hidden = true;
  }
}

export function bindSettingsFile() {
  wireClose($('settingsFileSheet'));
  $('settingsFileImportRow').addEventListener('click', () => $('settingsFileInput').click());
  $('settingsFileInput').addEventListener('change', chosen);
  $('settingsFileApply').addEventListener('click', apply);
  $('settingsFileUndoRow').addEventListener('click', undo);
  const done = sessionStorage.getItem(DONE_KEY);
  if (done) {
    sessionStorage.removeItem(DONE_KEY);
    showToast(done);
  }
  showUndo();
}

