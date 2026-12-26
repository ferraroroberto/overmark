// The Actions tab: the toolbar's Drawing, Recording and Screen groups. A row runs its action on
// this PC as its key would; each group's sheet picks which actions the toolbar menu and this page
// show, and in what order. The choice is a setting, so it is saved through app.js's save().

import { setSwitch } from '/static/_vendored/controls/switch/switch.js';
import { showToast } from '/static/_vendored/surfaces/toast/toast.js';
import { $, api, glyph, sheetToast, wireClose } from '/static/common.js';

let host = null; // { save(change, dialog) } from app.js
let groups = []; // the last groups the app listed
let draft = []; // the open sheet's rows: { key, name, shown }

function span(className, text) {
  const el = document.createElement('span');
  el.className = className;
  el.textContent = text;
  return el;
}

function actionRow(item) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row action-row';
  row.dataset.action = item.key;
  row.dataset.track = 'settings.action-run';
  row.title = item.name + ' (' + item.keys + ')' + (item.unavailable ? '\n' + item.unavailable : '');
  const text = span('settings-row-text', '');
  text.append(span('settings-row-label', item.name));
  if (item.unavailable) text.append(span('settings-row-hint', item.unavailable));
  row.append(glyph('icon settings-row-icon', item.icon), text, span('settings-row-value', item.keys));
  row.addEventListener('click', () => run(item));
  return row;
}

function chooseRow(group) {
  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'settings-row';
  row.setAttribute('aria-haspopup', 'dialog');
  row.dataset.choose = group.id;
  row.dataset.track = 'settings.action-choose';
  const hidden = group.items.filter((item) => !item.shown).length;
  row.append(
    glyph('icon settings-row-icon', 'sliders-horizontal'),
    span('settings-row-label', 'Choose and order'),
    span('settings-row-value', hidden ? hidden + ' hidden' : 'All shown'),
    glyph('icon settings-row-chevron', 'chevron-right'),
  );
  row.addEventListener('click', () => openSheet(group));
  return row;
}

function render() {
  $('actionGroups').replaceChildren(...groups.flatMap((group) => {
    const heading = document.createElement('h2');
    heading.className = 'settings-group-label';
    heading.id = 'groupActions-' + group.id;
    heading.textContent = group.label;
    const card = document.createElement('section');
    card.className = 'card settings-group';
    card.dataset.group = group.id;
    card.dataset.surface = 'actions.group';
    card.setAttribute('aria-labelledby', heading.id);
    card.append(...group.items.filter((item) => item.shown).map(actionRow), chooseRow(group));
    return [heading, card];
  }));
}

export async function loadActions() {
  try {
    groups = (await api('GET', '/api/actions')).groups;
    render();
  } catch (err) {
    showToast('Could not list the actions: ' + err.message, 'error');
  }
}

async function run(item) {
  try {
    await api('POST', '/api/actions/' + encodeURIComponent(item.key) + '/run');
    showToast('Ran ' + item.name);
  } catch (err) {
    showToast(err.message, 'error');
  }
  loadActions(); // what can run now may have changed
}

// ----- choose and order ------------------------------------------------------------------

function moveButton(index, delta, name) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'icon-button';
  button.setAttribute('aria-label', (delta < 0 ? 'Move up ' : 'Move down ') + name);
  button.dataset.track = 'settings.action-move';
  button.disabled = index + delta < 0 || index + delta >= draft.length;
  button.append(glyph('icon', delta < 0 ? 'arrow-up' : 'arrow-down'));
  button.addEventListener('click', () => {
    const [moved] = draft.splice(index, 1);
    draft.splice(index + delta, 0, moved);
    renderSheet();
  });
  return button;
}

function sheetRow(entry, index) {
  const row = document.createElement('div');
  row.className = 'row action-choice';
  row.dataset.action = entry.key;
  const toggle = document.createElement('button');
  toggle.type = 'button';
  toggle.className = 'toggle';
  toggle.setAttribute('role', 'switch');
  toggle.setAttribute('aria-label', 'Show ' + entry.name);
  toggle.dataset.track = 'settings.action-show';
  toggle.append(span('knob', ''), span('toggle-label', 'OFF'));
  setSwitch(toggle, entry.shown);
  toggle.addEventListener('click', () => {
    entry.shown = !entry.shown;
    setSwitch(toggle, entry.shown);
  });
  row.append(span('action-choice-name', entry.name), moveButton(index, -1, entry.name),
    moveButton(index, 1, entry.name), toggle);
  return row;
}

function renderSheet() {
  $('actionSheetList').replaceChildren(...draft.map(sheetRow));
}

function openSheet(group) {
  const dialog = $('actionSheet');
  dialog.dataset.group = group.id;
  $('actionSheetTitle').textContent = group.label + ' actions';
  draft = group.items.map(({ key, name, shown }) => ({ key, name, shown }));
  renderSheet();
  dialog.showModal();
}

async function done() {
  const dialog = $('actionSheet');
  const choice = {
    order: draft.map((entry) => entry.key),
    hidden: draft.filter((entry) => !entry.shown).map((entry) => entry.key),
  };
  if (await host.save((settings) => { settings.menus[dialog.dataset.group] = choice; }, dialog)) {
    dialog.close();
  }
}

// Every action shown, in the app's own order.
async function reset() {
  const dialog = $('actionSheet');
  if (await host.save((settings) => { settings.menus[dialog.dataset.group] = { order: [], hidden: [] }; }, dialog)) {
    dialog.close();
  }
}

export function bindActions(callbacks) {
  host = callbacks;
  wireClose($('actionSheet'));
  $('actionSheetDone').addEventListener('click', done);
  $('actionSheetReset').addEventListener('click', reset);
}
