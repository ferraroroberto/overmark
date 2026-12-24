// The settings page's shared helpers: element lookup, the JSON API with its sign-in, the
// hotkey spelling and capture, the sprite glyphs and the sheets' close and toast hooks. app.js,
// layouts.js, scenes.js, presenter.js and actions.js import them.

import { requestSignIn } from '/static/_vendored/access/sign-in/sign-in.js';

export const $ = (id) => document.getElementById(id);

const MODIFIERS = ['Control', 'Alt', 'Shift', 'Meta', 'OS'];
// A key's physical position (event.code) to the name a combo spells it with, so a combo means the
// same key on every keyboard layout. keymap.py's NAMED_KEYS holds the same names.
const NAMED_KEYS = {
  Space: 'space', Pause: 'pause', Insert: 'insert', Home: 'home', End: 'end',
  ArrowLeft: 'left', ArrowUp: 'up', ArrowRight: 'right', ArrowDown: 'down',
  PrintScreen: 'printscreen', Escape: 'esc', NumpadEnter: 'enter',
};
for (const code of [
  'Backspace', 'Tab', 'Enter', 'CapsLock', 'PageUp', 'PageDown', 'Delete', 'ContextMenu',
  'NumLock', 'ScrollLock', 'Semicolon', 'Equal', 'Comma', 'Minus', 'Period', 'Slash',
  'Backquote', 'BracketLeft', 'Backslash', 'BracketRight', 'Quote', 'IntlBackslash',
  'NumpadMultiply', 'NumpadAdd', 'NumpadSubtract', 'NumpadDecimal', 'NumpadDivide',
  'Numpad0', 'Numpad1', 'Numpad2', 'Numpad3', 'Numpad4', 'Numpad5', 'Numpad6', 'Numpad7',
  'Numpad8', 'Numpad9',
]) NAMED_KEYS[code] = code.toLowerCase();

// What a key without a printable character is called on the page, and the character each
// punctuation key shows until the layout answers.
const KEY_LABELS = {
  pageup: 'Page Up', pagedown: 'Page Down', capslock: 'Caps Lock', numlock: 'Num Lock',
  scrolllock: 'Scroll Lock', contextmenu: 'Menu', intlbackslash: '<',
  semicolon: ';', equal: '=', comma: ',', minus: '-', period: '.', slash: '/', backquote: '`',
  bracketleft: '[', backslash: '\\', bracketright: ']', quote: "'",
  numpadmultiply: 'Numpad *', numpadadd: 'Numpad +', numpadsubtract: 'Numpad -',
  numpaddecimal: 'Numpad .', numpaddivide: 'Numpad /',
};
const LAYOUT_KEYS = {
  semicolon: 'Semicolon', equal: 'Equal', comma: 'Comma', minus: 'Minus', period: 'Period',
  slash: 'Slash', backquote: 'Backquote', bracketleft: 'BracketLeft', backslash: 'Backslash',
  bracketright: 'BracketRight', quote: 'Quote', intlbackslash: 'IntlBackslash',
};

// The keyboard layout's own characters (Chromium only); until it answers, or without it, the
// punctuation keys show their US character.
let layoutMap = null;
if (navigator.keyboard && navigator.keyboard.getLayoutMap) {
  navigator.keyboard.getLayoutMap().then((map) => {
    layoutMap = map;
    document.querySelectorAll('[data-combo]').forEach((el) => showCombo(el, el.dataset.combo, el.dataset.none));
  }).catch(() => {});
}

function keyText(key) {
  const printed = layoutMap && LAYOUT_KEYS[key] && layoutMap.get(LAYOUT_KEYS[key]);
  if (!key) return '';
  if (printed) return printed.toUpperCase();
  if (KEY_LABELS[key]) return KEY_LABELS[key];
  if (/^numpad\d$/.test(key)) return 'Numpad ' + key.slice(6);
  return key.length === 1 ? key.toUpperCase() : key[0].toUpperCase() + key.slice(1);
}

// Another device signs in once; the server answers with a session cookie, which this page's calls
// and the vendored footer's send on their own, so the sheet has no token to keep.
function signIn() {
  return requestSignIn({
    endpoint: '/api/login',
    hint: 'Enter the password to change these settings.',
    onToken: () => {},
  });
}

export async function api(method, url, body) {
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

export function comboText(combo) {
  if (!combo) return '';
  const parts = combo.split('+');
  const key = parts.pop();
  return [...parts.map((part) => part[0].toUpperCase() + part.slice(1)), keyText(key)].join(' + ');
}

// The combos that type a character on this keyboard (AltGr), combo to the reason; the app sends
// them with the settings and the layouts, whichever the page reads first.
let blocked = {};

// A hotkey row's value: the combo, or `none` when there is none. A saved combo the keyboard
// cannot take shows as needing a new key (the app never rebinds it), the reason on hover.
export function showCombo(el, combo, none) {
  const reason = blocked[combo];
  el.dataset.combo = combo || '';
  el.dataset.none = none;
  el.textContent = reason ? 'Needs a new key' : comboText(combo) || none;
  el.title = reason || '';
  if (reason) el.dataset.tone = 'attention'; else delete el.dataset.tone;
}

export function setBlocked(map) {
  blocked = map || {};
  document.querySelectorAll('[data-combo]').forEach((el) => showCombo(el, el.dataset.combo, el.dataset.none));
}

// The combination a key press makes, in config.json's spelling, or '' for a modifier alone.
export function comboFromEvent(event) {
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

// A key press in a sheet's hotkey box: the combination it makes goes to set(); Escape, Tab and
// Enter alone keep their usual job.
function takeHotkey(event, set) {
  const plain = !event.ctrlKey && !event.altKey && !event.metaKey && !event.shiftKey;
  if (plain && (event.key === 'Escape' || event.key === 'Tab' || event.key === 'Enter')) return;
  event.preventDefault();
  const combo = comboFromEvent(event);
  if (combo) set(combo);
}

// Windows gives a browser only the release of Print Screen, so the box listens for both.
export function captureHotkey(box, set) {
  box.addEventListener('keydown', (event) => { if (event.code !== 'PrintScreen') takeHotkey(event, set); });
  box.addEventListener('keyup', (event) => { if (event.code === 'PrintScreen') takeHotkey(event, set); });
}

export function glyph(className, name) {
  const icon = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  icon.setAttribute('class', className);
  icon.setAttribute('aria-hidden', 'true');
  icon.innerHTML = '<use href="#i-' + name + '"></use>';
  return icon;
}

export function sheetToast(dialog) {
  return dialog ? dialog.querySelector('.sheet-toast') : null;
}

export function wireClose(dialog) {
  dialog.querySelectorAll('[data-close]').forEach((btn) => btn.addEventListener('click', () => dialog.close()));
}
