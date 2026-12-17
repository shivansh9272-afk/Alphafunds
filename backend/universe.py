"""
universe.py
-----------
Every instrument the fund looks at, with the facts the desks need: market,
asset class, sector and - for the oil desk - the company's place in the oil
business.

Yahoo Finance symbols: US stocks as is (AAPL), NSE stocks with ".NS"
(ONGC.NS), indices with "^" (^GSPC, ^NSEI), futures with "=F" (BZ=F = Brent
crude), currencies with "=X" (INR=X = rupees per US dollar).

The stock lists are today's large companies. Using today's members for the
past makes every backtest look a little better than reality ("survivorship
bias": the companies that failed are missing) - see README > Limitations.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    market: str            # US | IN | GLOBAL
    kind: str              # stock | index | etf | future | fx | rate | vol
    sector: str = ""
    asset_class: str = ""  # equity | bond | commodity | fx | rates | volatility
    currency: str = "USD"
    segment: str = ""      # oil desk role: upstream | downstream | gas | refiner | consumer
    trade_only: bool = False   # used only by the Legendary Trades page, not by the desks


def _stocks(market: str, rows: str, currency: str) -> list[Instrument]:
    out = []
    for line in rows.strip().splitlines():
        sym, name, sector, *seg = [x.strip() for x in line.split("|")]
        out.append(Instrument(sym, name, market, "stock", sector, "equity", currency, seg[0] if seg else ""))
    return out


US_STOCKS = _stocks("US", """
AAPL|Apple|Technology
MSFT|Microsoft|Technology
NVDA|NVIDIA|Technology
AVGO|Broadcom|Technology
ORCL|Oracle|Technology
CRM|Salesforce|Technology
ADBE|Adobe|Technology
CSCO|Cisco|Technology
INTC|Intel|Technology
AMD|AMD|Technology
QCOM|Qualcomm|Technology
TXN|Texas Instruments|Technology
IBM|IBM|Technology
GOOGL|Alphabet|Communication
META|Meta Platforms|Communication
NFLX|Netflix|Communication
DIS|Walt Disney|Communication
VZ|Verizon|Communication
T|AT&T|Communication
CMCSA|Comcast|Communication
AMZN|Amazon|Consumer
HD|Home Depot|Consumer
LOW|Lowe's|Consumer
MCD|McDonald's|Consumer
NKE|Nike|Consumer
SBUX|Starbucks|Consumer
TGT|Target|Consumer
WMT|Walmart|Staples
COST|Costco|Staples
PG|Procter & Gamble|Staples
KO|Coca-Cola|Staples
PEP|PepsiCo|Staples
JPM|JPMorgan Chase|Financials
BAC|Bank of America|Financials
WFC|Wells Fargo|Financials
C|Citigroup|Financials
GS|Goldman Sachs|Financials
MS|Morgan Stanley|Financials
BLK|BlackRock|Financials
SCHW|Charles Schwab|Financials
AXP|American Express|Financials
V|Visa|Financials
MA|Mastercard|Financials
JNJ|Johnson & Johnson|Health Care
UNH|UnitedHealth|Health Care
PFE|Pfizer|Health Care
MRK|Merck|Health Care
ABBV|AbbVie|Health Care
LLY|Eli Lilly|Health Care
TMO|Thermo Fisher|Health Care
ABT|Abbott|Health Care
AMGN|Amgen|Health Care
CAT|Caterpillar|Industrials
DE|Deere|Industrials
HON|Honeywell|Industrials
GE|GE Aerospace|Industrials
BA|Boeing|Industrials
UPS|UPS|Industrials
LMT|Lockheed Martin|Industrials
RTX|RTX|Industrials
UNP|Union Pacific|Industrials
DAL|Delta Air Lines|Industrials|consumer
UAL|United Airlines|Industrials|consumer
NEE|NextEra Energy|Utilities
DUK|Duke Energy|Utilities
SO|Southern Company|Utilities
LIN|Linde|Materials
APD|Air Products|Materials
AMT|American Tower|Real Estate
PLD|Prologis|Real Estate
XOM|ExxonMobil|Energy|upstream
CVX|Chevron|Energy|upstream
COP|ConocoPhillips|Energy|upstream
EOG|EOG Resources|Energy|upstream
OXY|Occidental|Energy|upstream
SLB|SLB|Energy
VLO|Valero|Energy|refiner
MPC|Marathon Petroleum|Energy|refiner
PSX|Phillips 66|Energy|refiner
""", "USD")

IN_STOCKS = _stocks("IN", """
RELIANCE.NS|Reliance Industries|Energy
ONGC.NS|ONGC|Energy|upstream
OIL.NS|Oil India|Energy|upstream
IOC.NS|Indian Oil Corporation|Energy|downstream
BPCL.NS|Bharat Petroleum|Energy|downstream
HINDPETRO.NS|Hindustan Petroleum|Energy|downstream
GAIL.NS|GAIL (India)|Energy|gas
COALINDIA.NS|Coal India|Energy
NTPC.NS|NTPC|Utilities
POWERGRID.NS|Power Grid|Utilities
HDFCBANK.NS|HDFC Bank|Financials
ICICIBANK.NS|ICICI Bank|Financials
SBIN.NS|State Bank of India|Financials
KOTAKBANK.NS|Kotak Mahindra Bank|Financials
AXISBANK.NS|Axis Bank|Financials
INDUSINDBK.NS|IndusInd Bank|Financials
BAJFINANCE.NS|Bajaj Finance|Financials
BAJAJFINSV.NS|Bajaj Finserv|Financials
TCS.NS|Tata Consultancy Services|Technology
INFY.NS|Infosys|Technology
WIPRO.NS|Wipro|Technology
HCLTECH.NS|HCL Technologies|Technology
TECHM.NS|Tech Mahindra|Technology
HINDUNILVR.NS|Hindustan Unilever|Staples
ITC.NS|ITC|Staples
NESTLEIND.NS|Nestle India|Staples
BRITANNIA.NS|Britannia|Staples
TATACONSUM.NS|Tata Consumer Products|Staples
ASIANPAINT.NS|Asian Paints|Consumer
TITAN.NS|Titan Company|Consumer
MARUTI.NS|Maruti Suzuki|Consumer
M&M.NS|Mahindra & Mahindra|Consumer
BAJAJ-AUTO.NS|Bajaj Auto|Consumer
HEROMOTOCO.NS|Hero MotoCorp|Consumer
EICHERMOT.NS|Eicher Motors|Consumer
SUNPHARMA.NS|Sun Pharma|Health Care
DRREDDY.NS|Dr. Reddy's|Health Care
CIPLA.NS|Cipla|Health Care
DIVISLAB.NS|Divi's Laboratories|Health Care
LT.NS|Larsen & Toubro|Industrials
ADANIPORTS.NS|Adani Ports|Industrials
BHARTIARTL.NS|Bharti Airtel|Communication
TATASTEEL.NS|Tata Steel|Materials
JSWSTEEL.NS|JSW Steel|Materials
HINDALCO.NS|Hindalco|Materials
ULTRACEMCO.NS|UltraTech Cement|Materials
GRASIM.NS|Grasim|Materials
""", "INR")


def _macro(rows: str) -> list[Instrument]:
    out = []
    for line in rows.strip().splitlines():
        sym, name, market, kind, asset_class, currency = [x.strip() for x in line.split("|")]
        out.append(Instrument(sym, name, market, kind, "", asset_class, currency))
    return out


# indices, rates, currencies, commodities and the ETFs the trend desk trades
MACRO = _macro("""
^GSPC|S&P 500|US|index|equity|USD
^NDX|Nasdaq-100|US|index|equity|USD
^NSEI|NIFTY 50|IN|index|equity|INR
^BSESN|SENSEX|IN|index|equity|INR
^N225|Nikkei 225|GLOBAL|index|equity|JPY
^FTSE|FTSE 100|GLOBAL|index|equity|GBP
^GDAXI|DAX|GLOBAL|index|equity|EUR
^HSI|Hang Seng|GLOBAL|index|equity|HKD
^VIX|VIX (S&P 500 implied volatility)|US|vol|volatility|USD
^INDIAVIX|India VIX (NIFTY implied volatility)|IN|vol|volatility|INR
^TNX|US 10-year Treasury yield|US|rate|rates|USD
^IRX|US 3-month T-bill yield|US|rate|rates|USD
BZ=F|Brent crude oil|GLOBAL|future|commodity|USD
CL=F|WTI crude oil|GLOBAL|future|commodity|USD
NG=F|Natural gas|GLOBAL|future|commodity|USD
GC=F|Gold|GLOBAL|future|commodity|USD
HG=F|Copper|GLOBAL|future|commodity|USD
INR=X|US dollar in rupees|GLOBAL|fx|fx|INR
EURUSD=X|Euro in dollars|GLOBAL|fx|fx|USD
JPY=X|US dollar in yen|GLOBAL|fx|fx|JPY
GBPUSD=X|Pound in dollars|GLOBAL|fx|fx|USD
AUDUSD=X|Australian dollar in dollars|GLOBAL|fx|fx|USD
DX-Y.NYB|US dollar index|GLOBAL|index|fx|USD
TLT|20+ year Treasury bond ETF|US|etf|bond|USD
IEF|7-10 year Treasury bond ETF|US|etf|bond|USD
HYG|High-yield corporate bond ETF|US|etf|bond|USD
GLD|Gold ETF|US|etf|commodity|USD
SLV|Silver ETF|US|etf|commodity|USD
USO|Oil ETF|US|etf|commodity|USD
UNG|Natural gas ETF|US|etf|commodity|USD
DBA|Agriculture ETF|US|etf|commodity|USD
DBC|Broad commodities ETF|US|etf|commodity|USD
""")

# extra stocks the Legendary Trades page replays (kept out of the desks' cross-sections)
TRADE_ONLY = [
    Instrument("DHI", "D.R. Horton", "US", "stock", "Consumer", "equity", "USD", trade_only=True),
    Instrument("LEN", "Lennar", "US", "stock", "Consumer", "equity", "USD", trade_only=True),
    Instrument("KBH", "KB Home", "US", "stock", "Consumer", "equity", "USD", trade_only=True),
    Instrument("PHM", "PulteGroup", "US", "stock", "Consumer", "equity", "USD", trade_only=True),
    Instrument("GME", "GameStop", "US", "stock", "Consumer", "equity", "USD", trade_only=True),
    Instrument("ADANIENT.NS", "Adani Enterprises", "IN", "stock", "Industrials", "equity", "INR", trade_only=True),
]

ALL: list[Instrument] = US_STOCKS + IN_STOCKS + MACRO + TRADE_ONLY
BY_SYMBOL: dict[str, Instrument] = {i.symbol: i for i in ALL}


def symbols(market: str | None = None, kind: str | None = None) -> list[str]:
    return [i.symbol for i in ALL if (market is None or i.market == market) and (kind is None or i.kind == kind)]


def stocks(market: str) -> list[Instrument]:
    return [i for i in ALL if i.kind == "stock" and i.market == market and not i.trade_only]


def name(symbol: str) -> str:
    i = BY_SYMBOL.get(symbol)
    return i.name if i else symbol


def short(symbol: str) -> str:
    """Display ticker: RELIANCE.NS -> RELIANCE, BZ=F -> BZ=F."""
    return symbol[:-3] if symbol.endswith(".NS") else symbol


# market -> its benchmark index, currency driver and cash-rate proxy
MARKETS = {
    "US": {"index": "^GSPC", "name": "United States", "currency": "USD", "vix": "^VIX"},
    "IN": {"index": "^NSEI", "name": "India", "currency": "INR", "vix": "^INDIAVIX"},
}
