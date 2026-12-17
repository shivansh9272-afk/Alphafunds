// quant.js - Quant desk: pairs trading (statistical arbitrage) and trend following.
import { get } from '../core/api.js';
import {
  $, clear, dataTable, dateLabel, delta, h, initShell, isNum, load, num, onStatus, params, pct, pctS, pill, seg, tile,
} from '../core/ui.js';
import { divergingColor, inkOn, lineChart, stackedBarChart, themed, toggleLegend, tokens } from '../core/charts.js';

initShell('quant');
onStatus((st) => { $('#simNote').textContent = st.mode === 'synthetic' ? 'Simulated market (offline demo data).' : ''; });

let tab = params().get('tab') === 'trend' ? 'trend' : 'pairs';
let market = params().get('market') === 'IN' ? 'IN' : 'US';
let pairsData = null;
let trendData = null;

function heat(v, cap = 30) {
  if (!isNum(v)) return h('span', { class: 'muted' }, '—');
  const bg = divergingColor(v * 100, cap);
  return h('span', { class: 'heat-cell', style: { background: bg, color: inkOn(bg) } }, pctS(v));
}

function tabs() {
  clear($('#tabs')).append(seg([['pairs', 'Pairs trading'], ['trend', 'Trend following']], tab, (v) => { tab = v; show(); }, { label: 'Strategy' }).el);
}
function show() {
  $('#panel-pairs').hidden = tab !== 'pairs';
  $('#panel-trend').hidden = tab !== 'trend';
  history.replaceState(null, '', `?tab=${tab}${tab === 'pairs' ? `&market=${market}` : ''}`);
  if (tab === 'pairs' && !pairsData) loadPairs();
  if (tab === 'trend' && !trendData) loadTrend();
}

// =================================================================== pairs
async function loadPairs() {
  clear($('#pairMarket')).append(seg([['US', 'US stocks'], ['IN', 'Indian stocks']], market, (v) => { market = v; pairsData = null; show(); }, { label: 'Market' }).el);
  const d = await load($('#pairKpis'), () => get(`/api/quant/pairs?market=${market}`), { label: 'Testing hundreds of pairs for cointegration…' });
  if (!d) return;
  pairsData = d;
  const bt = d.backtest; const p = bt.perf;
  clear($('#pairKpis')).append(
    tile('Return a year', pct(p.cagr), `unlevered, ${p.start.slice(0, 4)}–${p.end.slice(0, 4)}, after costs`),
    tile('Sharpe ratio', num(p.sharpe, 2), `volatility ${pct(p.vol)} a year`),
    tile('Worst fall', pct(p.max_dd), '', { cls: 'down' }),
    tile('Trades', bt.n_trades.toLocaleString(), `${bt.n_windows} six-month windows`),
    tile('Winning trades', pct(bt.win_rate, { d: 0 }), `average hold ${num(bt.avg_days, 0)} trading days`),
    tile('Stop-losses', String(bt.stops), 'pairs whose gap kept widening'));
  const lvl = { '1%': 'up', '5%': 'accent', '10%': '' };
  const tbl = dataTable($('#scan'), [
    { key: 'ta', label: 'Pair', render: (r) => h('div', {}, h('b', {}, `${r.ta} / ${r.tb}`), h('div', { class: 'muted tiny' }, r.sector)) },
    { key: 't', label: 'ADF t', align: 'r', title: 'Engle-Granger test statistic: more negative = more tightly tied', render: (r) => num(r.t, 2) },
    { key: 'level', label: 'Signif.', sort: (r) => r.t, render: (r) => (r.level ? pill(r.level, lvl[r.level]) : h('span', { class: 'muted tiny' }, 'none')) },
    { key: 'half_life', label: 'Half-life', align: 'r', title: 'Trading days for the gap to close halfway', render: (r) => (isNum(r.half_life) ? `${num(r.half_life, 0)} d` : '—') },
    { key: 'z', label: 'Gap now', align: 'r', render: (r) => h('b', { class: Math.abs(r.z) > 2 ? (r.z > 0 ? 'down' : 'up') : '' }, `${r.z > 0 ? '+' : ''}${num(r.z, 1)}σ`) },
  ], { rowKey: 'a', onRowClick: (r) => showPair(r.a, r.b), compact: true });
  tbl.set(d.scan);
  $('#scanHint').textContent = `${d.n_candidates} same-sector pairs with correlated moves; top ${d.scan.length} shown - click one`;
  if (d.scan.length) showPair(d.scan[0].a, d.scan[0].b);
  themed(() => {
    const t = tokens();
    lineChart($('#pairCurve'), { labels: bt.curve.dates, datasets: [{ label: 'Pairs book (growth of 1)', data: bt.curve.values, color: t.series[2], fill: 'start', width: 1.8 }],
      yFormat: (v) => num(v, 2) });
  });
  $('#pairNote').textContent = 'Each pair gets 1/10 of the capital; idle slots earn nothing here (the model fund adds the T-bill rate and leverage). '
    + `Average trade ${pctS(bt.avg_pnl, 2)} on the pair's capital.`;
  clear($('#windows')).append(h('h3', { style: { margin: '0 0 6px' } }, 'Recent trading windows'),
    h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Traded'), h('th', { class: 'r' }, 'Pairs'), h('th', {}, 'Chosen on the previous year (top 5)'))),
      h('tbody', {}, ...[...bt.windows].reverse().map((w) => h('tr', {}, h('td', {}, `${w.from} → ${w.to}`), h('td', { class: 'r' }, w.pairs),
        h('td', { style: { whiteSpace: 'normal' } }, w.names.join(', ') || '—')))))));
}

async function showPair(a, b) {
  const d = await load(null, () => get(`/api/quant/pair?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`));
  if (!d) return;
  $('#pairTitle').textContent = `${d.ta} / ${d.tb}`;
  $('#pairHint').textContent = `${d.name_a} vs ${d.name_b} · last 2 years`;
  const sig = $('#pairSignal');
  sig.textContent = d.signal;
  sig.className = `pill ${Math.abs(d.z_now) > 2 ? 'accent' : ''}`;
  themed(() => {
    const t = tokens();
    const sets = [{ label: d.ta, data: d.norm_a, color: t.series[0], width: 1.6 }, { label: d.tb, data: d.norm_b, color: t.series[1], width: 1.6 }];
    const ch = lineChart($('#pairPrices'), { labels: d.dates, datasets: sets, yFormat: (v) => num(v, 0) });
    clear($('#pairLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
    const flat = (v) => d.z.map(() => v);
    lineChart($('#pairZ'), { labels: d.dates, yFormat: (v) => `${num(v, 0)}σ`, datasets: [
      { label: 'Gap (z-score)', data: d.z, color: t.series[2], width: 1.6 },
      { label: 'Enter: +2', data: flat(2), color: t.muted, dashed: true, width: 1, noTip: true },
      { label: 'Enter: -2', data: flat(-2), color: t.muted, dashed: true, width: 1, noTip: true },
      { label: 'Stop: +4', data: flat(4), color: t.downFill, dashed: true, width: 1, noTip: true },
      { label: 'Stop: -4', data: flat(-4), color: t.downFill, dashed: true, width: 1, noTip: true },
    ] });
  });
  const tst = d.test;
  const wins = d.trades.filter((x) => x.pnl > 0).length;
  clear($('#pairStats')).append(h('div', { class: 'kv' },
    h('div', {}, h('div', { class: 'k' }, 'Hedge ratio'), h('div', { class: 'v' }, `1 ${d.ta} : ${num(tst.hedge, 2)} ${d.tb}`)),
    h('div', {}, h('div', { class: 'k' }, 'Cointegration (ADF t)'), h('div', { class: 'v' }, `${num(tst.t, 2)} ${tst.level ? `(${tst.level} level)` : '(not significant)'}`)),
    h('div', {}, h('div', { class: 'k' }, 'Half-life'), h('div', { class: 'v' }, isNum(tst.half_life) ? `${num(tst.half_life, 0)} trading days` : '—')),
    h('div', {}, h('div', { class: 'k' }, 'Daily return correlation'), h('div', { class: 'v' }, num(d.corr, 2))),
    h('div', {}, h('div', { class: 'k' }, 'Trades in 2 years'), h('div', { class: 'v' }, `${d.trades.length} (${wins} won)`)),
    h('div', {}, h('div', { class: 'k' }, 'Gap now'), h('div', { class: 'v' }, `${d.z_now > 0 ? '+' : ''}${num(d.z_now, 2)}σ`))));
}

// =================================================================== trend
async function loadTrend() {
  const d = await load($('#trendKpis'), () => get('/api/quant/trend'), { label: 'Running the trend book across 20 markets…' });
  if (!d) return;
  trendData = d;
  const p = d.perf; const ab = d.alpha_beta || {}; const sp = d.spx_perf || {};
  clear($('#trendKpis')).append(
    tile('Return a year', pct(p.cagr), `S&P 500 ${pct(sp.cagr)} (price)`),
    tile('Sharpe ratio', num(p.sharpe, 2), `S&P 500 ${num(sp.sharpe, 2)}`),
    tile('Worst fall', pct(p.max_dd), `S&P 500 ${pct(sp.max_dd)}`, { cls: 'down' }),
    tile('Correlation with stocks', num(ab.corr, 2), `beta ${num(ab.beta, 2)} - a diversifier`),
    tile('Leverage today', `${num(d.leverage_now, 2)}x`, `gross exposure ${pct(d.gross_now, { d: 0 })} of capital`),
    tile('Best / worst month', `${pctS(p.best)} / ${pctS(p.worst)}`, `positive months ${pct(p.hit_rate, { d: 0 })}`));
  themed(() => {
    const t = tokens();
    const sets = [{ label: 'Trend book', data: d.curve.values, color: t.series[2], width: 2.4 }];
    if (d.spx_curve) sets.push({ label: 'S&P 500 (price)', data: d.spx_curve.values, color: t.text2, width: 1.4 });
    const ch = lineChart($('#trendCurve'), { labels: d.curve.dates, datasets: sets, yFormat: (v) => num(v, 1), logScale: true });
    clear($('#trendLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
  });
  clear($('#crises')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Sell-off'), h('th', { class: 'r' }, 'Trend'), h('th', { class: 'r' }, 'S&P 500'), h('th', { class: 'r' }, 'NIFTY 50'))),
    h('tbody', {}, ...d.crises.map((c) => h('tr', {}, h('td', {}, h('div', {}, c.name), h('div', { class: 'muted tiny' }, `${dateLabel(c.from)} – ${dateLabel(c.to)}`)),
      h('td', { class: 'r' }, heat(c.trend)), h('td', { class: 'r' }, heat(c['^GSPC'])), h('td', { class: 'r' }, heat(c['^NSEI']))))))),
  h('div', { class: 'chart-note' }, 'Trend followers are usually short the falling markets (and long bonds or the dollar) by the middle of a long sell-off - sudden one-day crashes are harder.'));
  $('#posHint').textContent = `${d.positions.length} markets · rebalanced weekly · book targets ${pct(d.target_vol, { d: 0 })} volatility a year`;
  const cls = { equity: 'Stocks', bond: 'Bonds', commodity: 'Commodities', fx: 'Currency' };
  dataTable($('#positions'), [
    { key: 'name', label: 'Market', render: (r) => h('div', {}, h('b', {}, r.name), h('div', { class: 'muted tiny' }, `${r.symbol} · ${cls[r.asset_class] || r.asset_class}`)) },
    { key: 'signal', label: 'Signal', align: 'r', render: (r) => pill(r.signal > 0 ? `Long ${num(r.signal, 2)}` : r.signal < 0 ? `Short ${num(-r.signal, 2)}` : 'Flat', r.signal > 0 ? 'long' : r.signal < 0 ? 'short' : 'flat') },
    { key: 'weight', label: 'Weight', align: 'r', render: (r) => pctS(r.weight) },
    { key: 'r1M', label: '1 month', align: 'r', render: (r) => delta(r.r1M) },
    { key: 'r3M', label: '3 months', align: 'r', render: (r) => delta(r.r3M) },
    { key: 'r12M', label: '12 months', align: 'r', render: (r) => delta(r.r12M) },
    { key: 'vol', label: 'Volatility', align: 'r', render: (r) => pct(r.vol, { d: 0 }) },
    { key: 'contrib_1y', label: 'Profit, last year', align: 'r', render: (r) => delta(r.contrib_1y, { d: 2 }) },
  ], { compact: true }).set(d.positions);
  const t0 = tokens();
  const net = Object.entries(d.net_by_class);
  const max = Math.max(0.01, ...net.map(([, v]) => Math.abs(v)));
  clear($('#netClass')).append(h('div', { class: 'div-bars' }, ...net.map(([k, v]) => h('div', { class: 'item' }, h('span', { class: 'lbl' }, cls[k] || k),
    h('div', { class: 'zone' }, h('i', { class: `bar ${v >= 0 ? 'pos' : 'neg'}`, style: { width: `${(Math.abs(v) / max) * 50}%`, background: v >= 0 ? t0.upFill : t0.downFill } })),
    h('span', { class: 'num', style: { textAlign: 'right' } }, pctS(v))))),
  h('div', { class: 'chart-note' }, 'Sum of the position weights (after leverage). Currency positions are against the US dollar, e.g. long USD/JPY = long the dollar.'));
  themed(() => {
    const t = tokens();
    const years = [...new Set(Object.values(d.by_year).flatMap((o) => Object.keys(o)))].sort();
    const colors = { equity: t.series[0], bond: t.series[1], commodity: t.series[3], fx: t.series[6] };
    const sets = Object.entries(d.by_year).map(([k, o]) => ({ label: cls[k] || k, data: years.map((y) => o[y] ?? 0), color: colors[k] || t.muted }));
    const ch = stackedBarChart($('#classChart'), { labels: years, datasets: sets, format: (v) => pct(v, { d: 0 }) });
    clear($('#classLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color, box: true }))));
  });
}

tabs();
show();
