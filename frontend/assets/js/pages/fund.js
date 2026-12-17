// fund.js - the model fund: desks -> one fund with leverage and fees.
import { get, post } from '../core/api.js';
import {
  $, clear, debounce, h, initShell, isNum, load, num, onStatus, pct, pctS, seg, tile, usdM,
} from '../core/ui.js';
import { divergingColor, inkOn, lineChart, stackedBarChart, themed, toggleLegend, tokens } from '../core/charts.js';
import { DESKS, deskColor, deskName } from '../core/desks.js';

initShell('fund');
onStatus((st) => { $('#simNote').textContent = st.mode === 'synthetic' ? 'Running on the simulated market (offline demo data).' : ''; });

let DEFAULTS = null;
let cfg = null;
let res = null;

function heat(v, cap = 30) {
  if (!isNum(v)) return h('span', { class: 'muted' }, '—');
  const bg = divergingColor(v * 100, cap);
  return h('span', { class: 'heat-cell', style: { background: bg, color: inkOn(bg) } }, pctS(v));
}

// ---------------------------------------------------------------- controls
function slider(label, color, value, min, max, step, format, onInput) {
  const out = h('output', {}, format(value));
  const input = h('input', { type: 'range', min, max, step, value, 'aria-label': label });
  input.addEventListener('input', () => { out.textContent = format(Number(input.value)); onInput(Number(input.value)); });
  return h('div', { class: 'slider' }, h('label', {}, color ? h('i', { style: { background: color } }) : null, label), input, out);
}
function buildControls() {
  const box = clear($('#controls'));
  const rerun = debounce(run, 400);
  const total = () => Object.values(cfg.alloc).reduce((a, b) => a + b, 0) || 1;
  const shareText = (k) => () => `${Math.round((cfg.alloc[k] / total()) * 100)}%`;
  const allocOuts = {};
  const allocBox = h('div', { class: 'sliders' }, ...DESKS.map((d) => {
    const el = slider(d.name, deskColor(d.key), Math.round(cfg.alloc[d.key] * 100), 0, 100, 5, () => shareText(d.key)(), (v) => {
      cfg.alloc[d.key] = v / 100;
      Object.entries(allocOuts).forEach(([k, o]) => { o.textContent = shareText(k)(); });
      rerun();
    });
    allocOuts[d.key] = el.querySelector('output');
    return el;
  }));
  const lev = slider('Leverage (x the desks\' risk)', null, cfg.leverage, 0.5, 3, 0.25, (v) => `${v.toFixed(2)}x`, (v) => { cfg.leverage = v; rerun(); });
  const mf = slider('Management fee (a year, on assets)', null, cfg.mgmt_fee * 100, 0, 3, 0.25, (v) => `${v.toFixed(2)}%`, (v) => { cfg.mgmt_fee = v / 100; rerun(); });
  const pf = slider('Performance fee (on profits)', null, cfg.perf_fee * 100, 0, 30, 5, (v) => `${v.toFixed(0)}%`, (v) => { cfg.perf_fee = v / 100; rerun(); });
  const hurdle = seg([['none', 'Above high-water mark'], ['cash', '+ T-bill hurdle']], cfg.hurdle, (v) => { cfg.hurdle = v; run(); }, { label: 'Performance fee hurdle' });
  const aum = seg([[100e6, '$100M'], [1e9, '$1B'], [10e9, '$10B']], cfg.aum, (v) => { cfg.aum = v; run(); }, { label: 'Starting assets' });
  const start = seg([[null, 'All years'], ['2012', 'Since 2012'], ['2018', 'Since 2018'], ['2022', 'Since 2022']], cfg.start, (v) => { cfg.start = v; run(); },
    { label: 'Start year' });
  box.append(
    h('h3', { style: { margin: '0 0 8px' } }, 'Capital by desk'), allocBox,
    h('h3', { style: { margin: '16px 0 8px' } }, 'Risk and fees'), h('div', { class: 'sliders' }, lev, mf, pf),
    h('div', { class: 'controls mt' },
      h('div', { class: 'field' }, h('label', {}, 'Performance fee charged'), hurdle.el),
      h('div', { class: 'field' }, h('label', {}, 'Starting assets'), aum.el),
      h('div', { class: 'field' }, h('label', {}, 'Period'), start.el)));
}

// ------------------------------------------------------------------ render
function renderKpis() {
  const n = res.stats.net; const g = res.stats.gross; const spx = res.stats['S&P 500'] || {};
  const ab = res.alpha_beta || {};
  const e = res.economics;
  clear($('#kpis')).append(
    tile('Investors\' return a year', pct(n.cagr), h('span', {}, `before fees ${pct(g.cagr)} · S&P 500 ${pct(spx.cagr)}`)),
    tile('Sharpe ratio (net)', num(n.sharpe, 2), h('span', {}, `return per unit of risk · S&P 500 ${num(spx.sharpe, 2)}`)),
    tile('Worst fall (net)', pct(n.max_dd), h('span', {}, `S&P 500 ${pct(spx.max_dd)}`), { cls: 'down' }),
    tile('Beta to the S&P 500', num(ab.beta, 2), h('span', {}, `correlation ${num(ab.corr, 2)} - near 0 = market-neutral`)),
    tile('Investors\' profit', usdM(e.investor_profit, true), h('span', {}, `${usdM(res.aum_start)} grew to ${usdM(res.aum_end)}`)),
    tile('Fees earned by the manager', usdM(e.fees), h('span', {}, `${pct(e.fee_share, { d: 0 })} of the gross profit`)),
  );
  $('#asOf').textContent = `Monthly results ${res.start.slice(0, 7)} to ${res.as_of.slice(0, 7)}`;
}

function renderNav() {
  themed(() => {
    const t = tokens();
    const c = res.curves;
    const labels = c.net.dates;
    const pick = (k) => (c[k] ? c[k].values : null);
    const sets = [
      { label: 'Alphafunds - investors (net of fees)', key: 'net', color: t.accent, width: 2.6 },
      { label: 'Before fees (gross)', key: 'gross', color: t.accent, dashed: true, width: 1.6 },
      { label: 'S&P 500', key: 'S&P 500', color: t.series[4], width: 1.6 },
      { label: 'NIFTY 50 (₹)', key: 'NIFTY 50', color: t.series[6], width: 1.6 },
      { label: '60/40 stocks/bonds', key: '60/40', color: t.series[5], width: 1.6 },
    ].filter((s) => pick(s.key));
    const chart = lineChart($('#navChart'), {
      labels, yFormat: (v) => num(v, 0), logScale: $('#logScale').checked,
      datasets: sets.map((s) => ({ label: s.label, data: pick(s.key), color: s.color, dashed: s.dashed, width: s.width })),
    });
    clear($('#navLegend')).append(toggleLegend(chart, sets.map((s) => ({ label: s.label, color: s.color }))));
  });
  const n = res.stats.net; const spx = res.stats['S&P 500'] || {};
  $('#navNote').textContent = `$100 invested in ${res.start.slice(0, 4)} became $${num(100 * (1 + n.total), 0)} for investors after fees `
    + `(${pct(n.cagr)} a year, worst fall ${pct(n.max_dd)}); the S&P 500 index became $${num(100 * (1 + (spx.total ?? 0)), 0)} with a worst fall of ${pct(spx.max_dd)}. `
    + 'Indices are price returns (no dividends); NIFTY 50 in rupees. Click a legend item to hide it.';
}

function renderDesks() {
  const now = res.desk_now || {};
  const byKey = Object.fromEntries(res.desk_stats.map((d) => [d.desk, d]));
  clear($('#deskCards')).append(...DESKS.map((d) => {
    const s = byKey[d.key];
    return h('a', { class: 'card desk-card', href: d.href, style: { '--desk': deskColor(d.key) } },
      h('h3', {}, d.name, h('span', { class: 'pill' }, s ? `${pct(s.alloc, { d: 0 })} of capital` : 'off')),
      h('div', { class: 'muted small' }, d.what),
      h('div', { class: 'now' }, h('b', {}, 'Now: '), now[d.key] || '—'),
      s ? h('div', { class: 'nums' },
        h('span', {}, h('b', {}, pct(s.cagr)), 'a year'),
        h('span', {}, h('b', {}, num(s.sharpe, 2)), 'Sharpe'),
        h('span', {}, h('b', {}, pct(s.max_dd)), 'worst fall'),
        h('span', {}, h('b', {}, num(s.corr_spx, 2)), 'corr. S&P')) : h('div', { class: 'muted small' }, 'No capital allocated'));
  }));
}

function renderWaterfall() {
  const t = tokens();
  const items = res.waterfall;
  let run = 0;
  const bars = items.map((it) => { const from = run; run += it.value; return { ...it, from, to: run }; });
  const total = run;
  const xs = [0, total, ...bars.flatMap((b) => [b.from, b.to])];
  const lo = Math.min(...xs); const hi = Math.max(...xs); const span = hi - lo || 1;
  const color = (label, v) => {
    const d = DESKS.find((x) => x.name === label);
    if (d) return v >= 0 ? deskColor(d.key) : t.downFill;
    if (/fee/i.test(label)) return t.downFill;
    return t.muted;
  };
  const row = (label, from, to, v, cls = '') => h('div', { class: `item ${cls}` }, h('span', { class: 'lbl' }, label),
    h('div', { class: 'track' }, h('i', { class: 'bar', style: { left: `${((Math.min(from, to) - lo) / span) * 100}%`, width: `${Math.max(0.4, (Math.abs(to - from) / span) * 100)}%`, background: cls ? t.text : color(label, v) } })),
    h('span', { class: `num r ${v < 0 ? 'down' : ''}`, style: { textAlign: 'right' } }, usdM(v, true)));
  clear($('#waterfall')).append(h('div', { class: 'waterfall' },
    ...bars.map((b) => row(b.label, b.from, b.to, b.value)),
    row('Investors\' profit', 0, total, total, 'total')));
  $('#wfHint').textContent = `${res.start.slice(0, 7)} to ${res.as_of.slice(0, 7)}, starting with ${usdM(res.aum_start)} - each bar starts where the previous one ended`;
}

function renderEcon() {
  const e = res.economics; const c = res.config;
  const g = res.stats.gross; const n = res.stats.net;
  const lastYear = res.by_year[res.by_year.length - 1];
  const kv = (k, v, sub) => h('div', {}, h('div', { class: 'k' }, k), h('div', { class: 'v' }, v), sub ? h('div', { class: 'muted small' }, sub) : null);
  clear($('#econ')).append(
    h('div', { class: 'kv' },
      kv('Gross profit', usdM(e.gross_profit), 'strategies + cash, before fees'),
      kv('Management fees', usdM(e.mgmt), `${pct(c.mgmt_fee, { d: 2 })} of assets every year`),
      kv('Performance fees', usdM(e.perf), `${pct(c.perf_fee, { d: 0 })} of profits above the high-water mark`),
      kv('Investors kept', usdM(e.investor_profit), e.gross_profit > 0 ? `${pct(1 - e.fee_share, { d: 0 })} of the gross profit` : ''),
      kv('Fee drag a year', pct(g.cagr - n.cagr, { d: 2 }), `gross ${pct(g.cagr)} → net ${pct(n.cagr)}`),
      kv('High-water mark now', usdM(res.hwm), res.aum_end < res.hwm ? `fund is ${pct(res.aum_end / res.hwm - 1)} below it - no performance fee until it's regained` : 'the fund is at its peak'),
    ),
    h('ol', { class: 'insights', style: { marginTop: '14px' } },
      h('li', {}, h('b', {}, 'The management fee is paid in good years and bad: '), `on ${usdM(res.aum_end)} of assets that's about ${usdM(res.aum_end * c.mgmt_fee)} a year - salaries, data, offices.`),
      h('li', {}, h('b', {}, 'The performance fee is the prize: '), lastYear ? `in ${lastYear.year} investors earned ${pctS(lastYear.net_ret)} after fees and the fund charged ${usdM(-lastYear.perf)} in performance fees.` : ''),
      h('li', {}, h('b', {}, 'The high-water mark protects investors: '), 'after a losing year the fund earns no performance fee until investors are back above their previous peak.')));
}

function renderYears() {
  themed(() => {
    const t = tokens();
    const ys = res.by_year;
    const sets = [
      ...res.used.map((k) => ({ label: deskName(k), data: ys.map((y) => y[k]), color: deskColor(k) })),
      { label: 'Cash (T-bills)', data: ys.map((y) => y.cash), color: t.muted },
      { label: 'Fees', data: ys.map((y) => y.mgmt + y.perf), color: t.downFill },
    ];
    const chart = stackedBarChart($('#yearChart'), { labels: ys.map((y) => y.year), datasets: sets, format: (v) => usdM(v) });
    clear($('#yearLegend')).append(toggleLegend(chart, sets.map((s) => ({ label: s.label, color: s.color, box: true }))));
  });
  const benches = Object.keys(res.stats).filter((k) => !['gross', 'net'].includes(k));
  const rows = [...res.by_year].reverse();
  clear($('#yearTable')).append(h('div', { class: 'table-wrap', style: { maxHeight: '360px', overflow: 'auto' } },
    h('table', { class: 'data compact' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Year'), h('th', { class: 'r' }, 'Before fees'), h('th', { class: 'r' }, 'Investors (net)'),
        ...benches.map((b) => h('th', { class: 'r' }, b)), h('th', { class: 'r' }, 'Fees paid'))),
      h('tbody', {}, ...rows.map((y) => h('tr', {}, h('td', {}, y.year), h('td', { class: 'r' }, heat(y.gross_ret)), h('td', { class: 'r' }, heat(y.net_ret)),
        ...benches.map((b) => h('td', { class: 'r' }, heat(y[`bench_${b}`]))), h('td', { class: 'r num' }, usdM(-(y.mgmt + y.perf)))))))));
}

function renderCorr() {
  const { desks, matrix } = res.desk_corr;
  const cell = (v, same) => {
    const bg = same ? 'transparent' : divergingColor(v * 3, 3);
    return h('td', { style: { background: bg, color: same ? 'var(--muted)' : inkOn(bg) } }, num(v, 2));
  };
  clear($('#corr')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'matrix' },
    h('thead', {}, h('tr', {}, h('th', {}), ...desks.map((d) => h('th', {}, deskName(d).split(' ')[0])))),
    h('tbody', {}, ...desks.map((d, i) => h('tr', {}, h('th', { style: { textAlign: 'left' } }, deskName(d)), ...matrix[i].map((v, j) => cell(v, i === j))))))));
}

function renderRisk() {
  const r = res.risk;
  const n = res.stats.net;
  const benches = Object.keys(res.stats).filter((k) => !['gross', 'net'].includes(k));
  clear($('#risk')).append(
    h('div', { class: 'kpis three' },
      tile('1-in-20 bad month', pct(-r.var95), 'historical 95% value-at-risk', { cls: 'down' }),
      tile('1-in-100 bad month', pct(-r.var99), '99% value-at-risk', { cls: 'down' }),
      tile('Worst month', pct(n.worst), n.worst_date ? n.worst_date.slice(0, 7) : '', { cls: 'down' })),
    h('h3', { style: { margin: '16px 0 6px' } }, 'Stress test: the fund in famous bad months'),
    h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' },
      h('thead', {}, h('tr', {}, h('th', {}, 'Month'), h('th', { class: 'r' }, 'Fund (net)'), ...benches.map((b) => h('th', { class: 'r' }, b)))),
      h('tbody', {}, ...r.stress.map((s) => h('tr', {}, h('td', {}, h('div', {}, s.label), h('div', { class: 'muted tiny' }, s.month)),
        h('td', { class: 'r' }, heat(s.net, 15)), ...benches.map((b) => h('td', { class: 'r' }, heat(s[`bench_${b}`], 15)))))))),
    h('div', { class: 'chart-note' }, 'Value-at-risk: the loss the fund exceeded in only 5% (or 1%) of months. Real funds also limit gross and net exposure, position sizes and drawdowns - see the Playbook.'));
}

function render() {
  renderKpis(); renderNav(); renderDesks(); renderWaterfall(); renderEcon(); renderYears(); renderCorr(); renderRisk();
}

async function run() {
  const out = await load($('#kpis'), () => post('/api/fund', cfg), { label: 'Running the four desks and the fund…' });
  if (out) { res = out; render(); }
}

async function init() {
  const d = await load($('#kpis'), () => get('/api/fund/defaults'));
  if (!d) return;
  DEFAULTS = d.defaults;
  cfg = JSON.parse(JSON.stringify({ ...DEFAULTS, start: null }));
  buildControls();
  $('#resetBtn').addEventListener('click', () => { cfg = JSON.parse(JSON.stringify({ ...DEFAULTS, start: null })); buildControls(); run(); });
  $('#logScale').addEventListener('change', () => res && renderNav());
  run();
}
init();
