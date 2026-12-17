// options.js - Options & Volatility desk: implied vs realised volatility, backtests, option lab.
import { get } from '../core/api.js';
import {
  $, clear, dataTable, h, initShell, load, num, onStatus, params, pct, pctS, seg, tile,
} from '../core/ui.js';
import { barChart, lineChart, themed, toggleLegend, tokens, xyChart } from '../core/charts.js';

initShell('options');
onStatus((st) => { $('#simNote').textContent = st.mode === 'synthetic' ? 'Simulated market (offline demo data).' : ''; });

let market = params().get('market') === 'IN' ? 'IN' : 'US';
let data = null;
let stratView = 'all';

// ------------------------------------------------------------ Black-Scholes
const erf = (x) => {            // Abramowitz-Stegun 7.1.26 (error < 1.5e-7)
  const s = Math.sign(x); x = Math.abs(x);
  const t = 1 / (1 + 0.3275911 * x);
  const y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-x * x);
  return s * y;
};
const N = (x) => 0.5 * (1 + erf(x / Math.SQRT2));
const n = (x) => Math.exp(-0.5 * x * x) / Math.sqrt(2 * Math.PI);
export function bs(S, K, T, r, v, kind) {
  if (kind === 'stock') return { price: S, delta: 1, gamma: 0, vega: 0, theta: 0 };
  if (T <= 0 || v <= 0) {
    const iv = kind === 'call' ? Math.max(0, S - K) : Math.max(0, K - S);
    return { price: iv, delta: kind === 'call' ? Number(S > K) : -Number(S < K), gamma: 0, vega: 0, theta: 0 };
  }
  const sq = Math.sqrt(T);
  const d1 = (Math.log(S / K) + (r + 0.5 * v * v) * T) / (v * sq);
  const d2 = d1 - v * sq;
  const df = Math.exp(-r * T);
  if (kind === 'call') {
    return { price: S * N(d1) - K * df * N(d2), delta: N(d1), gamma: n(d1) / (S * v * sq), vega: (S * n(d1) * sq) / 100,
      theta: (-(S * n(d1) * v) / (2 * sq) - r * K * df * N(d2)) / 365 };
  }
  return { price: K * df * N(-d2) - S * N(-d1), delta: N(d1) - 1, gamma: n(d1) / (S * v * sq), vega: (S * n(d1) * sq) / 100,
    theta: (-(S * n(d1) * v) / (2 * sq) + r * K * df * N(-d2)) / 365 };
}

// ------------------------------------------------------------------- page
function marketSeg() {
  clear($('#marketSeg')).append(seg([['US', 'S&P 500 · VIX'], ['IN', 'NIFTY 50 · India VIX']], market, (v) => {
    market = v; history.replaceState(null, '', `?market=${v}`); loadDesk();
  }, { label: 'Market' }).el);
}

async function loadDesk() {
  const d = await load($('#kpis'), () => get(`/api/options?market=${market}`), { label: 'Pricing 20 years of options…' });
  if (!d) return;
  data = d;
  const v = d.vol;
  const idx = market === 'IN' ? 'NIFTY 50' : 'S&P 500';
  const vixName = market === 'IN' ? 'India VIX' : 'VIX';
  clear($('#kpis')).append(
    tile(`${vixName} now`, num(v.vix, 1), `higher than on ${pct(v.vix_percentile, { d: 0 })} of days since ${(v.since || '').slice(0, 4)}`),
    tile('Realised volatility', num(v.realised, 1), `${idx}, last 21 trading days, annualised`),
    tile('Premium today', `${v.premium_now > 0 ? '+' : ''}${num(v.premium_now, 1)} pts`, 'implied minus recent realised'),
    tile('Priced-in 1-month move', `±${pct(v.move_1m_pct)}`, `one standard deviation ≈ ±${num(v.move_1m, 0)} points`),
    tile('Long-run premium', `${num(v.vrp_mean, 1)} pts`, `implied beat realised in ${pct(v.vrp_positive, { d: 0 })} of months`));
  $('#volHint').textContent = `${idx}, weekly, last 10 years`;
  themed(() => {
    const t = tokens();
    const s = v.series;
    const sets = [
      { label: `Implied (${vixName})`, data: s.implied, color: t.series[3], width: 2 },
      { label: 'Then realised (next 21 days)', data: s.forward, color: t.series[0], width: 1.5 },
      { label: 'Recent realised (past 21 days)', data: s.realised, color: t.muted, width: 1, dashed: true },
    ];
    const ch = lineChart($('#volChart'), { labels: s.dates, datasets: sets, yFormat: (x) => num(x, 0) });
    clear($('#volLegend')).append(toggleLegend(ch, sets.map((x) => ({ label: x.label, color: x.color }))));
    const ys = Object.keys(v.vrp_by_year);
    barChart($('#vrpChart'), { labels: ys, values: ys.map((y) => v.vrp_by_year[y]), format: (x) => num(x, 1),
      colors: ys.map((y) => (v.vrp_by_year[y] >= 0 ? t.upFill : t.downFill)), tipLabel: 'volatility points' });
  });
  clear($('#probs')).append(h('div', { class: 'table-wrap' }, h('table', { class: 'data compact' },
    h('thead', {}, h('tr', {}, h('th', {}, 'In one month'), h('th', { class: 'r' }, 'Options imply'), h('th', { class: 'r' }, 'History'))),
    h('tbody', {}, ...v.probs.map((p) => h('tr', {}, h('td', { style: { whiteSpace: 'normal' } }, `${idx} ${p.move < 0 ? 'falls' : 'rises'} more than ${pct(Math.abs(p.move), { d: 0 })}`),
      h('td', { class: 'r num' }, pct(p.implied, { d: 1 })), h('td', { class: 'r num' }, pct(p.historical, { d: 1 }))))))),
  h('div', { class: 'chart-note' }, 'Options price a smooth bell curve with today\'s implied volatility (risk-neutral probabilities, which include the insurance premium). History: share of all 21-day periods in the data. '
    + 'When options imply more than history, insurance is expensive - good for sellers; when less, protection is cheap.'));
  renderStrategies();
  initLab();
}

function renderStrategies() {
  const s = data.strategies;
  const keys = ['short_straddle', 'hedged_straddle', 'tail_hedge'];
  $('#stratHint').textContent = `${s.months} monthly trades on the ${market === 'IN' ? 'NIFTY 50' : 'S&P 500'} · average premium collected ${pct(s.avg_premium, { d: 1 })} of the index a month`;
  dataTable($('#stratTable'), [
    { key: 'label', label: 'Trade', render: (r) => h('div', {}, h('b', {}, r.label), h('div', { class: 'muted tiny' }, r.note)) },
    { key: 'mean', label: 'Average a month', align: 'r', render: (r) => pctS(r.mean, 2) },
    { key: 'hit', label: 'Months won', align: 'r', render: (r) => pct(r.hit, { d: 0 }) },
    { key: 'sharpe', label: 'Sharpe', align: 'r', render: (r) => num(r.sharpe, 2) },
    { key: 'skew', label: 'Skew', align: 'r', title: 'Negative = rare large losses; positive = rare large gains', render: (r) => num(r.skew, 1) },
    { key: 'best', label: 'Best month', align: 'r', render: (r) => pctS(r.best, 1) },
    { key: 'worst', label: 'Worst months', sortable: false, render: (r) => h('span', { class: 'small' }, r.worst.slice(0, 3).map((w) => `${w.date} ${pctS(w.pnl, 1)}`).join(' · ')) },
  ], { rowKey: 'key', compact: true }).set(keys.map((k) => ({ key: k, ...s[k],
    note: { short_straddle: 'sell a call + a put at today\'s price, no hedge', hedged_straddle: 'same, but the index is traded daily to cancel the direction',
      tail_hedge: 'pay a small premium for protection against a >10% fall' }[k] })));
  clear($('#stratSeg')).append(seg([['all', 'All three'], ['short_straddle', 'Naked'], ['hedged_straddle', 'Hedged'], ['tail_hedge', 'Crash puts']], stratView,
    (x) => { stratView = x; drawCum(); }, { label: 'Trade' }).el);
  drawCum();
}

function drawCum() {
  themed(() => {
    const t = tokens();
    const s = data.strategies.series;
    const cum = (arr) => { let a = 0; return arr.map((x) => (a += x)); };
    const all = [
      { k: 'short_straddle', label: 'Sell straddle (naked)', color: t.series[1] },
      { k: 'hedged_straddle', label: 'Sell straddle, delta-hedged', color: t.series[0] },
      { k: 'tail_hedge', label: 'Buy 10% out-of-the-money puts', color: t.series[2] },
    ].filter((x) => stratView === 'all' || x.k === stratView);
    const sets = all.map((x) => ({ label: x.label, data: cum(s[x.k]), color: x.color, width: 1.8 }));
    const ch = lineChart($('#cumChart'), { labels: s.dates, datasets: sets, yFormat: (x) => pctS(x, 0) });
    clear($('#cumLegend')).append(toggleLegend(ch, sets.map((x) => ({ label: x.label, color: x.color }))));
  });
}

// --------------------------------------------------------------- option lab
const PRESETS = {
  'Long call': [['call', 1, 1.0]],
  'Long put (insurance)': [['put', 1, 0.95]],
  'Short straddle (sell volatility)': [['call', -1, 1.0], ['put', -1, 1.0]],
  'Long strangle (buy a big move)': [['call', 1, 1.05], ['put', 1, 0.95]],
  'Bull call spread': [['call', 1, 1.0], ['call', -1, 1.05]],
  'Iron condor': [['put', 1, 0.9], ['put', -1, 0.95], ['call', -1, 1.05], ['call', 1, 1.1]],
  'Protective put (stock + put)': [['stock', 1, 1.0], ['put', 1, 0.95]],
  'Covered call (stock - call)': [['stock', 1, 1.0], ['call', -1, 1.05]],
};
const lab = { preset: 'Short straddle (sell volatility)', S: 100, days: 30, iv: 18, r: 4, legs: [] };

function initLab() {
  const v = data.vol;
  lab.S = Math.round(v.level);
  lab.iv = Math.round(v.vix * 0.92 * 10) / 10;
  lab.r = Math.round((data.rate || 0.04) * 1000) / 10;
  setPreset(lab.preset);
  const inp = (key, label, attrs) => {
    const el = h('input', { class: 'input', type: 'number', value: lab[key], ...attrs });
    el.addEventListener('input', () => { lab[key] = Number(el.value); priceLab(); });
    return h('div', { class: 'field' }, h('label', {}, label), el);
  };
  const sel = h('select', { class: 'input' }, ...Object.keys(PRESETS).map((k) => h('option', { selected: k === lab.preset }, k)));
  sel.addEventListener('change', () => { setPreset(sel.value); });
  clear($('#labInputs')).append(
    h('div', { class: 'field', style: { minWidth: '250px' } }, h('label', {}, 'Strategy'), sel),
    inp('S', `${market === 'IN' ? 'NIFTY 50' : 'S&P 500'} level`, { min: 1, step: 1 }),
    inp('days', 'Days to expiry', { min: 1, max: 730, step: 1 }),
    inp('iv', 'Implied volatility %', { min: 1, max: 200, step: 0.5 }),
    inp('r', 'Interest rate %', { min: -2, max: 30, step: 0.1 }));
}
function setPreset(name) {
  lab.preset = name;
  lab.legs = PRESETS[name].map(([kind, qty, k]) => ({ kind, qty, strike: Math.round(lab.S * k) }));
  drawLegs();
}
function drawLegs() {
  const rows = lab.legs.map((l, i) => {
    const kind = h('select', { class: 'input', 'aria-label': 'Instrument' }, ...['call', 'put', 'stock'].map((k) => h('option', { value: k, selected: l.kind === k }, k)));
    kind.addEventListener('change', () => { l.kind = kind.value; drawLegs(); });
    const qty = h('input', { class: 'input', type: 'number', step: 1, value: l.qty, 'aria-label': 'Quantity (negative = sell)' });
    qty.addEventListener('input', () => { l.qty = Number(qty.value); priceLab(); });
    const strike = h('input', { class: 'input', type: 'number', step: 1, value: l.strike, disabled: l.kind === 'stock', 'aria-label': 'Strike' });
    strike.addEventListener('input', () => { l.strike = Number(strike.value); priceLab(); });
    return h('tr', {}, h('td', {}, kind), h('td', {}, qty), h('td', {}, strike), h('td', { class: 'r num', dataset: { leg: i, f: 'price' } }),
      h('td', { class: 'r num', dataset: { leg: i, f: 'delta' } }), h('td', { class: 'r num', dataset: { leg: i, f: 'vega' } }), h('td', { class: 'r num', dataset: { leg: i, f: 'theta' } }),
      h('td', {}, h('button', { class: 'btn sm ghost', type: 'button', 'aria-label': 'Remove leg', onclick: () => { lab.legs.splice(i, 1); drawLegs(); } }, '✕')));
  });
  clear($('#legs')).append(h('thead', {}, h('tr', {}, h('th', {}, 'Instrument'), h('th', {}, 'Quantity (− = sell)'), h('th', {}, 'Strike'),
    h('th', { class: 'r' }, 'Price'), h('th', { class: 'r' }, 'Delta'), h('th', { class: 'r' }, 'Vega'), h('th', { class: 'r' }, 'Theta / day'), h('th', {}, ''))),
  h('tbody', {}, ...rows));
  priceLab();
}

function priceLab() {
  const T = Math.max(0, lab.days) / 365; const v = Math.max(0.001, lab.iv / 100); const r = lab.r / 100; const S = lab.S;
  if (!(S > 0)) return;
  let cost = 0; const tot = { delta: 0, gamma: 0, vega: 0, theta: 0 };
  lab.legs.forEach((l, i) => {
    const g = bs(S, l.strike, T, r, v, l.kind);
    cost += l.qty * g.price;
    for (const k of Object.keys(tot)) tot[k] += l.qty * g[k];
    const set = (f, txt) => { const el = document.querySelector(`[data-leg="${i}"][data-f="${f}"]`); if (el) el.textContent = txt; };
    set('price', num(g.price, 2)); set('delta', num(g.delta, 2)); set('vega', num(g.vega, 2)); set('theta', num(g.theta, 2));
  });
  // payoff at expiry and value today across a price range
  const xs = []; const expiry = []; const today = [];
  for (let k = 0; k <= 120; k++) {
    const x = S * (0.7 + (0.6 * k) / 120);
    xs.push(x);
    let pe = 0; let pt = 0;
    for (const l of lab.legs) {
      pe += l.qty * (l.kind === 'stock' ? x : l.kind === 'call' ? Math.max(0, x - l.strike) : Math.max(0, l.strike - x));
      pt += l.qty * bs(x, l.strike, T, r, v, l.kind).price;
    }
    expiry.push(pe - cost); today.push(pt - cost);
  }
  // break-evens, extremes and the (risk-neutral) chance of profit at expiry
  const be = [];
  for (let i = 1; i < xs.length; i++) if ((expiry[i - 1] < 0) !== (expiry[i] < 0)) be.push(xs[i - 1] + (xs[i] - xs[i - 1]) * (-expiry[i - 1] / (expiry[i] - expiry[i - 1])));
  let pProfit = 0; const steps = 400;
  for (let i = 0; i < steps; i++) {
    const z = -4 + (8 * (i + 0.5)) / steps;
    const x = S * Math.exp((r - 0.5 * v * v) * T + v * Math.sqrt(Math.max(T, 1e-9)) * z);
    let pe = 0;
    for (const l of lab.legs) pe += l.qty * (l.kind === 'stock' ? x : l.kind === 'call' ? Math.max(0, x - l.strike) : Math.max(0, l.strike - x));
    if (pe - cost > 0) pProfit += n(z) * (8 / steps);
  }
  const slopeR = expiry[expiry.length - 1] - expiry[expiry.length - 2];
  const slopeL = expiry[1] - expiry[0];
  const maxP = Math.max(...expiry); const maxL = Math.min(...expiry);
  const unlimitedUp = slopeR > 1e-9; const unlimitedDown = slopeR < -1e-9 || slopeL > 1e-9;
  themed(() => {
    const t = tokens();
    const sets = [{ label: 'Profit at expiry', data: expiry, color: t.accent, width: 2.4 },
      { label: `Value today (${lab.days} days left)`, data: today, color: t.series[0], width: 1.5, dashed: true }];
    const ch = xyChart($('#payoffChart'), { labels: xs, datasets: sets, xFormat: (x) => num(x, 0), yFormat: (y) => num(y, 0) });
    clear($('#payoffLegend')).append(toggleLegend(ch, sets.map((x) => ({ label: x.label, color: x.color }))));
  });
  const kv = (k, val, sub) => h('div', {}, h('div', { class: 'k' }, k), h('div', { class: 'v' }, val), sub ? h('div', { class: 'muted small' }, sub) : null);
  clear($('#labOut')).append(h('div', { class: 'kv' },
    kv(cost >= 0 ? 'You pay (debit)' : 'You collect (credit)', num(Math.abs(cost), 2), `${pct(Math.abs(cost) / S, { d: 2 })} of the index`),
    kv('Chance of profit at expiry', pct(pProfit, { d: 0 }), 'risk-neutral, from the implied volatility'),
    kv('Break-even', be.length ? be.map((x) => num(x, 0)).join(' and ') : '—', be.length ? be.map((x) => pctS(x / S - 1, 1)).join(' / ') : ''),
    kv('Best case', unlimitedUp ? 'Unlimited' : num(maxP, 0), 'within ±30% of today'),
    kv('Worst case', unlimitedDown && slopeR < 0 ? 'Unlimited' : num(maxL, 0), maxL < -S * 0.2 ? 'large - size it carefully' : ''),
    kv('Delta', num(tot.delta, 2), 'points gained per 1-point rise'),
    kv('Gamma', num(tot.gamma, 4), tot.gamma < 0 ? 'short gamma: hurt by big moves' : 'long gamma: helped by big moves'),
    kv('Vega', num(tot.vega, 2), 'gain if implied vol rises 1 point'),
    kv('Theta', num(tot.theta, 2), tot.theta > 0 ? 'earned per day from time decay' : 'paid per day in time decay')));
}

$('#addLeg').addEventListener('click', () => { lab.legs.push({ kind: 'call', qty: 1, strike: Math.round(lab.S) }); drawLegs(); });
marketSeg();
loadDesk();
