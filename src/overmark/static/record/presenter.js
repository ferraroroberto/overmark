// The Record tab's presenter panes and share-safe sweep: the cue card's sheet, the sweep's rule
// list and its sheet, and the Run and Undo rows with the last sweep's outcome. The cues and the
// rules are settings, so they are saved through app.js's save(); a run goes to /api/sweep.

import { showToast } from '/static/_vendored/surfaces/toast/toast.js';
import { $, api, glyph, sheetToast, wireClose } from '/static/common.js';

const STATUS_TEXT = { done: 'Done', skipped: 'Skipped', failed: 'Failed' };
const ANY_TITLE = '*';

let host = null; // { settings(), choices(), save(change, dialog) } from app.js

function ruleLabel(rule) {
  if (rule.action === 'hide_desktop_icons') return 'Hide the desktop icons';
  return 'Minimise ' + rule.program + (rule.title === ANY_TITLE ? '' : ' ("' + rule.title + '")');
}

// ----- rendering -------------------------------------------------------------------------

function firstLine(text) {
  const line = text.split('\n')[0];
  return text.includes('\n') ? line + ' …' : line;
}

export function renderPresenter(settings, choices) {
  const cues = settings.presenter.cues;
  $('cuesValue').textContent = cues ? firstLine(cues) : 'Empty';
  $('cuesValue').title = cues;
  const list = $('sweepList');
  list.querySelectorAll('[data-rule]').forEach((row) => row.remove());
  $('sweepNewRow').before(...settings.sweep.rules.map(ruleRow));
  $('sweepNewRow').hidden = settings.sweep.rules.length >= choices.max_sweep_rules;
}

function ruleRow(rule, index) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row';
  row.setAttribute('aria-haspopup', 'dialog');
  row.dataset.track = 'settings.sweep-rule';
  row.dataset.rule = String(index);
  const text = document.createElement('span');
  text.className = 'settings-row-text';
  const label = document.createElement('span');
  label.className = 'settings-row-label';
  label.textContent = ruleLabel(rule);
  const hint = document.createElement('span');
  hint.className = 'settings-row-hint';
  text.append(label, hint);
  let icon = 'square';
  if (rule.action === 'hide_desktop_icons') {
    icon = 'monitor';
    hint.textContent = 'Until Undo, or until Overmark quits';
  } else {
    hint.textContent = rule.title === ANY_TITLE ? 'Every window' : 'Windows titled like ' + rule.title;
  }
  row.append(glyph('icon settings-row-icon', icon), text, glyph('icon settings-row-chevron', 'chevron-right'));
  row.addEventListener('click', () => openRule(index));
  return row;
}

function showOutcomes(rules) {
  $('sweepResult').hidden = false;
  $('sweepOutcomes').replaceChildren(...rules.map((rule) => {
    const item = document.createElement('li');
    item.className = 'scene-outcome';
    item.dataset.status = rule.status;
    const what = document.createElement('span');
    what.textContent = rule.rule;
    const status = document.createElement('span');
    status.className = 'scene-outcome-status';
    status.textContent = STATUS_TEXT[rule.status] + (rule.reason ? ': ' + rule.reason : '');
    item.append(what, status);
    return item;
  }));
}

// ----- run and undo ----------------------------------------------------------------------

async function busy(row, work) {
  row.setAttribute('aria-busy', 'true');
  row.disabled = true;
  try {
    await work();
  } catch (err) {
    showToast(err.message, 'error');
  } finally {
    row.removeAttribute('aria-busy');
    row.disabled = false;
  }
}

function runSweep() {
  return busy($('sweepRunRow'), async () => {
    const answer = await api('POST', '/api/sweep');
    showOutcomes(answer.rules);
    showToast(answer.headline);
  });
}

function undoSweep() {
  return busy($('sweepUndoRow'), async () => {
    const answer = await api('POST', '/api/sweep/undo');
    showToast(answer.headline);
  });
}

// ----- the cue card sheet ----------------------------------------------------------------

function openCues() {
  const max = host.choices().max_cue_chars;
  $('cueText').value = host.settings().presenter.cues;
  $('cueText').maxLength = max;
  $('cueHint').textContent = 'Shown on the cue card as written, up to ' + max + ' characters.';
  $('cueSheet').showModal();
  $('cueText').focus();
}

async function cuesDone() {
  const dialog = $('cueSheet');
  const text = $('cueText').value.trim();
  if (text === host.settings().presenter.cues) { dialog.close(); return; }
  if (await host.save((draft) => { draft.presenter.cues = text; }, dialog)) dialog.close();
}

// ----- the rule sheet --------------------------------------------------------------------

function syncRuleRows() {
  const minimise = $('ruleAction').value === 'minimize';
  $('ruleProgramRow').hidden = !minimise;
  $('ruleTitleRow').hidden = !minimise;
  $('ruleHint').textContent = minimise
    ? 'The program is its file name. * matches any text: a title of * takes every window of the program.'
    : 'The icons come back with Undo, and when Overmark quits.';
}

function armDelete(armed) {
  const button = $('ruleDelete');
  button.dataset.armed = armed ? 'true' : '';
  button.lastChild.textContent = armed ? 'Click again to delete' : 'Delete';
}

// index null opens the sheet for a new rule.
function openRule(index) {
  const dialog = $('ruleSheet');
  const rule = index === null ? null : host.settings().sweep.rules[index];
  dialog.dataset.index = index === null ? '' : String(index);
  $('ruleSheetTitle').textContent = rule ? 'Rule ' + (index + 1) : 'New rule';
  $('ruleAction').value = rule ? rule.action : 'minimize';
  $('ruleProgram').value = rule && rule.program ? rule.program : '';
  $('ruleTitle').value = rule && rule.title ? rule.title : ANY_TITLE;
  $('ruleExisting').hidden = !rule;
  armDelete(false);
  syncRuleRows();
  dialog.showModal();
}

function ruleIndex() {
  const value = $('ruleSheet').dataset.index;
  return value === '' ? null : Number(value);
}

async function ruleDone() {
  const dialog = $('ruleSheet');
  const action = $('ruleAction').value;
  const rule = action === 'minimize'
    ? { action, program: $('ruleProgram').value.trim(), title: $('ruleTitle').value.trim() || ANY_TITLE }
    : { action };
  if (action === 'minimize' && !rule.program) {
    showToast('Name the program, for example outlook.exe.', 'error', { host: sheetToast(dialog) });
    return;
  }
  const index = ruleIndex();
  const before = index === null ? null : host.settings().sweep.rules[index];
  if (before && JSON.stringify(before) === JSON.stringify(rule)) { dialog.close(); return; }
  const change = (draft) => {
    if (index === null) draft.sweep.rules.push(rule);
    else draft.sweep.rules[index] = rule;
  };
  if (await host.save(change, dialog)) dialog.close();
}

async function ruleDelete() {
  if ($('ruleDelete').dataset.armed !== 'true') { armDelete(true); return; }
  const dialog = $('ruleSheet');
  const index = ruleIndex();
  if (await host.save((draft) => { draft.sweep.rules.splice(index, 1); }, dialog)) dialog.close();
}

export function bindPresenter(app) {
  host = app;
  ['cueSheet', 'ruleSheet'].forEach((id) => wireClose($(id)));
  $('cuesRow').addEventListener('click', openCues);
  $('cueSheetDone').addEventListener('click', cuesDone);
  $('sweepRunRow').addEventListener('click', runSweep);
  $('sweepUndoRow').addEventListener('click', undoSweep);
  $('sweepNewRow').addEventListener('click', () => openRule(null));
  $('ruleAction').addEventListener('change', syncRuleRows);
  $('ruleSheetDone').addEventListener('click', ruleDone);
  $('ruleDelete').addEventListener('click', ruleDelete);
  ['ruleProgram', 'ruleTitle'].forEach((id) => $(id).addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); ruleDone(); }
  }));
}
