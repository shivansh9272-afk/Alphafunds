// desks.js - the four trading desks: names, pages, colours (fixed order, never
// re-assigned when a desk is switched off) and a one-line description.
import { tokens } from './charts.js';

export const DESKS = [
  { key: 'macro', name: 'Macro & Commodities', href: '/macro.html', i: 0,
    what: 'Bets on how big economic forces - oil shocks, wars, interest rates - move whole markets and sectors.' },
  { key: 'equity', name: 'Long/Short Equity', href: '/equity.html', i: 1,
    what: 'Buys the stocks its factor models rank best and shorts the worst, so market moves cancel out.' },
  { key: 'quant', name: 'Quant (pairs + trends)', href: '/quant.html', i: 2,
    what: 'Trades gaps between twin stocks that tend to close, and follows trends across 20 global markets.' },
  { key: 'options', name: 'Options & Volatility', href: '/options.html', i: 3,
    what: 'Sells options (insurance) for their premium, hedges the risk, and keeps crash protection.' },
];
export const deskColor = (key) => tokens().series[DESKS.find((d) => d.key === key).i];
export const deskName = (key) => DESKS.find((d) => d.key === key).name;
