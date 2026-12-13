// The settings page's shared helpers: element lookup, the JSON API with its sign-in, the
// hotkey spelling and the sheets' close and toast hooks. app.js and layouts.js import them.

import { requestSignIn } from '/static/_vendored/sign-in/sign-in.js';

export const $ = (id) => document.getElementById(id);

const MODIFIERS = ['Control', 'Alt', 'Shift', 'Meta', 'OS'];
const NAMED_KEYS = {
  Space: 'space', Pause: 'pause', Insert: 'insert', Home: 'home', End: 'end',
  ArrowLeft: 'left', ArrowUp: 'up', ArrowRight: 'right', ArrowDown: 'down',
};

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
  return combo ? combo.split('+').map((part) => part.length === 1 ? part.toUpperCase() : part[0].toUpperCase() + part.slice(1)).join(' + ') : '';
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

export function sheetToast(dialog) {
  return dialog ? dialog.querySelector('.sheet-toast') : null;
}

export function wireClose(dialog) {
  dialog.querySelectorAll('[data-close]').forEach((btn) => btn.addEventListener('click', () => dialog.close()));
}
