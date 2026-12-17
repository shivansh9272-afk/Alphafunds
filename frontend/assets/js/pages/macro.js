// macro.js - Macro & Commodities desk: cross-asset monitor, regimes, oil-shock lab.
import { get, post } from '../core/api.js';
import {
  $, clear, dataTable, dateLabel, debounce, delta, h, initShell, isNum, load, money, num, onStatus, params, pct, pctS, pill, seg, tile, ticker,
} from '../core/ui.js';
import { divergingColor, inkOn, lineChart, sparkline, stackedBarChart, themed, toggleLegend, tokens } from '../core/charts.js';

initShell('macro');
onStatus((st) => { $('#simNote').textContent = st.mode === 'synthetic' ? 'Simulated market (offline demo data).' : ''; });

const GROUPS = [['equity', 'Stock indices'], ['commodity', 'Commodities'], ['fx', 'Currencies'], ['rates', 'Interest rates (%)'],
  ['volatility', 'Volatility'], ['bond', 'Bonds & credit']];
const SHORT = { '^GSPC': 'S&P', '^NSEI': 'NIFTY', 'BZ=F': 'Brent', 'GC=F': 'Gold', 'HG=F': 'Copper', 'INR=X': 'USD/INR',
  'DX-Y.NYB': 'Dollar', '^TNX': 'US 10y', 'TLT': 'Bonds', '^VIX': 'VIX' };
const ROLE = { upstream: 'Producer', downstream: 'State refiner', gas: 'Gas pipelines', refiner: 'Refiner', consumer: 'Airline' };

function heat(v, cap = 20) {
  if (!isNum(v)) return h('span', { class: 'muted' }, '—');
  const bg = divergingColor(v * 100, cap);
  return h('span', { class: 'heat-cell', style: { background: bg, color: inkOn(bg) } }, pctS(v));
}
const chg = (v, points, sym) => {
  if (!points) return delta(v);
  if (!isNum(v)) return h('span', { class: 'muted' }, '—');
  return sym === '^TNX' || sym === '^IRX' ? delta(v * 100, { kind: 'num', d: 0 }) : delta(v, { kind: 'num', d: 2 });
};

// ================================================================ monitor
async function loadMonitor() {
  const m = await load($('#monitor'), () => get('/api/macro/monitor'));
  if (!m) return;
  const t = tokens();
  const head = h('tr', {}, ...['Instrument', 'Last', '1 day', '1 week', '1 month', '3 months', 'Year to date', '1 year', '52-week range', '1-year trend']
    .map((x, i) => h('th', { class: i && i < 8 ? 'r' : '' }, x)));
  const body = h('tbody');
  for (const [g, label] of GROUPS) {
    const rows = m.rows.filter((r) => r.asset_class === g);
    if (!rows.length) continue;
    body.append(h('tr', {}, h('td', { colspan: 10, style: { background: 'var(--card-2)', fontWeight: '700', fontSize: '12px', color: 'var(--text-2)' } },
      label, g === 'rates' ? h('span', { class: 'muted', style: { fontWeight: '500' } }, ' - changes in basis points (0.01%)') : null)));
    for (const r of rows) {
      const pos = r.hi52 > r.lo52 ? ((r.last - r.lo52) / (r.hi52 - r.lo52)) * 100 : 50;
      const up = r.spark.length > 1 && r.spark[r.spark.length - 1] >= r.spark[0];
      body.append(h('tr', {},
        h('td', {}, h('div', { style: { fontWeight: '650' } }, r.name), h('div', { class: 'muted tiny' }, r.symbol)),
        h('td', { class: 'r num' }, num(r.last, r.last < 10 ? 3 : 2)),
        ...['d1', 'w1', 'm1', 'm3', 'ytd', 'y1'].map((k) => h('td', { class: 'r' }, chg(r[k], r.points, r.symbol))),
        h('td', {}, h('div', { class: 'range', title: `52-week low ${num(r.lo52, 2)} · high ${num(r.hi52, 2)}` }, h('i', { style: { left: `${pos}%` } }))),
        h('td', {}, sparkline(r.spark, { width: 110, height: 28, color: up ? t.upFill : t.downFill }))));
    }
  }
  clear($('#monitor')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' }, h('thead', {}, head), body)),
    h('div', { class: 'table-foot muted small' }, `Prices as of ${dateLabel(m.rows[0]?.as_of)}. US dollar in rupees going up = a weaker rupee. Range dot: where today's price sits between the 52-week low and high.`));
  renderRegimes(m.regimes);
  renderCurve(m.curve);
  renderCorr(m.corr);
}

function renderRegimes(regs) {
  const box = clear($('#regimes'));
  const names = { '^GSPC': 'S&P 500', '^NSEI': 'NIFTY 50', 'BZ=F': 'Brent crude' };
  for (const [sym, r] of Object.entries(regs)) {
    if (!r || !r.states) continue;
    const canvas = h('canvas', { 'aria-label': `${names[sym]} probability of turbulent regime` });
    const [calm, turb] = r.states;
    box.append(h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h2', {}, names[sym] || sym), pill(r.p_turbulent_now > 0.5 ? 'Turbulent now' : 'Calm now', r.p_turbulent_now > 0.5 ? 'down' : 'up')),
      h('div', { class: 'regime-kv' },
        h('div', {}, h('div', { class: 'k' }, 'Turbulent now'), h('div', { class: 'v' }, pct(r.p_turbulent_now, { d: 0 }))),
        h('div', {}, h('div', { class: 'k' }, 'Next week'), h('div', { class: 'v' }, pct(r.p_turbulent_next, { d: 0 }))),
        h('div', {}, h('div', { class: 'k' }, 'In 4 weeks'), h('div', { class: 'v' }, pct(r.p_turbulent_4, { d: 0 })))),
      h('div', { class: 'chart-box mt', style: { height: '110px' } }, canvas),
      h('div', { class: 'chart-note' }, `Calm: volatility ${pct(calm.vol, { d: 0 })} a year, lasts ~${num(calm.duration, 0)} weeks on average. `
        + `Turbulent: ${pct(turb.vol, { d: 0 })} a year, ~${num(turb.duration, 0)} weeks. Turbulent ${pct(r.share_turbulent, { d: 0 })} of the last 15 years.`)));
    themed(() => {
      const t = tokens();
      const ch = lineChart(canvas, { labels: r.probs.dates, datasets: [{ label: 'P(turbulent)', data: r.probs.values, color: t.downFill, fill: 'start', width: 1.5 }],
        yFormat: (v) => pct(v, { d: 0 }) });
      ch.options.scales.y.min = 0; ch.options.scales.y.max = 1; ch.options.scales.y.ticks.maxTicksLimit = 3;
      ch.update('none');
    });
  }
}

function renderCurve(c) {
  if (!c) return;
  $('#curveNow').textContent = `Now ${c.now >= 0 ? '+' : ''}${num(c.now, 2)} pts${c.now < 0 ? ' (inverted)' : ''}`;
  themed(() => {
    const t = tokens();
    lineChart($('#curveChart'), { labels: c.dates, datasets: [{ label: '10y - 3m', data: c.values, color: t.series[0], fill: 'origin', width: 1.6 }],
      yFormat: (v) => `${num(v, 1)}` });
  });
}

function renderCorr(c) {
  const cell = (v, same) => {
    const bg = same ? 'transparent' : divergingColor(v * 3, 3);
    return h('td', { style: { background: bg, color: same ? 'var(--muted)' : inkOn(bg) } }, num(v, 2));
  };
  clear($('#corr')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'matrix' },
    h('thead', {}, h('tr', {}, h('th', {}), ...c.symbols.map((s) => h('th', {}, SHORT[s] || s)))),
    h('tbody', {}, ...c.symbols.map((s, i) => h('tr', {}, h('th', { style: { textAlign: 'left' } }, SHORT[s] || s),
      ...c.matrix[i].map((v, j) => cell(v, i === j))))))),
  h('div', { class: 'chart-note' }, 'Yields and VIX: weekly changes; everything else: weekly % returns. Green = move together, red = move opposite.'));
}

// ================================================================ oil lab
let market = params().get('market') === 'US' ? 'US' : 'IN';
let data = null;
let range = '3Y';
let evWindow = 'd20';
let evMeasure = 'raw';
let scen = [];
let horizon = 13;

const cur = () => (data && data.currency) || 'INR';
const companies = () => (data ? data.sensitivity.companies : []);
const colorOf = (sym) => tokens().series[companies().findIndex((c) => c.symbol === sym) % 8];

function marketSeg() {
  clear($('#marketSeg')).append(seg([['IN', 'India · state-run oil & gas'], ['US', 'US · producers, refiners, airlines']], market, (v) => {
    market = v;
    history.replaceState(null, '', `?market=${v}#oil`);
    loadOil();
  }, { label: 'Market' }).el);
}

async function loadOil() {
  const d = await load($('#oilKpis'), () => get(`/api/macro/oil?market=${market}`), { label: 'Measuring oil sensitivities…' });
  if (!d) return;
  data = d;
  scen = d.scenarios.map((s) => ({ ...s, prob: Math.round(s.prob * 100), windfall: Math.round(s.windfall * 100), freeze: Math.round(s.freeze * 100) }));
  $('#hit').value = Math.round(d.assumptions.windfall_hit * 100);
  $('#pass').value = Math.round(d.assumptions.freeze_passthrough * 100);
  $('#passField').classList.toggle('hidden', market !== 'IN');
  renderOilKpis(); renderPrices(); renderSensitivity(); renderRolling(); renderEvents(); buildEditor(); fillPairs(); renderStrategy();
  runSim();
}

function renderOilKpis() {
  const p = data.prices;
  const b = p.series['BZ=F'];
  const last = [...b].reverse().find(isNum);
  const prev = b[Math.max(0, b.length - 5)];
  const reg = data.regime || {};
  const s = data.strategy || {};
  const tiles = [tile('Brent crude', money(last, { d: 2 }), h('span', {}, delta(last / prev - 1), ' in 4 weeks'))];
  if (market === 'IN' && p.series.BRENT_INR) {
    const inr = [...p.series.BRENT_INR].reverse().find(isNum);
    tiles.push(tile('Brent in rupees', money(inr, { currency: 'INR', d: 0 }), `≈ ${money(inr / 159, { currency: 'INR', d: 1 })} a litre of crude - what refiners pay`));
  }
  tiles.push(tile('Oil in a turbulent regime', pct(reg.p_turbulent_now, { d: 0 }), `next week ${pct(reg.p_turbulent_next, { d: 0 })} · regime model`));
  if (s.position !== undefined && s.position !== null) {
    tiles.push(tile('Desk position', s.position > 0 ? 'Long producers' : 'Short producers',
      `Brent 12-week trend ${pctS(Math.exp(s.trend_12w || 0) - 1)}`, { cls: s.position > 0 ? 'up' : 'down' }));
  }
  clear($('#oilKpis')).append(...tiles);
  $('#sensHint').textContent = `${data.label} · weekly data ${data.sensitivity.years} years · Brent now ${money(data.sensitivity.brent, { d: 2 })}`;
}

function renderPrices() {
  clear($('#rangeSeg')).append(seg([['1Y', '1Y'], ['3Y', '3Y'], ['5Y', '5Y'], ['10Y', '10Y'], ['ALL', 'All']], range, (v) => { range = v; renderPrices(); }, { label: 'Period' }).el);
  themed(() => {
    const t = tokens();
    const p = data.prices;
    const years = { '1Y': 1, '3Y': 3, '5Y': 5, '10Y': 10, ALL: 100 }[range];
    const cut = new Date(p.dates[p.dates.length - 1]);
    cut.setFullYear(cut.getFullYear() - years);
    const i0 = Math.max(0, p.dates.findIndex((d) => new Date(d) >= cut));
    const labels = p.dates.slice(i0);
    const rebase = (arr) => {
      const a = arr.slice(i0);
      const base = a.find(isNum);
      return a.map((v) => (isNum(v) && base ? (v / base) * 100 : null));
    };
    const sets = [{ label: 'Brent crude', data: rebase(p.series['BZ=F']), color: t.text, width: 2.6 },
      ...companies().map((c) => ({ label: `${c.ticker}`, data: rebase(p.series[c.symbol]), color: colorOf(c.symbol), width: 1.6 }))];
    const ch = lineChart($('#priceChart'), { labels, datasets: sets, yFormat: (v) => num(v, 0) });
    clear($('#priceLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
  });
}

function renderSensitivity() {
  const t = tokens();
  const betaCell = (v, tt) => h('span', { class: 'num' }, h('b', {}, `${v > 0 ? '+' : ''}${num(v, 2)}`), h('span', { class: 'muted tiny' }, ` t ${num(tt, 1)}`));
  const tbl = dataTable($('#sens'), [
    { key: 'ticker', label: 'Company', render: (r) => h('div', { class: 'sym-cell' }, h('i', { style: { width: '10px', height: '10px', borderRadius: '3px', background: colorOf(r.symbol), display: 'inline-block', flexShrink: '0' } }),
      h('div', { title: r.segment_label }, h('div', { class: 't' }, r.ticker), h('div', { class: 'n' }, `${ROLE[r.segment] || r.segment_label} · ${r.name}`))) },
    { key: 'price', label: 'Price', align: 'r', render: (r) => money(r.price, { currency: cur(), d: 2 }) },
    { key: 'm1', label: '1 month', align: 'r', render: (r) => delta(r.m1) },
    { key: 'y1', label: '1 year', align: 'r', render: (r) => delta(r.y1) },
    { key: 'beta', label: 'Oil beta', align: 'r', title: 'Weekly % move per 1% move in Brent', render: (r) => betaCell(r.beta, r.beta_t) },
    { key: 'beta_up', label: 'Oil rises', align: 'r', render: (r) => betaCell(r.beta_up, r.beta_up_t) },
    { key: 'beta_down', label: 'Oil falls', align: 'r', render: (r) => betaCell(r.beta_down, r.beta_down_t) },
    { key: 'pure_oil', label: 'Pure oil', align: 'r', title: 'After removing the market index and currency moves', render: (r) => betaCell(r.pure_oil, r.pure_oil_t) },
    { key: 'market_beta', label: 'Mkt beta', align: 'r', title: 'Sensitivity to the stock market index', render: (r) => num(r.market_beta, 2) },
    { key: 'r2', label: 'R²', align: 'r', title: 'R-squared: share of weekly moves explained by oil alone', render: (r) => pct(r.r2, { d: 0 }) },
    { key: 'per_10', label: 'If Brent +$10', align: 'r', render: (r) => delta(r.per_10) },
  ], { compact: true });
  tbl.set(companies());
  const max = Math.max(0.01, ...companies().map((c) => Math.abs(c.per_10)));
  clear($('#per10')).append(h('div', { class: 'div-bars wide' }, ...companies().map((c) => {
    const w = (Math.abs(c.per_10) / max) * 50;
    return h('div', { class: 'item' }, h('span', { class: 'lbl' }, `${c.ticker} · ${ROLE[c.segment] || c.segment_label}`),
      h('div', { class: 'zone' }, h('i', { class: `bar ${c.per_10 >= 0 ? 'pos' : 'neg'}`, style: { width: `${w}%`, background: c.per_10 >= 0 ? t.upFill : t.downFill } })),
      h('span', { class: 'num', style: { textAlign: 'right' } }, delta(c.per_10)));
  })), h('div', { class: 'chart-note' }, `From today's Brent price of ${money(data.sensitivity.brent, { d: 2 })}: +$10 is a ${pct(10 / data.sensitivity.brent)} rise.`));
}

function renderRolling() {
  themed(() => {
    const roll = data.sensitivity.rolling;
    const first = Object.values(roll)[0];
    if (!first) return;
    const labels = first.dates;
    const sets = companies().filter((c) => roll[c.symbol]).map((c) => {
      const m = new Map(roll[c.symbol].dates.map((d, i) => [d, roll[c.symbol].values[i]]));
      return { label: c.ticker, data: labels.map((d) => m.get(d) ?? null), color: colorOf(c.symbol), width: 1.5 };
    });
    const ch = lineChart($('#rollChart'), { labels, datasets: sets, yFormat: (v) => num(v, 1) });
    clear($('#rollLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color }))));
  });
}

function renderEvents() {
  clear($('#eventCtl')).append(
    seg([['d1', '1 day'], ['d5', '1 week'], ['d20', '1 month'], ['d60', '3 months']], evWindow, (v) => { evWindow = v; renderEvents(); }, { label: 'Window' }).el,
    seg([['raw', 'Actual'], ['abn', 'vs market']], evMeasure, (v) => { evMeasure = v; renderEvents(); }, { label: 'Measure' }).el);
  const ev = data.events.events;
  const comps = companies();
  const idxName = market === 'IN' ? 'NIFTY 50' : 'S&P 500';
  const kindCls = { war: 'down', opec: 'accent', crisis: 'warn', policy: 'warn', peak: '' };
  const avg = (list, f) => { const v = list.map(f).filter(isNum); return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null; };
  const up = ev.filter((e) => isNum(e.brent[evWindow]) && e.brent[evWindow] > 0.05);
  const dn = ev.filter((e) => isNum(e.brent[evWindow]) && e.brent[evWindow] < -0.05);
  const summary = (label, list) => h('tr', { style: { background: 'var(--card-2)' } },
    h('td', {}, ''), h('td', {}, h('b', {}, label), h('div', { class: 'muted tiny' }, `${list.length} events`)),
    h('td', { class: 'r' }, heat(avg(list, (e) => e.brent[evWindow]), 30)), h('td', { class: 'r' }, heat(avg(list, (e) => e.index[evWindow]))),
    ...comps.map((c) => h('td', { class: 'r' }, heat(avg(list, (e) => e.stocks[c.symbol]?.[evMeasure]?.[evWindow])))));
  clear($('#events')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Date'), h('th', {}, 'Event'), h('th', { class: 'r' }, 'Brent'), h('th', { class: 'r' }, idxName),
      ...comps.map((c) => h('th', { class: 'r' }, c.ticker)))),
    h('tbody', {}, ...[...ev].reverse().map((e) => h('tr', {},
      h('td', { class: 'num' }, dateLabel(e.date, { month: 'short', day: 'numeric', year: 'numeric' })),
      h('td', { title: e.note, style: { whiteSpace: 'normal', minWidth: '220px' } }, h('div', { style: { fontWeight: '650' } }, e.title), h('div', { class: 'muted tiny' }, pill(e.kind, kindCls[e.kind]), ' ', e.note)),
      h('td', { class: 'r' }, heat(e.brent[evWindow], 30)), h('td', { class: 'r' }, heat(e.index[evWindow])),
      ...comps.map((c) => h('td', { class: 'r' }, heat(e.stocks[c.symbol]?.[evMeasure]?.[evWindow]))))),
    summary('Average when oil jumped (> +5%)', up), summary('Average when oil fell (< −5%)', dn)))));
}

// ------------------------------------------------------------- simulator
function buildEditor() {
  const t = $('#scenTable');
  const india = market === 'IN';
  const brentNow = data.sensitivity.brent;
  const rerun = debounce(runSim, 600);
  const numIn = (s, key, attrs, onChange) => {
    const el = h('input', { class: 'input', type: 'number', value: s[key], ...attrs });
    el.addEventListener('input', () => { s[key] = Number(el.value); onChange && onChange(); updateSum(); rerun(); });
    return el;
  };
  const rows = scen.map((s, i) => {
    const chgOut = h('span', { class: 'num' });
    const setChg = () => { chgOut.textContent = pctS(s.brent / brentNow - 1, 0); chgOut.className = `num ${s.brent >= brentNow ? 'up' : 'down'}`; };
    setChg();
    const name = h('input', { class: 'input', type: 'text', value: s.name, 'aria-label': 'Scenario name' });
    name.addEventListener('input', () => { s.name = name.value; });
    return h('tr', {},
      h('td', {}, name),
      h('td', { class: 'r' }, numIn(s, 'prob', { min: 0, max: 100, step: 5, 'aria-label': 'Probability %' })),
      h('td', { class: 'r' }, numIn(s, 'brent', { min: 5, max: 400, step: 1, 'aria-label': 'Brent at horizon' }, setChg)),
      h('td', { class: 'r' }, chgOut),
      h('td', { class: 'r' }, numIn(s, 'vol_mult', { min: 0.2, max: 4, step: 0.1, 'aria-label': 'Volatility multiplier' })),
      h('td', { class: 'r' }, numIn(s, 'windfall', { min: 0, max: 100, step: 5, 'aria-label': 'Windfall tax chance %' })),
      india ? h('td', { class: 'r' }, numIn(s, 'freeze', { min: 0, max: 100, step: 5, 'aria-label': 'Pump price freeze chance %' })) : null,
      h('td', {}, scen.length > 1 ? h('button', { class: 'btn sm ghost', type: 'button', 'aria-label': 'Remove scenario', onclick: () => { scen.splice(i, 1); buildEditor(); runSim(); } }, '✕') : null));
  });
  clear(t).append(
    h('thead', {}, h('tr', {}, h('th', {}, 'Scenario'), h('th', { class: 'r' }, 'Probability %'), h('th', { class: 'r' }, 'Brent at horizon $'),
      h('th', { class: 'r' }, 'vs today'), h('th', { class: 'r', title: 'Oil volatility in this scenario, as a multiple of today\'s' }, 'Volatility ×'),
      h('th', { class: 'r', title: 'Chance the government taxes producers\' windfall profits' }, 'Windfall tax %'),
      india ? h('th', { class: 'r', title: 'Chance pump prices are frozen, so state refiners absorb the rise' }, 'Price freeze %') : null, h('th', {}, ''))),
    h('tbody', {}, ...rows));
  updateSum();
  clear($('#horizonSeg')).append(seg([[4, '1 month'], [13, '3 months'], [26, '6 months'], [52, '1 year']], horizon, (v) => { horizon = v; runSim(); }, { label: 'Horizon' }).el);
}
function updateSum() {
  const sum = scen.reduce((a, s) => a + (Number(s.prob) || 0), 0);
  const el = $('#probSum');
  el.textContent = sum === 100 ? 'Probabilities add up to 100%' : `Probabilities add up to ${sum}% - they will be rescaled to 100%`;
  el.className = `prob-sum ${sum === 100 ? '' : 'bad'}`;
}
function fillPairs() {
  const comps = companies();
  const long = comps.find((c) => c.segment === 'upstream') || comps[0];
  const short = comps.find((c) => c.segment === 'downstream' || c.segment === 'consumer') || comps[comps.length - 1];
  for (const [id, pick] of [['#pairLong', long], ['#pairShort', short]]) {
    const sel = clear($(id));
    comps.forEach((c) => sel.append(h('option', { value: c.symbol, selected: c.symbol === pick.symbol }, `${c.ticker} - ${c.name}`)));
  }
}

let focus = null;
async function runSim() {
  if (!data) return;
  const body = {
    market, horizon_weeks: horizon,
    scenarios: scen.map((s) => ({ name: s.name || 'Scenario', prob: Math.max(0, Number(s.prob) || 0), brent: Math.max(5, Number(s.brent) || data.sensitivity.brent),
      vol_mult: Math.max(0.2, Number(s.vol_mult) || 1), windfall: Math.min(1, Math.max(0, (Number(s.windfall) || 0) / 100)),
      freeze: market === 'IN' ? Math.min(1, Math.max(0, (Number(s.freeze) || 0) / 100)) : 0 })),
    assumptions: { windfall_hit: Math.min(0, Math.max(-0.6, (Number($('#hit').value) || 0) / 100)),
      freeze_passthrough: Math.min(1.5, Math.max(0, (Number($('#pass').value) || 0) / 100)) },
    pair: { long: $('#pairLong').value, short: $('#pairShort').value }, focus,
  };
  if (body.scenarios.every((s) => s.prob === 0)) return;
  const out = $('#simOut');
  const r = await load(out, () => post('/api/macro/oil/simulate', body), { label: 'Simulating 20,000 oil paths…' });
  if (r) renderSim(r);
}

function rangeStrip(c, lo, hi) {
  const x = (v) => `${((v - lo) / (hi - lo)) * 100}%`;
  const t = tokens();
  return h('div', { class: 'range-strip', title: `5%: ${pctS(c.p5)} · 25%: ${pctS(c.p25)} · median ${pctS(c.median)} · 75%: ${pctS(c.p75)} · 95%: ${pctS(c.p95)}` },
    h('i', { class: 'zero', style: { left: x(0) } }),
    h('i', { class: 'span', style: { left: x(c.p5), width: `calc(${x(c.p95)} - ${x(c.p5)})`, background: t.series[0] } }),
    h('i', { class: 'iqr', style: { left: x(c.p25), width: `calc(${x(c.p75)} - ${x(c.p25)})`, background: t.series[0] } }),
    h('i', { class: 'med', style: { left: x(c.median) } }));
}

function renderSim(r) {
  focus = r.focus;
  const t = tokens();
  const hLabel = { 4: '1 month', 13: '3 months', 26: '6 months', 52: '1 year' }[r.horizon_weeks] || `${r.horizon_weeks} weeks`;
  const b = r.brent;
  const worst = [...r.companies].sort((a, z) => z.p_down20 - a.p_down20)[0];
  const best = [...r.companies].sort((a, z) => z.p_up - a.p_up)[0];
  const verdicts = h('div', { class: 'verdicts' },
    h('div', { class: 'verdict' }, h('div', {}, `Brent in ${hLabel}`), h('div', { class: 'big' }, `${money(b.median, { d: 0 })}`),
      h('div', {}, `median (now ${money(b.now, { d: 0 })}) · 90% range ${money(b.p5, { d: 0 })} – ${money(b.p95, { d: 0 })}`),
      h('div', {}, `P(above $100) ${pct(b.p_above_100, { d: 0 })} · P(above $120) ${pct(b.p_above_120, { d: 0 })} · P(below $60) ${pct(b.p_below_60, { d: 0 })}`)),
    h('div', { class: 'verdict' }, h('div', {}, 'Biggest downside risk'), h('div', { class: 'big' }, `${pct(worst.p_down20, { d: 0 })}`),
      h('div', {}, h('b', {}, worst.ticker), ` - chance of falling more than 20% in ${hLabel}; average of its worst 5% of outcomes ${pctS(worst.es5)}`)),
    h('div', { class: 'verdict' }, h('div', {}, 'Most likely to rise'), h('div', { class: 'big' }, `${pct(best.p_up, { d: 0 })}`),
      h('div', {}, h('b', {}, best.ticker), ` - chance of being higher in ${hLabel}; expected ${pctS(best.mean)}`)),
    r.pair ? h('div', { class: 'verdict' }, h('div', {}, `Pair: buy ${ticker(r.pair.long)}, short ${ticker(r.pair.short)}`), h('div', { class: 'big' }, pct(r.pair.p_up, { d: 0 })),
      h('div', {}, `chance of profit · expected ${pctS(r.pair.mean)} · 90% range ${pctS(r.pair.p5)} to ${pctS(r.pair.p95)}. Market moves cancel; what's left is mostly the oil bet.`)) : null);
  const lo = Math.min(-0.05, ...r.companies.map((c) => c.p5));
  const hi = Math.max(0.05, ...r.companies.map((c) => c.p95));
  const tableBox = h('div');
  const histCanvas = h('canvas', { 'aria-label': 'Distribution of the selected company\'s return by scenario' });
  const brentCanvas = h('canvas', { 'aria-label': 'Distribution of Brent at the horizon by scenario' });
  const focusSel = h('select', { class: 'input sm', 'aria-label': 'Company' }, ...r.companies.map((c) => h('option', { value: c.symbol, selected: c.symbol === r.focus }, c.ticker)));
  focusSel.addEventListener('change', () => { focus = focusSel.value; runSim(); });
  const scenTable = h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' },
    h('thead', {}, h('tr', {}, h('th', {}, 'Scenario'), h('th', { class: 'r' }, 'Weight'), h('th', { class: 'r' }, 'Brent (median)'),
      ...r.companies.map((c) => h('th', { class: 'r' }, c.ticker)))),
    h('tbody', {}, ...r.scenarios.map((s) => h('tr', {}, h('td', {}, s.name), h('td', { class: 'r' }, pct(s.prob, { d: 0 })), h('td', { class: 'r num' }, money(s.brent_median, { d: 0 })),
      ...r.companies.map((c) => h('td', { class: 'r' }, heat(s.mean[c.symbol], 30))))))));
  clear($('#simOut')).append(
    h('section', { class: 'card mt' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', {}, `2 · Results: ${hLabel} ahead`),
      h('div', { class: 'hint' }, `${r.paths.toLocaleString()} simulated paths · betas from ${r.estimation.from.slice(0, 4)}–${r.estimation.to.slice(0, 4)} (${r.estimation.weeks} weeks)`))), verdicts),
    h('section', { class: 'card flush mt' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', {}, 'Each company\'s range of outcomes'),
      h('div', { class: 'hint' }, 'Bar: 5th–95th percentile (light) and 25th–75th (dark), dot = median, line = 0%'))), tableBox),
    h('div', { class: 'grid cols-2 mt' },
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', {}, 'Distribution of returns'), h('div', { class: 'hint' }, 'Probability of each outcome, coloured by scenario')), focusSel),
        h('div', { id: 'histLegend' }), h('div', { class: 'chart-box mt', style: { height: '260px' } }, histCanvas)),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', {}, 'Where Brent ends up'), h('div', { class: 'hint' }, 'US$ a barrel at the horizon, by scenario'))),
        h('div', { id: 'brentLegend' }), h('div', { class: 'chart-box mt', style: { height: '260px' } }, brentCanvas))),
    h('section', { class: 'card flush mt' }, h('div', { class: 'card-head' }, h('div', {}, h('h2', {}, 'Expected return by scenario'),
      h('div', { class: 'hint' }, 'The probability-weighted average of these is the "expected return" above'))), scenTable));
  dataTable(tableBox, [
    { key: 'ticker', label: 'Company', render: (c) => h('div', {}, h('b', {}, c.ticker), h('div', { class: 'muted tiny' }, ROLE[c.segment] || c.segment_label)) },
    { key: 'mean', label: 'Expected', align: 'r', render: (c) => delta(c.mean) },
    { key: 'median', label: 'Median', align: 'r', render: (c) => delta(c.median) },
    { key: 'p5', label: 'Range of outcomes', sortable: false, render: (c) => rangeStrip(c, lo, hi) },
    { key: 'p_up', label: 'P(rise)', align: 'r', render: (c) => pct(c.p_up, { d: 0 }) },
    { key: 'p_down10', label: 'P(fall >10%)', align: 'r', render: (c) => pct(c.p_down10, { d: 0 }) },
    { key: 'p_down20', label: 'P(fall >20%)', align: 'r', render: (c) => h('b', { class: c.p_down20 > 0.25 ? 'down' : '' }, pct(c.p_down20, { d: 0 })) },
    { key: 'es5', label: 'Worst 5% avg', align: 'r', title: 'Expected shortfall: the average of the worst 5% of outcomes', render: (c) => delta(c.es5) },
  ], { compact: true }).set(r.companies);
  const scColors = (i) => [t.series[2], t.series[0], t.series[7], t.series[3], t.series[4], t.series[6], t.series[1], t.series[5]][i % 8];
  themed(() => {
    const e = r.hist.edges;
    const labels = e.slice(0, -1).map((x, i) => pctS((x + e[i + 1]) / 2, 0));
    const sets = r.scenarios.map((s, i) => ({ label: s.name, data: r.hist.by_scenario[i], color: scColors(i) }));
    const ch = stackedBarChart(histCanvas, { labels, datasets: sets, format: (v) => pct(v, { d: 1 }) });
    clear($('#histLegend')).append(toggleLegend(ch, sets.map((s) => ({ label: s.label, color: s.color, box: true }))));
    const be = r.brent_hist.edges;
    const bl = be.slice(0, -1).map((x, i) => `$${Math.round((x + be[i + 1]) / 2)}`);
    const bsets = r.scenarios.map((s, i) => ({ label: s.name, data: r.brent_hist.by_scenario[i], color: scColors(i) }));
    const bc = stackedBarChart(brentCanvas, { labels: bl, datasets: bsets, format: (v) => pct(v, { d: 1 }) });
    clear($('#brentLegend')).append(toggleLegend(bc, bsets.map((s) => ({ label: s.label, color: s.color, box: true }))));
  });
}

function renderStrategy() {
  const s = data.strategy;
  if (!s || !s.perf) { clear($('#stratKpis')).append(h('div', { class: 'muted' }, 'Not enough history yet.')); return; }
  const p = s.perf;
  $('#stratHint').textContent = market === 'IN' ? 'Long ONGC + Oil India / short IOC + BPCL + HPCL, flipped with Brent\'s trend'
    : 'Long US oil producers / short airlines, flipped with Brent\'s trend';
  clear($('#stratKpis')).append(
    tile('Return a year', pct(p.cagr), `${p.start.slice(0, 4)}–${p.end.slice(0, 4)}`),
    tile('Sharpe ratio', num(p.sharpe, 2), 'return per unit of risk'),
    tile('Worst fall', pct(p.max_dd), p.dd_trough ? `bottom ${p.dd_trough.slice(0, 7)}` : '', { cls: 'down' }),
    tile('Months positive', pct(p.hit_rate, { d: 0 }), `best ${pctS(p.best)} · worst ${pctS(p.worst)}`));
  themed(() => {
    const t = tokens();
    lineChart($('#stratChart'), { labels: s.curve.dates, datasets: [{ label: 'Oil trade (growth of 1)', data: s.curve.values, color: t.series[0], fill: 'start', width: 1.8 }],
      yFormat: (v) => num(v, 2) });
  });
}

$('#addScen').addEventListener('click', () => {
  if (scen.length >= 8) return;
  scen.push({ name: 'New scenario', prob: 0, brent: Math.round(data.sensitivity.brent), vol_mult: 1, windfall: 0, freeze: 0 });
  buildEditor();
});
$('#resetScen').addEventListener('click', () => { if (data) { scen = data.scenarios.map((s) => ({ ...s, prob: Math.round(s.prob * 100), windfall: Math.round(s.windfall * 100), freeze: Math.round(s.freeze * 100) })); buildEditor(); runSim(); } });
$('#runSim').addEventListener('click', runSim);
for (const id of ['#hit', '#pass', '#pairLong', '#pairShort']) $(id).addEventListener('change', runSim);

marketSeg();
loadMonitor();
loadOil();
