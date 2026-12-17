// playbook.js - the two calculators on the Playbook page.
import { $, clear, h, initShell, money, num, pct } from '../core/ui.js';

initShell('playbook');

function field(label, value, attrs, onInput) {
  const el = h('input', { class: 'input', type: 'number', value, ...attrs });
  el.addEventListener('input', () => onInput(Number(el.value)));
  return h('div', { class: 'field' }, h('label', {}, label), el);
}
const kv = (k, v, sub) => h('div', {}, h('div', { class: 'k' }, k), h('div', { class: 'v' }, v), sub ? h('div', { class: 'muted small' }, sub) : null);

// ------------------------------------------------------------ fee calculator
const fee = { aum: 1000, gross: 12, mgmt: 2, perf: 20, hurdle: 0 };
function feeCalc() {
  const A = fee.aum * 1e6;
  const g = (fee.gross / 100) * A;
  const m = (fee.mgmt / 100) * A;
  const hurdle = (fee.hurdle / 100) * A;
  const p = Math.max(0, g - m - hurdle) * (fee.perf / 100);
  const inv = g - m - p;
  clear($('#feeOut')).append(
    kv('Gross profit', money(g, { compact: true }), `${num(fee.gross, 1)}% on ${money(A, { compact: true })}`),
    kv('Management fee', money(m, { compact: true }), 'paid even in a losing year'),
    kv('Performance fee', money(p, { compact: true }), `${num(fee.perf, 0)}% of profit after the management fee${fee.hurdle ? ' and hurdle' : ''}`),
    kv('Manager earns', money(m + p, { compact: true }), g > 0 ? `${pct((m + p) / g, { d: 0 })} of the gross profit` : ''),
    kv('Investors keep', money(inv, { compact: true }), `${pct(inv / A)} net return`));
}
clear($('#feeInputs')).append(
  field('Fund size ($ million)', fee.aum, { min: 1, step: 50 }, (v) => { fee.aum = v; feeCalc(); }),
  field('Gross return %', fee.gross, { step: 1 }, (v) => { fee.gross = v; feeCalc(); }),
  field('Management fee %', fee.mgmt, { min: 0, max: 5, step: 0.25 }, (v) => { fee.mgmt = v; feeCalc(); }),
  field('Performance fee %', fee.perf, { min: 0, max: 50, step: 5 }, (v) => { fee.perf = v; feeCalc(); }),
  field('Hurdle %', fee.hurdle, { min: 0, max: 20, step: 0.5 }, (v) => { fee.hurdle = v; feeCalc(); }));
feeCalc();

// ------------------------------------------------- fundamental law of active management
const fl = { ic: 0.05, bets: 100, vol: 10 };
const N = (x) => 0.5 * (1 + Math.tanh(Math.sqrt(2 / Math.PI) * (x + 0.044715 * x ** 3)));   // normal CDF (very close approximation)
function flCalc() {
  const ir = fl.ic * Math.sqrt(Math.max(0, fl.bets));
  const alpha = ir * (fl.vol / 100);
  const hit = 0.5 + Math.asin(Math.max(-1, Math.min(1, fl.ic))) / Math.PI;
  clear($('#flOut')).append(
    kv('Each bet is right', pct(hit, { d: 1 }), 'of the time (0.5 + arcsin(IC)/π)'),
    kv('Information ratio', num(ir, 2), 'alpha ÷ its volatility'),
    kv('Expected alpha a year', pct(alpha, { d: 1 }), `at ${num(fl.vol, 0)}% risk`),
    kv('Chance of a losing year', pct(N(-ir), { d: 0 }), 'if returns are roughly normal'));
}
clear($('#flInputs')).append(
  field('Skill: IC', fl.ic, { min: -0.5, max: 0.5, step: 0.01 }, (v) => { fl.ic = v; flCalc(); }),
  field('Breadth: independent bets a year', fl.bets, { min: 1, max: 10000, step: 10 }, (v) => { fl.bets = v; flCalc(); }),
  field('Risk taken (volatility %)', fl.vol, { min: 1, max: 40, step: 1 }, (v) => { fl.vol = v; flCalc(); }));
flCalc();
