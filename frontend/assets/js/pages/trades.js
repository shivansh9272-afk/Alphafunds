// trades.js - Legendary Trades: famous hedge fund trades replayed on market prices, with what-if controls.
import { get } from '../core/api.js';
import {
  $, clear, dataTable, dateLabel, debounce, h, initShell, isNum, load, num, onStatus, params, pct, pctS, pill, seg, tile, usdM,
} from '../core/ui.js';
import { fmt, lineChart, sparkline, themed, toggleLegend, tokens, xyChart } from '../core/charts.js';

initShell('trades');
onStatus((st) => {
  $('#simNote').textContent = st.mode === 'synthetic'
    ? 'Simulated market (offline demo data): prices are pinned to approximate real levels on the key dates, with random moves in between.' : '';
});

const FUND = 1e9;                       // P&L shown for a $1 billion fund
const STYLE_CLS = { Macro: 'accent', Credit: 'warn', Equity: '', Volatility: 'warn', Quant: 'accent', Event: '' };
const STRUCT = { linear: 'The underlying', options: 'Options', trend: 'Trend rule' };

let LIST = [];
let region = 'All';
let current = null;          // trade id
let DEFAULT = null;          // default replay of the current trade
let data = null;             // replay with the user's settings
let state = null;            // what-if settings
let league = null;

// ------------------------------------------------------------------ formats
// Large gains read better as a multiple: +5,070% = 51.7x the money.
function gainText(v) {
  if (!isNum(v)) return '—';
  if (v >= 2) return `${num(1 + v, 1)}×`;
  return pctS(v, Math.abs(v) < 0.1 ? 1 : 0);
}
const cls = (v) => (!isNum(v) || v === 0 ? '' : v > 0 ? 'up' : 'down');
const daysText = (d) => (d < 60 ? `${d} trading days` : `${d} trading days (~${num(d / 21, 0)} months)`);
const shiftText = (d) => (d === 0 ? 'as made' : `${d > 0 ? '+' : '−'}${Math.abs(d)} trading days`);

// -------------------------------------------------------------------- cards
function filtered() { return LIST.filter((t) => region === 'All' || t.region === region); }

function renderCards() {
  const t = tokens();
  clear($('#cards')).append(...filtered().map((r) => {
    const b = h('button', { type: 'button', class: `trade-card ${r.id === current ? 'active' : ''}`, 'aria-pressed': String(r.id === current),
      onclick: () => select(r.id, true) },
    h('div', { class: 'meta' }, h('span', {}, `${r.period} · ${r.region}`), pill(r.style, STYLE_CLS[r.style] || '')),
    h('div', { class: 'title' }, r.title),
    h('div', { class: 'who' }, `${r.fund}`),
    h('div', { class: 'rep' }, r.reported),
    h('div', { class: 'foot' },
      r.spark ? sparkline(r.spark, { width: 96, height: 26, color: (r.fund_return ?? 0) >= 0 ? t.upFill : t.downFill }) : h('span', { class: 'muted small' }, r.error || ''),
      h('div', { style: { textAlign: 'right' } }, h('div', { class: `v num ${cls(r.position_return)}` }, gainText(r.position_return)),
        h('div', { class: 'k' }, r.structure === 'options' ? 'on the premium (replay)' : 'on the position (replay)'))));
    return b;
  }));
  const act = $('#cards .trade-card.active');      // keep the selected card in view (horizontal list on phones)
  if (act && $('#cards').scrollWidth > $('#cards').clientWidth) $('#cards').scrollLeft = act.offsetLeft - $('#cards').offsetLeft - 16;
}

function renderLeague() {
  if (!league) {
    league = dataTable($('#league'), [
      { key: 'title', label: 'Trade', render: (r) => h('div', { class: 'sym-cell' }, h('span', { class: 't', style: { whiteSpace: 'normal' } }, r.title), h('span', { class: 'n' }, r.fund)), sort: (r) => r.title },
      { key: 'period', label: 'When', render: (r) => r.period },
      { key: 'style', label: 'Style', render: (r) => pill(r.style, STYLE_CLS[r.style] || '') },
      { key: 'position_return', label: 'Position', align: 'r', render: (r) => h('span', { class: `num ${cls(r.position_return)}` }, gainText(r.position_return)) },
      { key: 'fund_return', label: 'Fund', align: 'r', title: 'At the size shown', render: (r) => h('span', { class: `num ${cls(r.fund_return)}` }, pctS(r.fund_return, 0)) },
      { key: 'exposure', label: 'Size', align: 'r', render: (r) => (r.structure === 'options' ? `${pct(r.budget, { d: 1 })} premium` : `${pct(r.size, { d: 0 })} of fund`) },
      { key: 'max_dd', label: 'Worst drawdown', align: 'r', render: (r) => h('span', { class: 'num' }, pct(r.max_dd, { d: 1 })) },
      { key: 'days', label: 'Days held', align: 'r', render: (r) => num(r.days, 0) },
      { key: 'reported', label: 'Reported', sortable: false, render: (r) => h('span', { class: 'muted small', style: { whiteSpace: 'normal', display: 'block', minWidth: '220px' } }, r.reported) },
    ], { rowKey: 'id', onRowClick: (r) => select(r.id, true) });
    league.sortBy('position_return', -1);
  }
  league.set(filtered().map((r) => ({ ...r, _current: r.id === current })));
}

// ------------------------------------------------------------------- detail
function defaults(tr) {
  return { entry_shift: 0, exit_shift: 0, size: tr.size, budget: tr.budget, stop: 0, structure: tr.structure, flip: false };
}
function isDefault() {
  const d = defaults(DEFAULT.trade);
  return Object.keys(d).every((k) => (k === 'size' || k === 'budget' ? Math.abs(state[k] - d[k]) < 1e-9 : state[k] === d[k]));
}
function query() {
  if (isDefault()) return '';
  const q = new URLSearchParams();
  const d = defaults(DEFAULT.trade);
  for (const [k, v] of Object.entries(state)) {
    if (k === 'stop' && !v) continue;
    if (v !== d[k] || k === 'size' || k === 'budget') q.set(k, String(v));
  }
  return `?${q}`;
}

async function select(id, scroll = false) {
  current = id;
  history.replaceState(null, '', `?trade=${id}${region !== 'All' ? `&region=${region}` : ''}`);
  renderCards();
  renderLeague();
  if (scroll) $('#detail').scrollIntoView({ behavior: 'smooth', block: 'start' });
  const d = await load($('#tkpis'), () => get(`/api/trades/${id}`), { label: 'Replaying the trade…' });
  if (!d || current !== id) return;
  DEFAULT = d;
  data = d;
  state = defaults(d.trade);
  renderHead();
  renderMemo();
  buildControls();
  renderAll();
}

async function rerun() {
  const id = current;
  const q = query();
  const d = q ? await load(null, () => get(`/api/trades/${id}${q}`)) : DEFAULT;
  if (!d || current !== id) return;
  data = d;
  renderAll();
}
const rerunSoon = debounce(rerun, 300);

function renderHead() {
  const tr = DEFAULT.trade;
  clear($('#tradeHead')).append(
    h('div', { class: 'muted small' }, `${tr.period} · ${tr.region} · ${tr.style}`),
    h('h2', {}, tr.title),
    h('div', { class: 'who' }, `${tr.fund} — ${tr.manager}`),
    h('div', { class: 'reported' }, h('b', {}, 'Reported: '), tr.reported, '. ', h('span', { class: 'muted' }, tr.reported_note)),
    ...(tr.proxy_note ? [h('div', { class: 'banner warn' }, h('span', {}, h('b', {}, 'Replayed with a proxy. '), tr.proxy_note))] : []),
  );
}

function renderMemo() {
  const tr = DEFAULT.trade;
  clear($('#memo')).append(
    h('h3', {}, 'The idea'), h('p', {}, tr.summary),
    h('h3', {}, 'The thesis'), h('ol', {}, ...tr.thesis.map((x) => h('li', {}, x))),
    h('h3', {}, 'What they actually traded'), h('p', {}, tr.actual_instruments),
    h('h3', {}, 'How it paid'), h('p', {}, tr.how_it_paid),
    h('h3', {}, 'Who was on the other side'), h('p', {}, tr.other_side),
    h('h3', {}, 'The lesson'), h('p', {}, tr.lesson),
  );
}

function renderKpis() {
  const r = data.result;
  const base = DEFAULT.result;
  const opt = r.params.structure === 'options';
  const changed = !isDefault();
  clear($('#tkpis')).append(
    tile(opt ? 'Return on the premium' : 'Return on the position', h('span', { class: cls(r.position_return) }, gainText(r.position_return)),
      opt ? `${pct(r.premium, { d: 2 })} of the fund spent on options` : `${pct(r.exposure, { d: 0 })} of the fund at risk`),
    tile('Fund return', h('span', { class: cls(r.fund_return) }, pctS(r.fund_return, 1)), `${usdM(r.fund_return * FUND, true)} on a $1 billion fund`),
    tile('Worst point', h('span', { class: cls(r.worst) }, pctS(r.worst, 1)), `of the fund, on ${dateLabel(r.worst_date)}`),
    tile('Held', `${num(r.days, 0)} days`, `${dateLabel(r.entry_date)} → ${dateLabel(r.exit_date)}`),
    opt ? tile('Option value multiple', `${num(r.multiple, 1)}×`, 'value at exit ÷ premium paid')
      : tile('Longest under water', `${num(r.longest_underwater, 0)} days`, 'trading days in a row below the entry'),
  );
  $('#pnlHint').textContent = changed
    ? `Your version vs as made (${gainText(base.position_return)} on the position) · share of the fund`
    : 'Share of the fund, daily · numbers mark the timeline';
}

function datesUnion(a, b) { return [...new Set([...a, ...b])].sort(); }
function eventMarks(labels, events, inTradeOnly) {
  const out = [];
  events.forEach((e, i) => {
    if (inTradeOnly && !e.in_trade) return;
    const k = labels.findIndex((d) => d >= e.date);
    if (k >= 0) out.push({ index: k, tag: String(i + 1) });
  });
  return out;
}

function renderPnl() {
  const t = tokens();
  const cur = data.curve;
  const changed = !isDefault();
  const labels = changed ? datesUnion(cur.dates, DEFAULT.curve.dates) : cur.dates;
  const map = (c) => { const m = new Map(c.dates.map((d, i) => [d, c.pnl[i]])); return labels.map((d) => (m.has(d) ? m.get(d) : null)); };
  const sets = [{ label: changed ? 'Your version' : 'Trade P&L', data: map(cur), color: t.series[0], width: 2 }];
  if (changed) sets.push({ label: 'As made', data: map(DEFAULT.curve), color: t.muted, width: 1.5, dashed: true });
  const marks = eventMarks(labels, data.events, true);
  if (data.result.stopped) {
    const k = labels.indexOf(data.result.stopped);
    if (k >= 0) marks.push({ index: k, tag: 'Stop', strong: true });
  }
  const ch = lineChart($('#pnlChart'), { labels, datasets: sets, yFormat: fmt.pct, markers: marks });
  clear($('#pnlLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
  const r = data.result;
  $('#pnlNote').textContent = r.params.structure === 'options'
    ? 'Options are marked to market every day with Black-Scholes: the most you can lose is the premium, and the value can jump when both the price and volatility move your way.'
    : r.params.structure === 'trend'
      ? 'The trend rule changes its positions every Friday; the line is the compounded daily P&L.'
      : `Positions held at a fixed size from the entry close to the exit close, after trading costs${DEFAULT.trade.id === 'hindenburg-adani' ? ' and a 5% yearly borrowing fee' : ''}.`;
}

function renderContext() {
  const t = tokens();
  const c = data.context;
  const label = (s) => (/[\^=]/.test(s.symbol) || s.symbol === 'DX-Y.NYB' ? s.name : `${s.ticker} · ${s.name}`);
  const sets = c.series.map((s, i) => ({ label: label(s), data: s.values, color: t.series[i % t.series.length], width: i ? 1.5 : 2 }));
  const marks = [{ index: c.entry_index, tag: 'Entry', strong: true }, { index: c.exit_index, tag: 'Exit', strong: true },
    ...eventMarks(c.dates, data.events, false)];
  const ch = lineChart($('#ctxChart'), { labels: c.dates, datasets: sets, yFormat: (v) => num(v, 0), markers: marks });
  clear($('#ctxLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
}

function renderTiming() {
  const t = tokens();
  const tm = data.timing;
  const one = (canvas, pts, cur, hint, label) => {
    if (!pts || !pts.length) { $(hint).textContent = 'Not enough history around this trade.'; return; }
    const labels = pts.map((p) => p.date);
    const zero = pts.findIndex((p) => p.shift === 0);
    const near = pts.reduce((b, p, i) => (Math.abs(p.shift - cur) < Math.abs(pts[b].shift - cur) ? i : b), 0);
    const marks = [];
    if (zero >= 0) marks.push({ index: zero, tag: 'As made', strong: cur === 0 });
    if (cur !== 0) marks.push({ index: near, tag: 'You', strong: true });
    xyChart($(canvas), { labels, datasets: [{ label, data: pts.map((p) => p.ret), color: t.series[0], width: 2 }],
      xFormat: (d) => dateLabel(d, { month: 'short', year: 'numeric' }), yFormat: fmt.pct, markers: marks });
  };
  one('#entryChart', tm.entry, data.result.params.entry_shift, '#entryHint', 'Fund return');
  one('#exitChart', tm.exit, data.result.params.exit_shift, '#exitHint', 'Fund return');
  const best = tm.entry.length ? tm.entry.reduce((a, b) => (b.ret > a.ret ? b : a)) : null;
  $('#entryHint').textContent = isNum(tm.share_profitable)
    ? `Profitable from ${pct(tm.share_profitable, { d: 0 })} of start dates within a year of the original${best ? ` · best start ${dateLabel(best.date)}` : ''}` : '';
  const ex = tm.exit;
  if (ex.length) {
    const peak = ex.reduce((a, b) => (b.ret > a.ret ? b : a));
    const last = ex[ex.length - 1];
    $('#exitHint').textContent = `Best exit ${dateLabel(peak.date)} (${pctS(peak.ret, 0)}) · holding to ${dateLabel(last.date)}: ${pctS(last.ret, 0)}`;
  }
}

function renderLegs() {
  const r = data.result;
  const opt = r.params.structure === 'options';
  const trend = r.params.structure === 'trend';
  $('#legsHint').textContent = trend ? 'The rule\'s positions in the last week of the trade, and what each market contributed'
    : opt ? `Options bought at the entry, ${DEFAULT.trade.tenor_days} trading days to expiry, strikes ${pct(DEFAULT.trade.otm, { d: 0 })} out of the money`
      : 'Bought or sold at the entry close, held to the exit close';
  const cols = [
    { key: 'ticker', label: 'Instrument', render: (l) => h('div', { class: 'sym-cell' }, h('span', { class: 't' }, l.ticker), h('span', { class: 'n' }, l.name)) },
    { key: 'side', label: trend ? 'Position at the end' : 'Position', render: (l) => (l.side === 0 ? pill('Flat', 'flat')
      : pill(opt ? `${l.side > 0 ? 'Call' : 'Put'}` : l.side > 0 ? 'Long' : 'Short', l.side > 0 ? 'long' : 'short')), sort: (l) => l.side },
    { key: 'weight', label: opt ? 'Premium' : 'Size', align: 'r', render: (l) => pct(l.weight, { d: opt ? 2 : 0 }) },
    { key: 'p0', label: 'Entry', align: 'r', render: (l) => num(l.p0, l.p0 < 10 ? 3 : 2) },
    { key: 'p1', label: 'Exit', align: 'r', render: (l) => num(l.p1, l.p1 < 10 ? 3 : 2) },
    { key: 'move', label: 'Move', align: 'r', render: (l) => h('span', { class: `num ${cls(l.move)}` }, pctS(l.move, 1)) },
  ];
  if (opt) {
    cols.push({ key: 'strike', label: 'Strike', align: 'r', render: (l) => num(l.strike, 2) },
      { key: 'premium_pct_spot', label: 'Cost', align: 'r', title: 'Option price as a share of the underlying price', render: (l) => pct(l.premium_pct_spot, { d: 2 }) },
      { key: 'multiple', label: 'Multiple', align: 'r', render: (l) => `${num(l.multiple, 1)}×` });
  }
  cols.push({ key: 'contribution', label: 'P&L (fund)', align: 'r', render: (l) => h('span', { class: `num ${cls(l.contribution)}` }, pctS(l.contribution, 1)) });
  const tbl = dataTable($('#legs'), cols, { rowKey: 'symbol', compact: true });
  tbl.set(r.legs);
  tbl.sortBy('contribution', -1);
}

function renderTimeline() {
  clear($('#timeline')).append(...data.events.map((e, i) => h('li', { class: e.in_trade ? '' : 'out' },
    h('span', { class: 'n' }, String(i + 1)),
    h('div', {}, h('div', {}, e.text), h('div', { class: 'd' }, `${dateLabel(e.date)}${e.in_trade ? '' : ' · outside the holding period'}`)),
    h('span', { class: `num ${cls(e.pnl)}` }, isNum(e.pnl) ? pctS(e.pnl, 1) : ''))));
}

function renderCompare() {
  const a = DEFAULT.result;
  const b = data.result;
  const row = (label, fa, fb, va, vb) => h('tr', {}, h('td', {}, label), h('td', { class: `num ${isNum(va) ? cls(va) : ''}` }, fa),
    h('td', { class: `num ${isNum(vb) ? cls(vb) : ''}` }, fb));
  const struct = (p) => `${STRUCT[p.structure]}${p.flip ? ' · other side' : ''}`;
  const size = (r) => (r.params.structure === 'options' ? `${pct(r.params.budget, { d: 2 })} premium` : `${pct(r.params.size, { d: 0 })} of the fund`);
  clear($('#compare')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'cmp' },
    h('thead', {}, h('tr', {}, h('th', {}, ''), h('th', {}, 'As made'), h('th', {}, 'Your version'))),
    h('tbody', {},
      row('Instrument', struct(a.params), struct(b.params)),
      row('Size', size(a), size(b)),
      row('Entry', dateLabel(a.entry_date), dateLabel(b.entry_date)),
      row('Exit', dateLabel(a.exit_date), b.stopped ? `${dateLabel(b.stopped)} (stopped)` : dateLabel(b.exit_date)),
      row('Return on the position', gainText(a.position_return), gainText(b.position_return), a.position_return, b.position_return),
      row('Fund return', pctS(a.fund_return, 1), pctS(b.fund_return, 1), a.fund_return, b.fund_return),
      row('On a $1 billion fund', usdM(a.fund_return * FUND, true), usdM(b.fund_return * FUND, true), a.fund_return, b.fund_return),
      row('Worst point (fund)', pctS(a.worst, 1), pctS(b.worst, 1), a.worst, b.worst),
      row('Annualised', ann(a), ann(b), a.days >= 126 ? a.annualised : null, b.days >= 126 ? b.annualised : null)))));
  $('#cmpHint').textContent = isDefault() ? 'Move a control on the left to compare' : verdict(a, b);
}

// annualising a few weeks' return gives absurd numbers - only show it for six months or more
const ann = (r) => (r.days >= 126 ? pctS(r.annualised, 0) : '— (under 6 months)');

function verdict(a, b) {
  const d = b.fund_return - a.fund_return;
  if (Math.abs(d) < 0.005) return 'About the same result';
  return `${d > 0 ? 'Better' : 'Worse'} by ${pct(Math.abs(d), { d: 1 })} of the fund (${usdM(Math.abs(d) * FUND)} on $1 billion)`;
}

function renderAll() {
  renderKpis();
  themed(() => { renderPnl(); renderContext(); renderTiming(); });
  renderLegs();
  renderTimeline();
  renderCompare();
}

// ----------------------------------------------------------------- controls
function slider(label, value, min, max, step, format, onInput) {
  const out = h('output', {}, format(value));
  const input = h('input', { type: 'range', min, max, step, value, 'aria-label': label });
  input.addEventListener('input', () => { out.textContent = format(Number(input.value)); onInput(Number(input.value)); });
  return h('div', { class: 'slider' }, h('label', {}, label), input, out);
}

function buildControls() {
  const tr = DEFAULT.trade;
  const lim = DEFAULT.limits;
  const box = clear($('#controls'));
  const go = () => rerunSoon();
  const entry = slider(`Entry: move the start (trading days; original ${dateLabel(tr.entry)})`, 0, lim.min_entry_shift, lim.max_entry_shift, 1,
    (v) => (v === 0 ? '0' : `${v > 0 ? '+' : '−'}${Math.abs(v)}`), (v) => { state.entry_shift = v; go(); });
  const exit = slider(`Holding period: ${lim.hold} trading days as made - add or remove days`, 0, -(lim.hold - 1), 500, 1,
    (v) => (v === 0 ? '0' : `${v > 0 ? '+' : '−'}${Math.abs(v)}`), (v) => { state.exit_shift = v; go(); });
  const sizeBox = h('div');
  const drawSize = () => {
    clear(sizeBox).append(state.structure === 'options'
      ? slider('Premium budget (share of the fund spent on options)', state.budget * 100, 0.1, 10, 0.1, (v) => `${v.toFixed(1)}%`, (v) => { state.budget = v / 100; go(); })
      : slider(state.structure === 'trend' ? 'Size (x the rule\'s positions)' : 'Size (gross exposure, share of the fund)', state.size * 100, 5, 300, 5,
        (v) => (state.structure === 'trend' ? `${(v / 100).toFixed(2)}x` : `${v}%`), (v) => { state.size = v / 100; go(); }));
  };
  drawSize();
  const stop = slider('Stop-loss (close if the loss reaches this share of the fund)', 0, 0, 50, 1, (v) => (v ? `${v}%` : 'Off'),
    (v) => { state.stop = v / 100; go(); });
  const row = h('div', { class: 'whatif-row' });
  if (tr.structures.length > 1) {
    const s = seg([['linear', 'The underlying', 'Buy or short the instrument itself'], ['options', 'Options', 'Buy puts (bearish) or calls (bullish) with a premium budget']],
      state.structure, (v) => { state.structure = v; drawSize(); go(); }, { label: 'Instrument' });
    row.append(h('div', { class: 'field' }, h('label', {}, 'Express the view with'), s.el));
  }
  const flip = h('input', { type: 'checkbox', 'aria-label': 'Take the other side of the trade' });
  flip.addEventListener('change', () => { state.flip = flip.checked; go(); });
  row.append(h('label', { class: 'switch' }, flip, h('span', {}, 'Take the other side')));
  box.append(h('div', { class: 'sliders' }, entry, exit, sizeBox, stop), row,
    h('p', { class: 'muted small', style: { margin: '12px 0 0' } },
      tr.structure === 'options'
        ? 'Options turn a view into insurance: the loss is capped at the premium. Switch to "The underlying" to see the same view without that cap.'
        : tr.structure === 'trend'
          ? 'There is no forecast to change here - only the rule\'s size, dates and stop.'
          : '"Options" buys 10%-out-of-the-money puts (for shorts) or calls (for longs) expiring a month after the exit, with the premium budget you choose.'));
  $('#reset').onclick = () => { state = defaults(tr); buildControls(); data = DEFAULT; renderAll(); };
}

// --------------------------------------------------------------------- init
async function init() {
  const p = params();
  region = ['Global', 'India'].includes(p.get('region')) ? p.get('region') : 'All';
  clear($('#regionSeg')).append(seg([['All', 'All'], ['Global', 'Global'], ['India', 'India']], region, (v) => {
    region = v;
    renderCards();
    renderLeague();
    const ids = filtered().map((t) => t.id);
    if (!ids.includes(current) && ids.length) select(ids[0]);
    else history.replaceState(null, '', `?trade=${current}${region !== 'All' ? `&region=${region}` : ''}`);
  }, { label: 'Region' }).el);
  const list = await load($('#cards'), () => get('/api/trades'), { label: 'Replaying fifteen trades…' });
  if (!list) return;
  LIST = list;
  const want = p.get('trade');
  const first = LIST.find((t) => t.id === want) || filtered()[0] || LIST[0];
  await select(first.id, false);
}
init();
