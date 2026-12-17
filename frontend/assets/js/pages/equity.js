// equity.js - Long/Short Equity desk: factor book backtest, research and today's book.
import { get } from '../core/api.js';
import {
  $, clear, dataTable, debounce, delta, h, initShell, isNum, load, money, num, onStatus, params, pct, pctS, seg, tile,
} from '../core/ui.js';
import { groupedBarChart, lineChart, themed, toggleLegend, tokens } from '../core/charts.js';

initShell('equity');
onStatus((st) => { $('#simNote').textContent = st.mode === 'synthetic' ? 'Simulated market (offline demo data).' : ''; });

const DEFAULT = { momentum: 0.5, value: 0.2, low_vol: 0.3, reversal: 0.0 };
const FNAME = { momentum: 'Momentum', value: 'Value (proxy)', low_vol: 'Low volatility', reversal: 'Short-term reversal' };
const state = { market: params().get('market') === 'IN' ? 'IN' : 'US', w: { ...DEFAULT }, quantile: 0.2, sector_neutral: true, beta_neutral: true };
let res = null;
const fColor = (f) => tokens().series[['momentum', 'value', 'low_vol', 'reversal'].indexOf(f) + 4];

function controls() {
  clear($('#marketSeg')).append(seg([['US', 'US stocks'], ['IN', 'Indian stocks']], state.market, (v) => {
    state.market = v; history.replaceState(null, '', `?market=${v}`); run();
  }, { label: 'Market' }).el);
  const rerun = debounce(run, 450);
  clear($('#weights')).append(...Object.keys(DEFAULT).map((f) => {
    const out = h('output', {}, num(state.w[f], 1));
    const input = h('input', { type: 'range', min: -1, max: 1, step: 0.1, value: state.w[f], 'aria-label': `${FNAME[f]} weight` });
    input.addEventListener('input', () => { state.w[f] = Number(input.value); out.textContent = num(state.w[f], 1); rerun(); });
    return h('div', { class: 'slider' }, h('label', {}, h('i', { style: { background: fColor(f) } }), FNAME[f]), input, out);
  }));
  const tog = (key, label, title) => {
    const cb = h('input', { type: 'checkbox', checked: state[key] });
    cb.addEventListener('change', () => { state[key] = cb.checked; run(); });
    return h('label', { class: 'toggle', title }, cb, label);
  };
  clear($('#opts')).append(
    h('div', { class: 'field' }, h('label', {}, 'Book size (each side)'),
      seg([[0.1, 'Top / bottom 10%'], [0.2, '20%'], [0.3, '30%']], state.quantile, (v) => { state.quantile = v; run(); }, { label: 'Book size' }).el),
    tog('sector_neutral', 'Sector-neutral scores', 'Compare each stock only with its own sector, so the book doesn\'t just bet on sectors'),
    tog('beta_neutral', 'Beta-neutral book', 'Scale the short side so the book\'s market sensitivity is zero'));
}

async function run() {
  const q = new URLSearchParams({ market: state.market, ...Object.fromEntries(Object.entries(state.w).map(([k, v]) => [k, v])),
    quantile: state.quantile, sector_neutral: state.sector_neutral, beta_neutral: state.beta_neutral });
  if (Object.values(state.w).every((v) => v === 0)) return;
  const r = await load($('#kpis'), () => get(`/api/equity?${q}`), { label: 'Backtesting the long/short book…' });
  if (r) { res = r; render(); }
}

function render() {
  const p = res.perf; const ab = res.alpha_beta || {}; const mp = res.market_perf || {};
  const idx = res.market === 'IN' ? 'NIFTY 50' : 'S&P 500';
  clear($('#kpis')).append(
    tile('Return a year', pct(p.cagr), `${idx} ${pct(mp.cagr)} · after costs`),
    tile('Sharpe ratio', num(p.sharpe, 2), `${idx} ${num(mp.sharpe, 2)}`),
    tile('Worst fall', pct(p.max_dd), `${idx} ${pct(mp.max_dd)}`, { cls: 'down' }),
    tile('Alpha a year', pctS(ab.alpha), `t-stat ${num(ab.alpha_t, 1)} ${Math.abs(ab.alpha_t) > 2 ? '- statistically clear' : '- could be luck'}`),
    tile('Beta to the market', num(ab.beta, 2), `correlation ${num(ab.corr, 2)}`),
    tile('Turnover a month', pct(res.decomposition.avg_turnover / 2, { d: 0 }), `of the book traded; costs ${pct(res.decomposition.costs, { d: 1 })} a year`));
  $('#curveHint').textContent = `${res.universe} ${res.market === 'IN' ? 'Indian' : 'US'} large caps · monthly rebalancing ${p.start.slice(0, 4)}–${p.end.slice(0, 4)} · ${res.cost_bps} bp a trade`;
  themed(() => {
    const t = tokens();
    const c = res.curves;
    const sets = [
      { label: 'Long/short book', data: c.book.values, color: t.accent, width: 2.6 },
      { label: idx, data: c.market.values, color: t.text2, width: 1.5 },
      { label: 'Long leg', data: c.longs.values, color: t.upFill, width: 1.2, dashed: true },
      { label: 'Short leg (what was sold)', data: c.shorts.values, color: t.downFill, width: 1.2, dashed: true },
    ];
    const ch = lineChart($('#curveChart'), { labels: c.book.dates, datasets: sets, yFormat: (v) => num(v, 1), logScale: true });
    clear($('#curveLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
  });
  renderDecomp(); renderResearch(); renderBook(); renderYears();
}

function renderDecomp() {
  const d = res.decomposition;
  const t = tokens();
  const items = [['Long leg vs the market', d.long_vs_market], ['Short leg vs the market', d.market_vs_short],
    ['Trading costs', -d.costs], ['Borrowing fee for shorts', -d.borrow]];
  const total = items.reduce((a, [, v]) => a + v, 0);
  const max = Math.max(0.005, ...items.map(([, v]) => Math.abs(v)), Math.abs(total));
  const row = (label, v, bold) => h('div', { class: 'item' }, h('span', { class: 'lbl', style: bold ? { fontWeight: '700' } : {} }, label),
    h('div', { class: 'zone' }, h('i', { class: `bar ${v >= 0 ? 'pos' : 'neg'}`, style: { width: `${(Math.abs(v) / max) * 50}%`, background: bold ? t.text : (v >= 0 ? t.upFill : t.downFill) } })),
    h('span', { class: 'num', style: { textAlign: 'right' } }, pctS(v)));
  clear($('#decomp')).append(h('div', { class: 'div-bars wide' }, ...items.map(([l, v]) => row(l, v)), row('≈ The book a year', total, true)),
    h('ol', { class: 'insights', style: { marginTop: '14px' } },
      h('li', {}, h('b', {}, 'Both legs can earn: '), 'the longs by beating the market, the shorts by lagging it (a positive short-leg number means the stocks the model sold really did do worse; negative means they beat the market and the shorts cost money).'),
      h('li', {}, h('b', {}, 'Market exposure: '), `average net ${pctS(d.avg_net, 0)} of capital and beta ${num(d.avg_beta, 2)} - the market's direction barely matters.`),
      h('li', {}, h('b', {}, 'Costs matter: '), `replacing ${pct(d.avg_turnover / 2, { d: 0 })} of the book every month costs ${pct(d.costs, { d: 1 })} a year - fast signals need cheap trading.`)));
}

function renderResearch() {
  const rows = Object.entries(res.research).map(([f, r]) => ({ f, ...r }));
  dataTable($('#research'), [
    { key: 'f', label: 'Factor', render: (r) => h('div', {}, h('div', { style: { fontWeight: '650' } }, h('i', { style: { display: 'inline-block', width: '10px', height: '10px', borderRadius: '3px', background: fColor(r.f), marginRight: '7px' } }), FNAME[r.f]), h('div', { class: 'muted tiny' }, r.label)) },
    { key: 'weight', label: 'Your weight', align: 'r', render: (r) => num(r.weight, 1) },
    { key: 'ic_mean', label: 'IC', align: 'r', render: (r) => num(r.ic_mean, 3) },
    { key: 'ic_t', label: 't-stat', align: 'r', render: (r) => h('b', { class: isNum(r.ic_t) && Math.abs(r.ic_t) > 2 ? (r.ic_t > 0 ? 'up' : 'down') : '' }, num(r.ic_t, 1)) },
    { key: 'ic_hit', label: 'Months right', align: 'r', render: (r) => pct(r.ic_hit, { d: 0 }) },
    { key: 'cagr', label: 'Spread a year', align: 'r', sort: (r) => r.spread.cagr, render: (r) => delta(r.spread.cagr) },
    { key: 'sharpe', label: 'Sharpe', align: 'r', sort: (r) => r.spread.sharpe, render: (r) => num(r.spread.sharpe, 2) },
    { key: 'dd', label: 'Worst fall', align: 'r', sort: (r) => r.spread.max_dd, render: (r) => pct(r.spread.max_dd) },
  ], { rowKey: 'f', compact: true }).set(rows);
  themed(() => {
    const sets = rows.map((r) => ({ label: FNAME[r.f], data: r.curve.values, color: fColor(r.f), width: 1.6 }));
    const labels = rows[0].curve.dates;
    const ch = lineChart($('#factorChart'), { labels, datasets: sets, yFormat: (v) => num(v, 1), logScale: true });
    clear($('#factorLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
  });
}

function bookTable(el, rows) {
  const cur = res.currency;
  dataTable(el, [
    { key: 'ticker', label: 'Stock', render: (r) => h('div', { title: `Price ${money(r.price, { currency: cur, d: 2 })}` }, h('b', {}, r.ticker), h('div', { class: 'muted tiny' }, `${r.name} · ${r.sector}`)) },
    { key: 'weight', label: 'Weight', align: 'r', render: (r) => pct(r.weight, { d: 1 }) },
    { key: 'score', label: 'Score', align: 'r', render: (r) => num(r.score, 2) },
    { key: 'mom', label: 'Mom.', align: 'r', title: 'Momentum z-score', sort: (r) => r.z.momentum, render: (r) => num(r.z.momentum, 1) },
    { key: 'val', label: 'Value', align: 'r', sort: (r) => r.z.value, render: (r) => num(r.z.value, 1) },
    { key: 'lv', label: 'Low vol', align: 'r', sort: (r) => r.z.low_vol, render: (r) => num(r.z.low_vol, 1) },
    { key: 'm1', label: '1 month', align: 'r', render: (r) => delta(r.m1) },
  ], { compact: true }).set(rows);
}

function renderBook() {
  const b = res.book;
  $('#bookHint').textContent = `As of ${b.as_of} · gross ${pct(b.gross, { d: 0 })} of capital (longs + shorts), net ${pctS(b.net, 0)}, beta ${num(b.beta, 2)}`;
  $('#longCount').textContent = `${b.longs.length} stocks`;
  $('#shortCount').textContent = `${b.shorts.length} stocks`;
  bookTable($('#longs'), b.longs);
  bookTable($('#shorts'), b.shorts);
  const t = tokens();
  const sec = Object.entries(b.sectors);
  const max = Math.max(0.01, ...sec.map(([, v]) => Math.abs(v)));
  clear($('#sectors')).append(h('div', { class: 'div-bars' }, ...sec.map(([s, v]) => h('div', { class: 'item' }, h('span', { class: 'lbl' }, s),
    h('div', { class: 'zone' }, h('i', { class: `bar ${v >= 0 ? 'pos' : 'neg'}`, style: { width: `${(Math.abs(v) / max) * 50}%`, background: v >= 0 ? t.upFill : t.downFill } })),
    h('span', { class: 'num', style: { textAlign: 'right' } }, pctS(v))))),
  h('div', { class: 'chart-note' }, state.sector_neutral ? 'Sector-neutral scoring keeps these small, so the profit comes from picking stocks within sectors.' : 'Without sector-neutral scoring the book can end up betting on whole sectors.'));
}

function renderYears() {
  themed(() => {
    const t = tokens();
    const ys = Object.keys(res.years);
    const sets = [{ label: 'Long/short book', data: ys.map((y) => res.years[y]), color: t.accent },
      { label: res.market === 'IN' ? 'NIFTY 50' : 'S&P 500', data: ys.map((y) => res.market_years[y] ?? null), color: t.text2 }];
    const ch = groupedBarChart($('#yearChart'), { labels: ys, datasets: sets, format: (v) => pct(v, { d: 0 }) });
    clear($('#yearLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color, box: true }))));
  });
}

$('#resetBtn').addEventListener('click', () => { Object.assign(state, { w: { ...DEFAULT }, quantile: 0.2, sector_neutral: true, beta_neutral: true }); controls(); run(); });
controls();
run();
