# Alphafunds — a model multi-strategy hedge fund

Alphafunds shows how a hedge fund works from the inside. It runs four trading
desks on real US and Indian market data, combines them into one fund with
leverage, risk limits and "2 and 20" fees, and explains every number in
plain language.

| Desk | What it does | How it makes money |
|---|---|---|
| **Macro & Commodities** | Cross-asset monitor, crisis-regime model, and an **oil-shock lab** for India's state-run oil & gas companies (ONGC, Oil India, IOC, BPCL, HPCL, GAIL) and US producers, refiners and airlines | Turns scenarios (war, OPEC, ceasefire) into probabilities; trades producers vs oil users |
| **Long/Short Equity** | Factor models (momentum, value proxy, low volatility, reversal) on 79 US and 47 Indian large caps | Buys the best-ranked stocks, shorts the worst, market-neutral |
| **Quant** | Pairs trading (cointegration, walk-forward) and trend following on 20 world markets | Gaps between twin stocks closing; long trends, including crashes |
| **Options & Volatility** | Black-Scholes, Greeks, implied vs realised volatility, option lab | Sells overpriced insurance (the variance risk premium), hedges it |
| **The fund** | Risk budgets, cash, leverage, management and performance fees, high-water mark, stress tests | Cash + the desks' alpha − fees |

> **Educational, not investment advice.** Backtests use past data, simple cost
> assumptions and some approximations (see [Limitations](#limitations)).

---

## Quick start

**Windows:** double-click `start.bat`. The first run creates a virtual
environment and installs the packages (a minute or two). Then it opens
**http://localhost:8100**.

**macOS / Linux:** `./start.sh`

**By hand:**

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (source .venv/bin/activate on macOS/Linux)
pip install -r requirements.txt
python run.py                     # live data from Yahoo Finance
python run.py --synthetic         # offline simulated market, no internet needed
python run.py --port 8200 --no-browser
```

You need Python 3.11 or newer. The app was developed with Python 3.14. It
runs on port 8100, so it can run next to Wealthly (port 8000).

On the first live start the app downloads daily prices since 2007 for about
160 instruments (stocks, indices, futures, currencies, bond yields). This
takes a few minutes, and each page shows the progress. After that only the
latest days are fetched, every 30 minutes while the app runs. The desks are
computed in the background, so pages open instantly afterwards.

---

## The pages

| Page | What you get |
|---|---|
| **Fund** `/` | The model fund: growth of $100 for investors (after fees) vs before fees, the S&P 500, the NIFTY 50 and a 60/40 portfolio. Sliders for capital by desk, leverage, management and performance fee, hurdle, fund size and period. Desk cards with what each desk is doing now. "Where the money came from" waterfall (cash, each desk, fees). The manager's economics. P&L by year and desk. Desk correlations. Value-at-risk and stress tests (Oct 2008, Mar 2020…). |
| **Macro** `/macro.html` | Cross-asset monitor (indices, oil, gold, copper, the rupee, the dollar, yields, VIX, bonds) with 1-day to 1-year moves, 52-week range and trend. Calm-or-crisis regime probabilities for the S&P 500, NIFTY 50 and Brent. US yield curve. Correlations. **Oil-shock lab** (India or US): Brent vs the companies, oil betas (total, rising vs falling oil, pure oil after market and currency), rolling 1-year beta, an event study of 13 past shocks, a **scenario simulator** and the desk's systematic oil trade. |
| **Long/Short** `/equity.html` | Factor weights, book size, sector- and beta-neutral switches. Backtest vs the index with long and short legs, where the return came from, factor research (IC, t-stat, spreads), today's longs and shorts with their factor scores, sector exposure, year by year. |
| **Quant** `/quant.html` | *Pairs:* scanner of same-sector pairs (ADF statistic, significance, half-life, today's gap), pair chart with z-score bands, and a walk-forward backtest. *Trend:* the trend book vs the S&P 500, crisis returns, today's positions in 20 markets, net exposure and profit by asset class. |
| **Options** `/options.html` | VIX / India VIX vs realised volatility, the variance risk premium by year, option-implied vs historical probabilities of big moves, backtests of selling straddles (naked and delta-hedged) and buying crash puts. **Option lab:** any multi-leg strategy priced with Black-Scholes, with Greeks, break-evens, chance of profit and payoff chart. |
| **Legendary trades** `/trades.html` | Fifteen of the most profitable hedge fund trades since 2000 (Paulson's subprime and gold bets, Tepper's banks, Soros' yen short, Odey's Brexit pound, Ackman's COVID hedge, Universa's tail puts, Senvest's GameStop, the 2022 macro trade, Nvidia, Hindenburg vs Adani, trend following in 2008, and India's 2008 crash, 2013 rupee crisis and COVID rebound), each with its investment memo, replayed day by day. **What if:** move the entry and exit, change the size or premium budget, add a stop-loss, switch between the underlying and options, or take the other side; charts show how the result depends on the entry and exit dates. |
| **Playbook** `/playbook.html` | How a hedge fund is structured (investors, manager, prime broker, administrator), where returns come from, the fee maths (with a calculator), prediction as probabilities (with a fundamental-law calculator), risk management, pitfalls and a glossary. |

Every page works in light and dark mode and on a phone.

---

## How the models work

### Macro & Commodities: the oil-shock lab

**Oil beta.** This is a least-squares regression of a stock's *weekly*
returns on Brent's weekly returns over the last 10 years. Weekly data lines
up markets that close at different times: Brent settles after the NSE has
closed. Standard errors are Newey-West, which stays honest when volatility
changes. Three versions are estimated:

- *total*: stock ~ Brent;
- *asymmetric*: separate betas for weeks when oil rose and when it fell;
- *pure oil*: stock ~ Brent + the market index + the currency (rupee or dollar index).

"If Brent +$10" converts the beta into an expected move from today's price.
A rolling 52-week beta shows how the sensitivity changes over time.

**Event study.** For 13 dated shocks (the 2008 peak and Lehman, OPEC's 2014
refusal and 2016 cut, Abqaiq, the 2020 price war, Russia-Ukraine, India's
July 2022 windfall tax, the 2023 OPEC+ cut, the Gaza war, Iran-Israel
2024-25) the page shows each stock's return over 1 day, 1 week, 1 month and
3 months. It shows both the actual return and the return relative to the
market index (the abnormal return). It also averages the events where oil
jumped or fell.

**Scenario simulator.** This is a Monte Carlo simulation with 20,000 paths:

1. Each path picks one of your scenarios by its probability.
2. Brent drifts from today's price to the scenario's target over the
   horizon. Its weekly shock is today's volatility (exponentially weighted)
   × the scenario's multiplier × a real historical week's standardised
   shock. Resampling real weeks (a bootstrap) keeps fat tails fat.
3. Each company's week = its rising-oil beta × oil's rise (or its
   falling-oil beta × oil's fall), plus that same week's company-specific
   residual. The residual keeps the companies realistically correlated.
4. **Government policy:**
   - A windfall tax, with the scenario's probability, knocks a chosen share
     (default 12%) off producers.
   - Frozen pump prices make state-priced refiners absorb a chosen share
     (default 30%) of crude's rise.

The output for each company is the expected and median return, the 5-95%
range, P(rise), P(fall > 10%), P(fall > 20%) and the average of the worst
5% of outcomes. You also get Brent's distribution, a histogram by scenario
and a long/short pair trade.

**Regimes.** A two-state Gaussian hidden Markov model (Hamilton's
Markov-switching model, estimated with Baum-Welch EM) is fitted to weekly
returns. It reports:

- each state's volatility and how long it typically lasts;
- the filtered probability of the turbulent state now;
- that probability next week and in four weeks.

**Systematic book (for the fund).** The book is long producers and short oil
users (Indian state refiners in India, airlines in the US) when Brent's
12-week trend is up, and the reverse when it is down. It is sized to 10%
volatility, rebalanced weekly and charged trading costs.

### Long/Short Equity

Each month every stock gets cross-sectional z-scores (winsorised at ±3,
optionally within its sector) for four factors:

- **momentum**: 12-month return excluding the latest month;
- **value proxy**: the inverted return from 5 years to 1 year ago (long-run reversal);
- **low volatility**: lower 1-year daily volatility;
- **short-term reversal**: last month's return, inverted.

The weighted composite ranks the stocks. The top 20% are bought and the
bottom 20% shorted, equal-weighted. The beta-neutral option scales the short
side so the book's 1-year beta is zero. Costs (5 bp US, 12 bp India per
trade) and short-borrow fees (0.5% / 2% a year) are charged on turnover.

The page also reports:

- the information coefficient (Spearman rank correlation of score vs next
  month's return), with its t-statistic and hit rate;
- the top-minus-bottom spread of each factor;
- alpha and beta against the index, with Newey-West t-statistics;
- a split of the return into long leg vs market, market vs short leg, costs
  and borrow.

### Quant

**Pairs.** All same-sector pairs whose daily returns are correlated are
tested with the Engle-Granger method:

- OLS of log A on log B;
- an augmented Dickey-Fuller test (one lag) on the residual, with MacKinnon
  critical values of −3.90, −3.34 and −3.04;
- the half-life from the residual's AR(1).

Trading rules: enter at |z| > 2, exit at 0, stop-loss at |z| > 4.

The backtest is **walk-forward**. It selects the 10 most cointegrated pairs
on one year (requiring 5% significance and a 2-60 day half-life), freezes
their parameters, trades them for the next six months, and repeats. Each
pair gets a tenth of the capital, and costs are charged per trade.

**Trend following** (time-series momentum, after Moskowitz-Ooi-Pedersen):

- 20 markets: indices, Treasury ETFs, gold, silver, oil, gas, agriculture
  and commodity ETFs, and five currencies;
- signal = the average of the signs of the 1-, 3- and 12-month returns;
- position = signal × 40% / the market's volatility / the number of markets;
- weekly rebalancing and costs;
- the book is scaled to 10% volatility with its own lagged realised volatility.

The page shows crisis returns, positions and profit by asset class.

### Options & Volatility

- **Black-Scholes(-Merton)** gives prices and Greeks (theta per day, vega
  and rho per volatility or rate point). The same formulas run in the
  browser for the option lab, and a test checks that both versions agree.
- **Variance risk premium** = the volatility index minus the volatility that
  then happened over the next 21 trading days.
- **Implied probabilities** come from a lognormal distribution at the
  at-the-money implied volatility (≈ 92% of VIX). They are compared with how
  often such 21-day moves happened in the data.
- **Backtests** (monthly, held to expiry, per $1 of index notional):
  - selling an at-the-money straddle;
  - the same straddle, delta-hedged daily;
  - buying 10% out-of-the-money puts, priced 25% richer for the skew.

  Options are priced from the volatility index because full option price
  history isn't free.
- **Desk book for the fund.** Half US, half India: delta-hedged straddles on
  50% of capital plus crash puts on 50%.

### The fund

1. **Risk budgets.** Each desk's monthly returns are scaled to 10%
   volatility a year using only past volatility (36 months; 0.25× to 4×).
2. **Cash and leverage.** The capital earns the T-bill rate (US 3-month,
   `^IRX`). Gross return = cash + leverage × Σ allocation × desk return,
   because the market-neutral books are self-financing.
3. **Fees.**
   - Management fee: monthly, on assets.
   - Performance fee: at each year end, on gains above the **high-water
     mark** and optionally above a T-bill **hurdle**.
4. **Reports.**
   - Gross vs net statistics (CAGR, volatility, Sharpe, Sortino, maximum
     drawdown, Calmar).
   - Alpha and beta vs the S&P 500.
   - A waterfall from cash and desks through fees to investors' profit, and
     P&L by year and desk.
   - Historical 95% / 99% monthly value-at-risk and stress months.

### Legendary trades

`backend/models/trades.py` holds the catalogue (thesis, catalyst, actual
instruments, reported result, timeline, lesson) and the replay engine:

- **Underlying:** bought or sold short at the entry close and held to the
  exit close at a fixed share of the fund; 0.1% trading cost in and out,
  borrowing fees on hard-to-borrow shorts; rupee and yen quotes measured for
  a dollar fund.
- **Options:** puts (bearish) or calls (bullish) bought with a premium budget
  and marked daily with Black-Scholes; volatility from VIX / India VIX for
  indices, else recent realised volatility ×1.1, plus a skew for far
  out-of-the-money strikes. The loss never exceeds the premium.
- **Trend:** the Quant desk's time-series momentum rule, weekly.
- **Proxies:** trades made with CDS or OTC instruments (Paulson, Ackman) are
  replayed with listed proxies (homebuilders and Citigroup; puts on the HYG
  high-yield bond ETF) and the page says so.
- **Timing maps:** the same trade re-run with the entry moved up to a year
  either way, and with the exit moved earlier or later.

Reported figures come from press coverage and fund letters. Replays show the
shape of each trade, not what the funds booked.

---

## Data

| What | Source | Symbols |
|---|---|---|
| US stocks (79) | Yahoo Finance via `yfinance`, daily, split- and dividend-adjusted | `AAPL`, `XOM`, `DAL`… |
| Indian stocks (47) | Yahoo Finance, NSE | `RELIANCE.NS`, `ONGC.NS`, `HINDPETRO.NS`… |
| Indices | Yahoo Finance | `^GSPC`, `^NDX`, `^NSEI`, `^BSESN`, `^N225`, `^FTSE`, `^GDAXI`, `^HSI` |
| Commodities | front-month futures | `BZ=F` (Brent), `CL=F`, `NG=F`, `GC=F`, `HG=F` |
| Currencies | spot | `INR=X` (rupees per dollar), `EURUSD=X`, `JPY=X`, `GBPUSD=X`, `AUDUSD=X`, `DX-Y.NYB` |
| Rates, volatility | indices | `^TNX`, `^IRX`, `^VIX`, `^INDIAVIX` |
| ETFs | trend book and bonds | `TLT`, `IEF`, `HYG`, `GLD`, `SLV`, `USO`, `UNG`, `DBA`, `DBC` |
| Trade-only stocks | Legendary trades page only (kept out of the desks) | `DHI`, `LEN`, `KBH`, `PHM`, `GME`, `ADANIENT.NS` |

Prices are stored in `data/alphafunds.db` (SQLite, built into Python). The
list of instruments is in `backend/universe.py`; add a symbol there and it is
downloaded at the next start.

**Offline mode** (`--synthetic`) uses a simulator (`backend/data/simulator.py`):

- index, oil, gold, currency and yield paths pass through approximate real
  historical levels, with calm and crisis periods;
- stocks get market, sector and oil sensitivities by role;
- a few cointegrated pairs and India's July 2022 windfall tax are planted;
- each exchange has its own holidays;
- the stocks and ETFs in the Legendary trades (Bank of America, Citigroup,
  Nvidia, GameStop, Adani, homebuilders, HYG, TLT) are pinned to approximate
  real closes on the key dates.

Every page labels it "Simulated market".

---

## API

Interactive docs: **http://localhost:8100/api/docs**

| Endpoint | |
|---|---|
| `GET /api/status` | data coverage, download progress, whether the desks are computing |
| `POST /api/data/refresh` | fetch the latest prices now |
| `GET /api/instruments` | the universe |
| `GET /api/fund/defaults`, `POST /api/fund` | the model fund (body: `alloc`, `leverage`, `mgmt_fee`, `perf_fee`, `hurdle`, `aum`, `desk_vol`, `start`) |
| `GET /api/macro/monitor` | cross-asset monitor, correlations, yield curve, regimes |
| `GET /api/macro/oil?market=IN\|US` | oil betas, prices, events, default scenarios, regime, systematic trade |
| `POST /api/macro/oil/simulate` | scenario Monte Carlo (body: `market`, `scenarios[{name, prob, brent, vol_mult, windfall, freeze}]`, `horizon_weeks`, `assumptions`, `pair`, `focus`) |
| `GET /api/equity?market=&momentum=&value=&low_vol=&reversal=&quantile=&sector_neutral=&beta_neutral=` | long/short backtest and today's book |
| `GET /api/quant/pairs?market=`, `GET /api/quant/pair?a=&b=`, `GET /api/quant/trend` | quant desk |
| `GET /api/options?market=`, `GET /api/options/price?S=&K=&T=&r=&sigma=&kind=` | options desk, Black-Scholes |
| `GET /api/trades`, `GET /api/trades/{id}?entry_shift=&exit_shift=&size=&budget=&stop=&structure=&flip=` | legendary trades: catalogue and replay with what-if settings |

---

## Tests

```bash
python -m pytest        # about 50 tests, under a minute, no internet needed
```

The tests cover:

- **Statistics and storage:** regression and Newey-West errors, performance
  statistics, drawdowns, alpha/beta, the SQLite store and Yahoo parsing
  (including retries).
- **Regimes:** the hidden Markov model recovering known states.
- **Macro desk:** the oil betas' signs and asymmetry, the event study, and
  the simulator (drift to target, policy effects, scenario mixture,
  determinism).
- **Long/Short Equity:** the planted momentum being found, and dollar- and
  beta-neutral books.
- **Quant:** cointegration on a known series, pair scanning across
  different market holidays, the walk-forward backtest, and trend signals
  and volatility targeting.
- **Options:** Black-Scholes against Hull's textbook example and
  finite-difference Greeks, and the JavaScript and Python formulas agreeing.
- **The fund:** fee and high-water-mark mechanics, and the waterfall adding
  up.
- **Legendary trades:** the catalogue, short/flip/stop-loss arithmetic,
  options never losing more than the premium, currency quotes, and every
  trade replaying on the simulated market.
- **API:** every endpoint, end to end.

---

## Limitations

- **Survivorship bias.** The stock lists are today's large companies;
  companies that failed or shrank are missing, which flatters history.
- **Value and quality.** These need point-in-time fundamentals (book value,
  earnings as they were known), which aren't free. The value factor here is
  a price-based proxy.
- **Option prices.** Backtests use the volatility index, not real option
  quotes or bid/ask spreads.
- **Index returns.** Indices are price returns (no dividends). The Indian
  books in the dollar fund ignore currency-hedging costs. There are no taxes.
- **Futures prices.** Continuous futures (`BZ=F`) jump at contract rolls,
  which adds small errors to weekly oil returns.
- **Legendary trades.** Picked because they worked (survivorship bias), with
  hindsight dates; several use proxies for instruments without free prices.
- **Fund-level scaling.** The fund scales desks with past volatility only,
  but desk definitions and cost assumptions were chosen with hindsight. Treat
  results as illustrations of mechanics, not as a track record.

---

## Project layout

```
alphafunds/
├── run.py, start.bat, start.sh, requirements.txt
├── backend/
│   ├── universe.py        every instrument: market, sector, role in the oil business
│   ├── config.py          settings (env vars / command line)
│   ├── data/              yahoo.py (downloads), simulator.py (offline market), store.py (SQLite), service.py (updates + cache)
│   ├── models/            stats.py, regime.py, macro.py, equity.py, pairs.py, trend.py, options.py, fund.py, trades.py
│   ├── engine.py          wires data -> desks -> fund, caches results per data version
│   └── main.py            FastAPI app and endpoints
├── frontend/              index.html (Fund), macro, equity, quant, options, trades, playbook + assets/ (CSS, JS, Chart.js)
├── tests/                 pytest suite
└── data/                  the price database (created on first run)
```

## Troubleshooting

| Problem | Fix |
|---|---|
| Pages say "Downloading market history" for a long time | The first download needs `finance.yahoo.com`; check the internet connection, firewall or VPN. Progress is shown in the header pill; the app retries by itself. |
| `Address already in use` | Another program uses port 8100: `start.bat --port 8200`. |
| Windows blocked a file (`DLL load failed … Application Control policy`) | Windows Smart App Control blocks unsigned files that pip installed. Try Python 3.13, run inside WSL, or ask IT to allow the Python packages. |
| Start again from scratch | Stop the app and delete `data/alphafunds.db*`. |
