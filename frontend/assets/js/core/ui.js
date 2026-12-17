// ui.js - shared page shell (header, navigation, data-status pill, theme),
// a safe DOM builder, number formats, toasts, segmented controls, sortable
// tables and a loader that waits for the price download when needed.

import { ApiError, get } from './api.js';

// --------------------------------------------------------------- DOM builder
// h('div', {class: 'x', onclick: fn}, 'text', childNode) - text is always set
// with textContent (never innerHTML), so data can't inject HTML.
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style' && typeof v === 'object') {
      for (const [prop, val] of Object.entries(v)) {
        if (prop.startsWith('--')) el.style.setProperty(prop, val);
        else el.style[prop] = val;
      }
    } else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }
export const params = () => new URLSearchParams(location.search);

// ------------------------------------------------------------------ formats
export const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
// values that round to zero print as 0 (never "-0.0%")
export const roundTo = (v, d) => { const k = 10 ** d; const r = Math.round(v * k) / k; return r === 0 ? 0 : r; };
export function num(v, d = 2) {
  if (!isNum(v)) return '—';
  return roundTo(v, d).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
}
// fraction -> "12.3%"
export function pct(v, { d = 1, sign = false } = {}) {
  if (!isNum(v)) return '—';
  const r = roundTo(v * 100, d);
  return `${sign && r > 0 ? '+' : ''}${r.toFixed(d)}%`;
}
export const pctS = (v, d = 1) => pct(v, { d, sign: true });
export function bp(v) { return isNum(v) ? `${v > 0 ? '+' : ''}${Math.round(v * 100)} bp` : '—'; }
// money: US dollars or Indian rupees (₹12,34,567 grouping; lakh / crore when compact)
export function money(v, { currency = 'USD', compact = false, d = 2, sign = false } = {}) {
  if (!isNum(v)) return '—';
  const s = sign && v > 0 ? '+' : '';
  if (currency === 'INR') {
    const a = Math.abs(v);
    if (compact && a >= 1e7) return `${s}${v < 0 ? '−' : ''}₹${(a / 1e7).toFixed(2)} Cr`;
    if (compact && a >= 1e5) return `${s}${v < 0 ? '−' : ''}₹${(a / 1e5).toFixed(2)} L`;
    return s + new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
  }
  if (compact && Math.abs(v) >= 1e4) {
    return s + new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', notation: 'compact', maximumFractionDigits: 1 }).format(v);
  }
  return s + new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
}
export const usdM = (v, sign = false) => money(v, { compact: true, sign });
export const dirClass = (v) => (!isNum(v) || v === 0 ? '' : v > 0 ? 'up' : 'down');
export const arrow = (v) => (!isNum(v) || v === 0 ? '' : v > 0 ? '▲ ' : '▼ ');
// a signed change with arrow + color (color is never the only cue)
export function delta(v, { d = 1, kind = 'pct' } = {}) {
  if (!isNum(v)) return h('span', { class: 'muted' }, '—');
  const r = kind === 'pct' ? roundTo(v, d + 2) : roundTo(v, d);
  const text = kind === 'pct' ? pct(Math.abs(r), { d }) : kind === 'bp' ? `${Math.abs(Math.round(r * 100))} bp` : num(Math.abs(r), d);
  return h('span', { class: `nowrap ${dirClass(r)}` }, arrow(r), r < 0 ? '−' : r > 0 ? '+' : '', text);
}
export function dateLabel(iso, opts = { month: 'short', day: 'numeric', year: 'numeric' }) {
  if (!iso) return '—';
  return new Date(iso.length === 10 ? `${iso}T12:00:00` : iso).toLocaleDateString('en-US', opts);
}
export const ticker = (sym) => (sym || '').replace(/\.NS$/, '');

// ------------------------------------------------------------------- toasts
export function toast(message, type = 'info', ms = 4500) {
  let box = $('.toasts');
  if (!box) { box = h('div', { class: 'toasts', role: 'status', 'aria-live': 'polite' }); document.body.append(box); }
  const t = h('div', { class: `toast ${type}` }, message);
  box.append(t);
  setTimeout(() => t.remove(), ms);
}
export function errorToast(err) { toast(err && err.message ? err.message : String(err), 'error', 7000); }

// --------------------------------------------------------------- UI pieces
export function tile(label, value, foot, { cls = '', title } = {}) {
  return h('div', { class: 'tile', title }, h('div', { class: 'label' }, label),
    h('div', { class: `value num ${cls}` }, value), foot ? h('div', { class: 'foot' }, foot) : null);
}
export function pill(text, cls = '') { return h('span', { class: `pill ${cls}` }, text); }
// segmented control: options [[value, label]], returns {el, set(value)}
export function seg(options, value, onChange, { label } = {}) {
  const el = h('div', { class: 'seg', role: 'group', 'aria-label': label || 'Options' });
  const buttons = options.map(([v, text, title]) => {
    const b = h('button', { type: 'button', title, 'aria-pressed': String(v === value), class: v === value ? 'active' : '' }, text);
    b.addEventListener('click', () => { set(v); onChange(v); });
    return [v, b];
  });
  function set(v) {
    value = v;
    buttons.forEach(([bv, b]) => { b.classList.toggle('active', bv === v); b.setAttribute('aria-pressed', String(bv === v)); });
  }
  el.append(...buttons.map(([, b]) => b));
  return { el, set, get: () => value };
}
export function debounce(fn, ms = 350) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

// ---------------------------------------------------------- sortable table
// columns: [{key, label, align:'r', render(row) -> Node|string, sort(row) -> value, sortable}]
export function dataTable(container, columns, { rowKey = 'symbol', onRowClick, empty = 'Nothing here yet.', compact = false } = {}) {
  let rows = [];
  let sortKey = null;
  let sortDir = -1;
  const table = h('table', { class: `data ${compact ? 'compact' : ''}` });
  const thead = h('thead');
  const tbody = h('tbody');
  table.append(thead, tbody);
  clear(container).append(h('div', { class: 'table-wrap' }, table));
  function header() {
    clear(thead).append(h('tr', {}, ...columns.map((c) => {
      const th = h('th', { class: `${c.align === 'r' ? 'r' : ''} ${c.sortable === false ? '' : 'sortable'}`, scope: 'col', title: c.title }, c.label);
      if (sortKey === c.key) th.append(h('span', { class: 'arrow' }, sortDir > 0 ? '▲' : '▼'));
      if (c.sortable !== false) {
        th.tabIndex = 0;
        const go = () => { sortDir = sortKey === c.key ? -sortDir : (c.align === 'r' ? -1 : 1); sortKey = c.key; render(); };
        th.addEventListener('click', go);
        th.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
      }
      return th;
    })));
  }
  function sorted() {
    if (!sortKey) return rows;
    const col = columns.find((c) => c.key === sortKey);
    const val = col && col.sort ? col.sort : (r) => r[sortKey];
    return [...rows].sort((a, b) => {
      const x = val(a); const y = val(b);
      if (x === y) return 0;
      if (x === null || x === undefined || Number.isNaN(x)) return 1;
      if (y === null || y === undefined || Number.isNaN(y)) return -1;
      return (x > y ? 1 : -1) * sortDir;
    });
  }
  function render() {
    header();
    clear(tbody);
    const all = sorted();
    if (!all.length) tbody.append(h('tr', {}, h('td', { colspan: columns.length, class: 'muted', style: { textAlign: 'center', padding: '24px' } }, empty)));
    for (const r of all) {
      const tr = h('tr', { class: `${onRowClick ? 'click' : ''} ${r._current ? 'current' : ''}`, dataset: { key: r[rowKey] ?? '' } });
      if (onRowClick) {
        tr.tabIndex = 0;
        tr.addEventListener('click', (e) => { if (!e.target.closest('button, a, input, select')) onRowClick(r); });
        tr.addEventListener('keydown', (e) => { if (e.key === 'Enter') onRowClick(r); });
      }
      for (const c of columns) {
        const v = c.render ? c.render(r) : r[c.key];
        tr.append(h('td', { class: c.align === 'r' ? 'r' : '' }, v instanceof Node ? v : (v ?? '—')));
      }
      tbody.append(tr);
    }
  }
  return { set(newRows) { rows = newRows || []; render(); }, sortBy(key, dir = -1) { sortKey = key; sortDir = dir; render(); } };
}

// --------------------------------------------------------------------- theme
const THEME_KEY = 'alphafunds-theme';
function storedTheme() { try { return localStorage.getItem(THEME_KEY); } catch { return null; } }
export function currentTheme() {
  return document.documentElement.getAttribute('data-theme') || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
}
function setTheme(t) {
  document.documentElement.setAttribute('data-theme', t);
  try { localStorage.setItem(THEME_KEY, t); } catch { /* private mode */ }
  window.dispatchEvent(new Event('themechange'));
}
(() => { const t = storedTheme(); if (t === 'light' || t === 'dark') document.documentElement.setAttribute('data-theme', t); })();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
  if (!storedTheme()) window.dispatchEvent(new Event('themechange'));
});

// --------------------------------------------------------------- page shell
const NAV = [
  ['fund', 'Fund', '/'],
  ['macro', 'Macro', '/macro.html'],
  ['equity', 'Long/Short', '/equity.html'],
  ['quant', 'Quant', '/quant.html'],
  ['options', 'Options', '/options.html'],
  ['trades', 'Legendary trades', '/trades.html'],
  ['playbook', 'Playbook', '/playbook.html'],
];
let STATUS = null;
const statusListeners = new Set();
export const dataStatus = () => STATUS;
export function onStatus(fn) { statusListeners.add(fn); if (STATUS) fn(STATUS); return () => statusListeners.delete(fn); }

export function initShell(page) {
  const themeIcon = () => (currentTheme() === 'dark' ? '☀' : '☾');
  const themeBtn = h('button', { class: 'icon-btn', 'aria-label': 'Switch light / dark theme', title: 'Switch light / dark theme',
    onclick: () => { setTheme(currentTheme() === 'dark' ? 'light' : 'dark'); themeBtn.textContent = themeIcon(); } }, themeIcon());
  const header = h('header', { class: 'topbar' },
    h('div', { class: 'topbar-inner' },
      h('a', { class: 'brand', href: '/', 'aria-label': 'Alphafunds home' }, h('span', { class: 'brand-mark', 'aria-hidden': 'true' }, 'α'), 'Alphafunds'),
      h('nav', { class: 'nav', 'aria-label': 'Main' }, ...NAV.map(([id, label, href]) =>
        h('a', { href, class: id === page ? 'active' : '', 'aria-current': id === page ? 'page' : null }, label))),
      h('div', { class: 'topbar-right' },
        h('span', { class: 'status-pill', id: 'dataPill', title: 'Market data' }, h('span', { class: 'dot', id: 'dataDot' }), h('span', { id: 'dataText' }, 'Connecting…')),
        themeBtn)));
  document.body.prepend(header);
  const foot = h('footer', { class: 'footer wrap' },
    'Alphafunds is an educational model fund: backtests use past data and simple cost assumptions, and none of it is investment advice. ',
    h('a', { class: 'link', href: '/playbook.html#limits' }, 'What the numbers can and can\'t tell you'), '.');
  document.body.append(foot);
  pollStatus();
}

async function pollStatus() {
  let next = 60000;
  try {
    const st = await get('/api/status');
    STATUS = st;
    const dot = $('#dataDot');
    const text = $('#dataText');
    const pillEl = $('#dataPill');
    const sim = st.mode === 'synthetic';
    if (st.running) {
      dot.className = 'dot warn';
      text.textContent = `${st.message || 'Updating'} ${st.done || 0}/${st.total || 0}`;
      next = 2000;
    } else if (st.computing) {
      dot.className = 'dot warn';
      text.textContent = 'Running the desks…';
      next = 3000;
    } else if (st.error) {
      dot.className = 'dot off';
      text.textContent = 'Data problem';
      next = 30000;
    } else {
      dot.className = `dot ${sim ? 'warn' : 'live'}`;
      text.textContent = `${sim ? 'Simulated market' : 'Yahoo Finance'} · ${dateLabel(st.last_date, { month: 'short', day: 'numeric' })}`;
    }
    pillEl.title = `${sim ? 'Simulated market (offline demo data)' : 'Prices: Yahoo Finance, daily'}\n`
      + `${st.symbols} of ${st.expected_symbols} instruments, ${st.first_date || '—'} to ${st.last_date || '—'}`
      + `${st.last_update ? `\nLast refresh: ${new Date(st.last_update).toLocaleString()}` : ''}${st.error ? `\n${st.error}` : ''}`;
    statusListeners.forEach((fn) => fn(st));
  } catch {
    const dot = $('#dataDot');
    if (dot) { dot.className = 'dot off'; $('#dataText').textContent = 'Server offline'; }
    next = 10000;
  }
  setTimeout(pollStatus, next);
}

// ------------------------------------------------------------- loading
// Run fn() and render into `el`; while prices are still downloading (HTTP 503),
// show progress and retry automatically.
export async function load(el, fn, { label = 'Running the numbers…' } = {}) {
  const waiting = h('div', { class: 'wait' }, h('div', { class: 'spinner', 'aria-hidden': 'true' }), h('div', { class: 'muted' }, label));
  if (el && !el.childElementCount) el.append(waiting);
  if (el) el.classList.add('loading');
  for (;;) {
    try {
      const out = await fn();
      if (el) { waiting.remove(); el.classList.remove('loading'); }
      return out;
    } catch (e) {
      if (e instanceof ApiError && e.status === 503) {
        if (el) {
          el.classList.remove('loading');
          const st = STATUS;
          clear(el).append(h('div', { class: 'wait' }, h('div', { class: 'spinner', 'aria-hidden': 'true' }),
            h('div', {}, h('b', {}, 'Downloading market history'),
              h('div', { class: 'muted small' }, st && st.total ? `${st.done || 0} of ${st.total} instruments - the first start takes a few minutes; this fills in by itself.`
                : e.message))));
        }
        await new Promise((r) => setTimeout(r, 4000));
        continue;
      }
      if (el) {
        el.classList.remove('loading');
        clear(el).append(h('div', { class: 'empty' }, h('div', {}, e.message || String(e)),
          h('button', { class: 'btn sm', style: { marginTop: '10px' }, onclick: () => location.reload() }, 'Retry')));
      } else {
        errorToast(e);
      }
      return null;
    }
  }
}
