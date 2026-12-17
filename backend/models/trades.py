"""
trades.py
---------
Legendary Trades: famous hedge fund trades of this century, replayed on
market prices, with "what if" controls.

Each trade in the catalogue is written down the way a fund's investment memo
would be - thesis, catalyst, instruments, size, entry and exit, what could go
wrong - and then replayed day by day on the price history:

* "linear" legs are bought or sold short at the entry close and held to the
  exit close (fixed notional, like holding a stock or a futures position);
* "options" legs buy puts (for a bearish view) or calls (bullish) with a
  premium budget, priced and marked every day with Black-Scholes using the
  volatility of that day - the way insurance-like trades (CDS, tail hedges)
  turn a small, known cost into a large payout;
* "trend" trades follow a rule instead of a view (time-series momentum,
  as managed-futures funds do) and rebalance weekly.

Several of the most famous trades were made with instruments that have no free
price history - credit default swaps on mortgage bonds, CDS indices, OTC
options. Those are replayed with the closest listed instruments (a "proxy")
and the page says so. A replay shows the shape of a trade - how much it
risked, how long it hurt, what timing and sizing did - not what the fund
actually booked, which also depended on leverage, instruments and costs.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .. import universe as U
from . import stats as S

ATM_FACTOR = 0.92          # at-the-money implied vol vs the volatility index (as on the options desk)
SKEW = 2.5                 # out-of-the-money puts: implied vol x (1 + SKEW * ln(S/K)), capped
SKEW_CAP = 2.2
VOL_INDEX = {"^GSPC": "^VIX", "^NDX": "^VIX", "^NSEI": "^INDIAVIX", "^BSESN": "^INDIAVIX"}
INVERSE_QUOTE = {"INR=X", "JPY=X"}     # quoted as foreign currency per US dollar
TRADING_COST = 0.001                   # 10 bp of the notional to get in, and again to get out
TREND_TARGET = 0.40                    # trend rule: 40% / volatility / number of markets per market
SHIFT_RANGE = 250                      # timing maps: +-250 trading days (about a year)


@dataclass(frozen=True)
class Leg:
    symbol: str
    side: int                  # +1 long, -1 short
    weight: float = 1.0        # share of the trade's gross exposure (or premium budget)


@dataclass(frozen=True)
class Trade:
    id: str
    title: str
    fund: str
    manager: str
    period: str
    region: str                # Global | India
    style: str                 # Macro | Credit | Equity | Volatility | Quant | Event
    entry: str
    exit: str
    legs: tuple[Leg, ...]
    structure: str             # linear | options | trend
    size: float = 1.0          # linear/trend: gross exposure as a fraction of the fund
    budget: float = 0.01       # options: premium spent as a fraction of the fund
    otm: float = 0.10          # options: how far out of the money (10% = strike 10% below/above)
    tenor_days: int = 63       # options: trading days to expiry
    borrow: float = 0.0        # yearly cost of borrowing shares to short (fraction of short notional)
    reported: str = ""
    reported_note: str = ""
    actual_instruments: str = ""
    proxy_note: str = ""
    summary: str = ""
    thesis: tuple[str, ...] = ()
    how_it_paid: str = ""
    other_side: str = ""
    lesson: str = ""
    events: tuple[tuple[str, str], ...] = ()
    sources: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    def symbols(self) -> list[str]:
        return [leg.symbol for leg in self.legs]


TREND_2008 = ("^GSPC", "^N225", "^GDAXI", "^FTSE", "TLT", "IEF", "BZ=F", "GC=F", "HG=F", "NG=F",
              "EURUSD=X", "JPY=X", "AUDUSD=X", "GBPUSD=X", "DBA")

CATALOGUE: list[Trade] = [
    Trade(
        id="paulson-subprime", title="The Greatest Trade Ever: betting against subprime",
        fund="Paulson & Co.", manager="John Paulson", period="2007 - 2008", region="Global", style="Credit",
        entry="2007-01-03", exit="2008-03-17", structure="linear", size=1.0, borrow=0.005,
        legs=(Leg("DHI", -1, 0.2), Leg("LEN", -1, 0.2), Leg("KBH", -1, 0.2), Leg("PHM", -1, 0.2), Leg("C", -1, 0.2)),
        reported="~$15 billion for the firm in 2007",
        reported_note="Paulson's Credit Opportunities fund rose about 590% in 2007; Paulson personally earned about $4 billion.",
        actual_instruments="Credit default swaps (CDS) on subprime mortgage bonds and the ABX index - insurance that pays if the bonds default.",
        proxy_note="CDS prices on mortgage bonds aren't freely available, so this replays the same view through the listed companies "
                   "most exposed to it: US homebuilders and Citigroup, sold short.",
        summary="Bought cheap insurance on mortgage bonds that he believed would default when teaser rates reset.",
        thesis=(
            "US house prices had risen far faster than incomes, financed by 'subprime' loans to borrowers with weak credit, "
            "many with low teaser rates that would reset to much higher payments in 2007-08.",
            "The bonds built from these loans were rated AA or BBB, yet insurance on them (CDS) cost only about 1% a year. "
            "If house prices merely stopped rising, defaults would wipe out the lower slices of the bonds.",
            "The bet was asymmetric: the cost (the yearly premium) was small and known, the payout up to 100% of the insured amount.",
        ),
        how_it_paid="Defaults rose through 2007; subprime lenders failed (New Century, April 2007), two Bear Stearns funds "
                    "collapsed (June) and banks froze (August). The insurance Paulson held jumped in value as the bonds fell.",
        other_side="Banks, insurers (AIG sold huge amounts of this protection) and investors holding mortgage bonds and CDOs - many failed or were rescued in 2008.",
        lesson="Asymmetry and patience. Paulson paid premiums through 2006 while the trade went nowhere; a small, known cost bought a huge possible payout. "
               "Michael Burry (Scion, 'The Big Short') made the same bet earlier and nearly faced investor revolt before it paid.",
        events=(("2007-02-27", "Subprime worries spread; stocks' worst day in 4 years"), ("2007-04-02", "New Century Financial goes bankrupt"),
                ("2007-06-20", "Two Bear Stearns mortgage hedge funds collapse"), ("2007-08-09", "BNP Paribas freezes funds - credit markets seize"),
                ("2008-03-16", "Bear Stearns rescued by JPMorgan")),
    ),
    Trade(
        id="trend-2008", title="Crisis alpha: trend following through 2008",
        fund="Managed-futures funds (Man AHL, Winton, Transtrend)", manager="Systematic - no forecast",
        period="2008", region="Global", style="Quant", entry="2008-01-02", exit="2008-12-31", structure="trend", size=1.0,
        legs=tuple(Leg(s, 1, 1.0) for s in TREND_2008),
        reported="Man AHL +33%, Winton +21% in 2008",
        reported_note="While the S&P 500 fell 38% and most hedge funds lost money, trend-following funds had their best year.",
        actual_instruments="Futures on stock indices, government bonds, currencies and commodities - long what is rising, short what is falling.",
        proxy_note="Replayed with the same rule the Quant desk uses (average of 1-, 3- and 12-month trend signs, 40%/volatility sizing, weekly) "
                   "on indices, bond ETFs, commodity futures and currencies.",
        summary="No prediction at all: follow the price trend in dozens of markets, and let crises come to you.",
        thesis=(
            "Big macro moves - a credit crisis, a commodity boom and bust - unfold over months, not days, because investors and policy react slowly.",
            "A rule that is long whatever has been rising and short whatever has been falling will be on the right side of a long move without needing to know why.",
            "Sizing each market by its volatility keeps one wild market (natural gas, say) from dominating.",
        ),
        how_it_paid="Through 2008 the rule went short equity indices as they fell, long government bonds as yields collapsed, "
                    "rode oil up to July's $147 and then short on the way down, and long the yen as carry trades unwound.",
        other_side="Anyone who had to sell into the falling markets - leveraged funds facing redemptions and margin calls.",
        lesson="Diversification across strategies, not just stocks. Trend following often loses slowly in calm, choppy years, "
               "which is the price of being paid in crises.",
        events=(("2008-03-16", "Bear Stearns rescued"), ("2008-07-11", "Brent near $147 - its all-time high"),
                ("2008-09-15", "Lehman Brothers files for bankruptcy"), ("2008-10-10", "Worst week for stocks since 1933")),
    ),
    Trade(
        id="india-2008", title="Shorting India's 2008 bubble",
        fund="Global macro and India long/short funds", manager="Discretionary macro", period="2008", region="India",
        style="Macro", entry="2008-01-08", exit="2008-10-27", structure="linear", size=0.5,
        legs=(Leg("^NSEI", -1, 1.0),),
        reported="NIFTY 50 fell 60% from January to October 2008",
        reported_note="A market-wide move: no single famous fund trade, but shorting NIFTY futures (or buying puts) was how macro funds expressed it.",
        actual_instruments="NIFTY 50 index futures and options on the NSE, or offshore index futures (SGX NIFTY).",
        summary="Sell index futures when valuations and IPO euphoria peak and foreign money starts to leave.",
        thesis=(
            "In January 2008 the NIFTY traded at a record ~28 times earnings; Reliance Power's IPO was oversubscribed about 73 times - classic late-boom signs.",
            "Indian stocks depended on foreign portfolio inflows; as the US credit crisis spread, those investors needed cash and India was liquid and expensive.",
            "Oil heading to $140 hurt India's trade deficit and the rupee, and the RBI was raising rates to fight inflation.",
        ),
        how_it_paid="Indian stocks crashed on 21-22 January 2008, recovered briefly, then fell again with oil's spike and finally Lehman's collapse in September.",
        other_side="Retail investors who bought late, and leveraged promoters who had pledged shares.",
        lesson="Valuation tells you how far a market can fall; a catalyst (the global credit crunch) tells you when.",
        events=(("2008-01-21", "Black Monday - Sensex falls ~7% in a day"), ("2008-01-22", "Circuit breakers as selling continues"),
                ("2008-07-11", "Oil near $147"), ("2008-09-15", "Lehman Brothers collapses"), ("2008-10-24", "Panic selling; Sensex below 8,700")),
    ),
    Trade(
        id="tepper-banks", title="Tepper buys the banks at the bottom",
        fund="Appaloosa Management", manager="David Tepper", period="2009", region="Global", style="Equity",
        entry="2009-02-27", exit="2009-12-31", structure="linear", size=0.5,
        legs=(Leg("BAC", 1, 0.5), Leg("C", 1, 0.5)),
        reported="~$7 billion for Appaloosa in 2009",
        reported_note="Appaloosa's main fund gained about 120% in 2009; Tepper personally earned about $4 billion.",
        actual_instruments="Bank of America and Citigroup shares, plus their preferred shares and bonds, bought in February-March 2009.",
        summary="When markets priced in bank nationalisation, he bet the government would protect shareholders instead.",
        thesis=(
            "In February 2009 bank shares traded as if the government would nationalise them and wipe out shareholders: Citigroup fell to about $1, Bank of America to $3.",
            "The US Treasury's plan (stress tests and the Capital Assistance Program) showed it would put capital into banks, at a price, rather than seize them.",
            "If the government was standing behind the banks, the shares and especially their bonds were priced for a disaster that would not happen.",
        ),
        how_it_paid="Citigroup's chief executive said in March the bank was profitable in the first two months of 2009; the May stress-test results "
                    "removed the worst-case fear and bank shares rose several-fold.",
        other_side="Investors who sold at the bottom in panic, and short sellers betting on nationalisation.",
        lesson="'Don't fight the Fed' - read what policymakers are committed to doing. A price that assumes the worst outcome pays hugely when the worst doesn't happen.",
        events=(("2009-02-27", "US agrees to take up to 36% of Citigroup"), ("2009-03-09", "S&P 500 hits its crisis low"),
                ("2009-03-10", "Citi CEO: bank profitable so far in 2009"), ("2009-05-07", "Stress test results published")),
    ),
    Trade(
        id="paulson-gold", title="Paulson's gold bet against money printing",
        fund="Paulson & Co.", manager="John Paulson", period="2009 - 2011", region="Global", style="Macro",
        entry="2009-04-01", exit="2011-09-06", structure="linear", size=0.5,
        legs=(Leg("GLD", 1, 1.0),),
        reported="Paulson earned ~$5 billion personally in 2010, much of it from gold",
        reported_note="He became the largest holder of the GLD gold ETF and launched a gold share class of his funds. Gold later fell; his gold fund lost heavily in 2013.",
        actual_instruments="The SPDR Gold Shares ETF (GLD), gold-mining shares and gold-denominated share classes.",
        summary="Bought gold as a hedge against the dollar losing value as the Fed printed money (QE).",
        thesis=(
            "To fight the crisis, the Fed bought trillions of dollars of bonds with newly created money (quantitative easing).",
            "Paulson expected this to eventually cause inflation and a weaker dollar - and gold, with fixed supply, to hold its value in real terms.",
            "Real interest rates near or below zero removed the main cost of holding gold, which pays no interest.",
        ),
        how_it_paid="Gold rose from about $900 to $1,900 an ounce by September 2011, peaking as the US lost its AAA credit rating and Europe's debt crisis deepened.",
        other_side="Investors who held cash and bonds paying almost nothing as gold doubled.",
        lesson="A good trade has an exit plan. Inflation never arrived as feared; gold fell 28% in 2013 and the same position became a heavy loss. Slide the exit date to see it.",
        events=(("2009-03-18", "Fed expands QE1 to $1.75 trillion"), ("2010-11-03", "Fed announces QE2"),
                ("2011-08-05", "S&P downgrades the US from AAA"), ("2011-09-06", "Gold peaks near $1,900"), ("2013-04-15", "Gold crashes 9% in a day")),
    ),
    Trade(
        id="inr-taper", title="Taper tantrum: the rupee short",
        fund="Global macro funds", manager="Discretionary macro", period="2013", region="India", style="Macro",
        entry="2013-05-22", exit="2013-08-28", structure="linear", size=2.0,
        legs=(Leg("INR=X", 1, 1.0),),
        reported="The rupee fell ~19% against the dollar in three months, to a record low near 68.8",
        reported_note="A market-wide move: India was one of the 'Fragile Five' currencies macro funds sold after the Fed hinted it would slow its bond buying.",
        actual_instruments="USD/INR non-deliverable forwards (NDFs) offshore and currency futures - long dollars, short rupees.",
        summary="When cheap US money started to dry up, sell the currencies that depended on it most.",
        thesis=(
            "India ran a current-account deficit of about 4.8% of GDP in 2012-13, financed largely by foreign portfolio money - 'hot money' that can leave quickly.",
            "On 22 May 2013 Fed chairman Bernanke said the Fed could slow (taper) its bond purchases. US yields jumped and money flowed out of emerging markets.",
            "Currencies with big deficits, high inflation and slow policy responses were the first to be sold.",
        ),
        how_it_paid="The rupee fell from about 55 to nearly 69 per dollar by 28 August; India raised gold import duties and tightened liquidity, but the fall continued until Raghuram Rajan took over the RBI.",
        other_side="Indian companies with unhedged dollar debt, and the RBI, which spent reserves defending the rupee.",
        lesson="Know when the trade is over: Rajan's measures from September (including a special deposit scheme that drew in about $34 billion) took the rupee back to 62 within weeks. Slide the exit date to see it.",
        events=(("2013-05-22", "Bernanke hints at tapering QE"), ("2013-06-19", "Fed confirms taper may start this year"),
                ("2013-07-15", "RBI tightens liquidity in an emergency move"), ("2013-08-28", "Rupee hits record low near 68.8"),
                ("2013-09-04", "Raghuram Rajan becomes RBI governor")),
    ),
    Trade(
        id="soros-yen", title="Abenomics: Soros shorts the yen",
        fund="Soros Fund Management", manager="Scott Bessent (with George Soros)", period="2012 - 2013", region="Global", style="Macro",
        entry="2012-11-14", exit="2013-05-22", structure="linear", size=2.0,
        legs=(Leg("JPY=X", 1, 0.6), Leg("^N225", 1, 0.4)),
        reported="~$1 billion on the yen short by February 2013, plus gains on Japanese stocks",
        reported_note="Reported by the Wall Street Journal; other macro funds (Third Point, Greenlight, Moore) made the same trade.",
        actual_instruments="Short yen against the dollar (currency forwards and options) and long Japanese stock index futures.",
        summary="A new prime minister promised unlimited money printing - so sell the currency and buy the stock market.",
        thesis=(
            "When Prime Minister Noda called an election in November 2012, Shinzo Abe was set to win on a promise of aggressive monetary easing to end 15 years of deflation.",
            "If the Bank of Japan printed yen without limit, the yen would fall - and a cheaper yen would lift the profits of Japan's exporters and the Nikkei.",
            "The yen was near a record high (under 80 per dollar), so the downside if Abe did less than promised looked limited.",
        ),
        how_it_paid="The yen fell from about 80 to 103 per dollar and the Nikkei rose about 80% in six months, as the BoJ adopted a 2% inflation target (January) and Governor Kuroda's 'shock and awe' bond buying (April).",
        other_side="Japanese exporters' foreign competitors, investors holding yen, and anyone short Japanese stocks.",
        lesson="The strongest macro trades combine a policy catalyst you can see coming with a cheap entry. The Nikkei then fell 7% in one day on 23 May 2013 - the exit mattered.",
        events=(("2012-11-14", "Noda calls an election"), ("2012-12-16", "Abe wins a landslide"),
                ("2013-01-22", "BoJ adopts a 2% inflation target"), ("2013-04-04", "Kuroda launches massive bond buying (QQE)"),
                ("2013-05-23", "Nikkei falls 7.3% in a day")),
    ),
    Trade(
        id="odey-brexit", title="Brexit night: shorting the pound",
        fund="Odey Asset Management", manager="Crispin Odey", period="June 2016", region="Global", style="Event",
        entry="2016-06-23", exit="2016-06-24", structure="linear", size=1.0,
        legs=(Leg("GBPUSD=X", -1, 1.0),),
        reported="~£220 million overnight (reported)",
        reported_note="Odey, a Leave supporter, was also positioned in UK gilts and against UK banks and house builders.",
        actual_instruments="Short sterling, plus long UK government bonds (gilts) and short UK banks and housebuilders.",
        summary="Markets priced a near-certain Remain vote; a Leave result would crash the pound.",
        thesis=(
            "On polling day betting markets gave Remain about an 85% chance and the pound had rallied to its highest level of the year - the market had priced in Remain.",
            "Polls were close, so the real chance of Leave was much higher than prices implied: a mispriced probability.",
            "If Leave won, the Bank of England would cut rates and foreign investors would sell UK assets - a large, immediate fall in sterling.",
        ),
        how_it_paid="As Leave results came in overnight, the pound fell from about $1.50 to $1.32 at one point - its biggest one-day fall in decades.",
        other_side="Investors and currency traders positioned for Remain, who had pushed sterling up in the days before the vote.",
        lesson="Event trades are about mispriced probabilities, not certainty: the payoff was big because the market thought the outcome unlikely.",
        events=(("2016-06-23", "Referendum day - pound at its 2016 high"), ("2016-06-24", "Leave wins; pound's biggest fall in decades"),
                ("2016-10-07", "'Flash crash' takes the pound to $1.18 intraday")),
    ),
    Trade(
        id="ackman-covid", title="Ackman's $27 million COVID hedge",
        fund="Pershing Square", manager="Bill Ackman", period="Feb - Mar 2020", region="Global", style="Credit",
        entry="2020-02-24", exit="2020-03-23", structure="options", budget=0.004, otm=0.10, tenor_days=63,
        legs=(Leg("HYG", -1, 1.0),),
        reported="About $27 million of premium turned into about $2.6 billion",
        reported_note="Closed on 23 March 2020; Pershing Square used the proceeds to buy more shares of companies it owned and new ones near the bottom.",
        actual_instruments="Credit default swap protection on investment-grade and high-yield corporate bond indices (CDX IG / HY).",
        proxy_note="CDS index prices aren't freely available, so this replays the hedge as put options on the high-yield bond ETF (HYG), "
                   "priced with Black-Scholes - the closest listed equivalent of insurance against corporate defaults.",
        summary="Bought crash insurance on corporate bonds when it was at its cheapest in years, then sold it at the panic peak.",
        thesis=(
            "In February 2020 credit spreads were near record lows - insurance on corporate bonds was historically cheap.",
            "Ackman expected COVID-19 to force economic shutdowns; companies with heavy debt would see their bonds fall and default risk jump.",
            "The hedge protected Pershing Square's long stock portfolio: if the crash came, the hedge would pay; if not, it would cost very little.",
        ),
        how_it_paid="Corporate bond prices crashed in March 2020 as investors fled to cash; the insurance's value rose about 100-fold. Ackman sold on 23 March - the day the Fed announced it would buy corporate bonds.",
        other_side="Funds that sold credit protection for income, and bond investors who had to sell into the panic.",
        lesson="Cheap insurance + a catalyst you can see coming = asymmetry. And sell insurance when everyone wants it: the Fed's intervention cut its value within days.",
        events=(("2020-02-24", "Italy locks down towns; markets start to fall"), ("2020-03-09", "Oil price war; circuit breaker trips"),
                ("2020-03-16", "S&P 500 falls 12% in a day"), ("2020-03-18", "Ackman warns on TV that 'hell is coming'"),
                ("2020-03-23", "Fed announces corporate bond buying - Ackman exits")),
    ),
    Trade(
        id="universa-2020", title="Universa's black-swan puts",
        fund="Universa Investments", manager="Mark Spitznagel (advised by Nassim Taleb)", period="Feb - Mar 2020", region="Global",
        style="Volatility", entry="2020-02-19", exit="2020-03-23", structure="options", budget=0.01, otm=0.25, tenor_days=42,
        legs=(Leg("^GSPC", -1, 1.0),),
        reported="+3,612% in March 2020 on its tail-hedge fund",
        reported_note="From Universa's investor letter. The strategy holds a small slice of very cheap, far out-of-the-money put options at all times, so it loses a little in most months.",
        actual_instruments="Far out-of-the-money S&P 500 put options, about 2 months to expiry, rolled continuously.",
        proxy_note="Replayed as S&P 500 puts 25% below the market, priced with Black-Scholes using VIX and a 'skew' (far-out puts cost more volatility).",
        summary="Not a forecast: permanent, cheap crash insurance that pays 100x+ in the rare crash.",
        thesis=(
            "Markets crash more often and more violently than a normal 'bell curve' predicts (fat tails), but far out-of-the-money puts are priced as if crashes were rare.",
            "Holding a small budget of such puts at all times costs a little each month, like an insurance premium.",
            "In a crash the puts' value rises explosively: the market falls toward the strike and implied volatility jumps at the same time.",
        ),
        how_it_paid="The S&P 500 fell 34% in 23 trading days from its 19 February 2020 record, and VIX hit 82 - both pushed the puts' value up many times over.",
        other_side="Option sellers collecting premium (short-volatility funds), who paid out several years of income in a month.",
        lesson="Tail hedging works as a programme, not a prediction. Shift the entry date to see how often the same puts expire worthless.",
        events=(("2020-02-19", "S&P 500 record high"), ("2020-02-24", "Italy locks down towns"), ("2020-03-09", "Circuit breaker trips"),
                ("2020-03-16", "S&P 500 falls 12%; VIX above 80"), ("2020-03-23", "Fed's unlimited QE; the bottom")),
    ),
    Trade(
        id="nifty-covid", title="Buying India's COVID panic",
        fund="Contrarian and long-only funds", manager="Discretionary", period="2020 - 2021", region="India", style="Equity",
        entry="2020-03-24", exit="2021-10-18", structure="linear", size=1.0,
        legs=(Leg("^NSEI", 1, 1.0),),
        reported="NIFTY 50 rose ~140% from the March 2020 low to its October 2021 peak",
        reported_note="A market-wide move: foreign investors sold record amounts in March 2020 while domestic investors and contrarian funds bought.",
        actual_instruments="NIFTY 50 futures, index funds and Indian equities.",
        summary="Buy when India VIX is above 80 and foreign investors are selling everything.",
        thesis=(
            "In March 2020 the NIFTY fell 38% in five weeks and India VIX reached about 84 - fear at a record.",
            "Foreign portfolio investors sold Indian shares worth over ₹60,000 crore in a month - forced selling, not a judgement on Indian companies.",
            "Central banks were flooding markets with money: the RBI cut rates by 0.75% on 27 March and the Fed promised unlimited bond buying.",
        ),
        how_it_paid="Markets recovered as lockdowns eased, interest rates stayed low and retail investors poured in; NIFTY passed its pre-COVID high by November 2020 and kept rising to 18,477 in October 2021.",
        other_side="Investors who sold in panic in March 2020 and waited for 'clarity' before buying back.",
        lesson="Volatility is highest at bottoms: the best entries feel worst. Shift the entry date and size to see what a few weeks earlier cost.",
        events=(("2020-03-23", "NIFTY closes at 7,610 - the low"), ("2020-03-24", "Nationwide lockdown announced"),
                ("2020-03-27", "RBI cuts rates by 0.75%"), ("2020-05-12", "₹20 lakh crore relief package"),
                ("2021-10-18", "NIFTY peaks at 18,477")),
    ),
    Trade(
        id="senvest-gme", title="GameStop: the value fund on the right side of the squeeze",
        fund="Senvest Management", manager="Richard Mashaal", period="2020 - 2021", region="Global", style="Equity",
        entry="2020-08-31", exit="2021-01-27", structure="linear", size=0.03,
        legs=(Leg("GME", 1, 1.0),),
        reported="~$700 million on GameStop",
        reported_note="Senvest bought in 2019-2020 as a value investment and sold most during the January 2021 squeeze; its fund was among the top performers of 2021.",
        actual_instruments="GameStop shares.",
        summary="A deeply out-of-favour stock with enormous short interest - and a catalyst that turned it into a short squeeze. "
                "(Senvest started buying earlier; the replay enters when Ryan Cohen's stake became public.)",
        thesis=(
            "GameStop traded near its cash and inventory value as investors assumed video games would move fully online.",
            "New consoles (late 2020) and an activist (Ryan Cohen bought ~10% in August 2020 and joined the board in January 2021) offered a turnaround.",
            "More than 100% of the shares available to trade had been sold short - any good news would force short sellers to buy back, pushing the price up further.",
        ),
        how_it_paid="Retail traders on Reddit piled in during January 2021. Short sellers covering their positions drove the price up about 17-fold in a few weeks, to a $347.51 close on 27 January (pre-split).",
        other_side="Melvin Capital, short GameStop, lost about 53% in January 2021 and needed a $2.75 billion rescue from Citadel and Point72. Use 'take the other side' to see its trade.",
        lesson="Short selling has unlimited downside: crowded shorts are a risk in themselves. And sizing matters - the same stock fell 80% within weeks.",
        events=(("2020-08-31", "Ryan Cohen's ~10% stake disclosed"), ("2021-01-11", "Cohen joins the board"),
                ("2021-01-25", "Melvin Capital's rescue reported"), ("2021-01-27", "Peak close $347.51 (pre-split)"),
                ("2021-01-28", "Brokers restrict buying; price halves")),
    ),
    Trade(
        id="macro-2022", title="2022: short bonds, long energy, long dollar",
        fund="Multi-strategy and macro funds (Citadel's record year)", manager="Ken Griffin's Citadel and peers", period="2022",
        region="Global", style="Macro", entry="2022-01-03", exit="2022-10-21", structure="linear", size=1.0,
        legs=(Leg("TLT", -1, 0.5), Leg("BZ=F", 1, 0.25), Leg("DX-Y.NYB", 1, 0.25)),
        reported="Citadel's Wellington fund: +38%, about $16 billion for clients - the largest annual hedge fund gain on record",
        reported_note="Citadel's gains came from commodities (notably natural gas), fixed income and equities across many teams; this replay is the macro theme, not Citadel's book.",
        actual_instruments="Interest-rate futures and swaps, energy futures, currency forwards - many teams running many trades.",
        proxy_note="Replays the year's dominant macro theme - short long-dated US Treasuries (TLT), long Brent crude and long the dollar index.",
        summary="Inflation at a 40-year high with interest rates at zero: bonds had to fall.",
        thesis=(
            "US inflation reached 7% at the end of 2021 (9.1% by June 2022) while the Fed's rate was still near zero - the Fed was far behind.",
            "To catch up the Fed would raise rates fast, pushing bond yields up and bond prices down, and pulling money into the dollar.",
            "Russia's invasion of Ukraine (24 February) cut energy supply and pushed oil and gas prices to records.",
        ),
        how_it_paid="The Fed raised rates from 0% to nearly 4% in 2022; long-dated Treasuries fell about 30% (their worst year in modern history), the dollar index reached a 20-year high and Brent touched $128 at the close.",
        other_side="Traditional 60/40 portfolios: stocks and bonds fell together for the first time in decades.",
        lesson="Multi-strategy funds win by running many uncorrelated bets with strict risk limits per team - the 2022 macro theme was one of many.",
        events=(("2022-02-24", "Russia invades Ukraine"), ("2022-03-08", "Brent closes near $128"), ("2022-03-16", "Fed's first hike"),
                ("2022-06-15", "Fed hikes 0.75%, the most since 1994"), ("2022-09-23", "UK 'mini-budget' sparks a bond crash"),
                ("2022-10-21", "US 10-year yield peaks above 4.2%")),
    ),
    Trade(
        id="nvidia-ai", title="Riding the AI boom: long Nvidia",
        fund="Duquesne Family Office and growth funds", manager="Stanley Druckenmiller and peers", period="2022 - 2024", region="Global",
        style="Equity", entry="2022-11-01", exit="2024-03-28", structure="linear", size=0.15,
        legs=(Leg("NVDA", 1, 1.0),),
        reported="Nvidia rose about 6.6x from November 2022 to March 2024",
        reported_note="Druckenmiller's family office disclosed Nvidia buying in late 2022 and said it cut much of the stake around March 2024 - before a further doubling.",
        actual_instruments="Nvidia shares and call options.",
        summary="Bet on the company selling the 'picks and shovels' of the AI gold rush.",
        thesis=(
            "Large AI models need huge numbers of specialised chips; Nvidia's GPUs and CUDA software dominated that market.",
            "After a 65% fall in 2022, the shares were priced for a slowdown in gaming and crypto demand, not for an AI boom.",
            "ChatGPT's launch (30 November 2022) set off an arms race among tech companies to build AI data centres.",
        ),
        how_it_paid="In May 2023 Nvidia forecast quarterly revenue of $11 billion against expectations near $7 billion; the stock jumped 24% in a day and kept rising as data-centre revenue multiplied.",
        other_side="Investors who sold semiconductor stocks in the 2022 downturn, and those short 'expensive' tech.",
        lesson="The biggest long trades combine a new demand wave with a dominant supplier. Slide the exit date: selling too early cost as much as being wrong.",
        events=(("2022-11-30", "ChatGPT launches"), ("2023-05-24", "Nvidia's revenue forecast shocks the market"),
                ("2024-02-21", "Data-centre revenue up 400% in a year"), ("2024-03-18", "Blackwell chips unveiled")),
    ),
    Trade(
        id="hindenburg-adani", title="Hindenburg vs Adani",
        fund="Hindenburg Research", manager="Nate Anderson", period="Jan - Feb 2023", region="India", style="Event",
        entry="2023-01-24", exit="2023-02-27", structure="linear", size=0.2, borrow=0.05,
        legs=(Leg("ADANIENT.NS", -1, 0.7), Leg("ADANIPORTS.NS", -1, 0.3)),
        reported="Adani Group lost over $100 billion of market value; Hindenburg disclosed about $4.1 million of gross revenue from the short",
        reported_note="India's rules make shorting hard, so Hindenburg's profit came mainly through a client's offshore derivatives. Adani denied the allegations; "
                      "in September 2025 SEBI closed key allegations without finding violations. Hindenburg shut down in January 2025.",
        actual_instruments="Short positions via offshore derivatives (through a client's fund) and US-traded Adani bonds.",
        proxy_note="Replays a short of Adani Enterprises and Adani Ports shares. Single-stock shorting in India is restricted to the F&O segment, and borrowing costs are high.",
        summary="An activist short seller publishes research alleging fraud and is positioned for the fall that follows.",
        thesis=(
            "Hindenburg's report (24 January 2023) alleged stock manipulation and accounting irregularities through offshore shell companies - claims the group denied.",
            "It also argued the listed companies were extremely expensive (some at hundreds of times earnings), so even without the allegations prices had far to fall.",
            "The report landed days before Adani Enterprises' ₹20,000 crore follow-on share sale (FPO) - a moment of maximum attention.",
        ),
        how_it_paid="Adani shares fell sharply; the FPO was fully subscribed but withdrawn on 1 February, and Adani Enterprises touched ₹1,017 on 3 February - about 70% below its pre-report price - rebounded, slid again in late February, then recovered when GQG Partners invested $1.87 billion in March.",
        other_side="Adani Group shareholders - and later, the group itself argued that regulators cleared it of the main allegations.",
        lesson="Activist shorts depend on catalysts and access: the market moved enormously but the short seller captured little of it, and the allegations remained contested.",
        events=(("2023-01-24", "Hindenburg publishes its report"), ("2023-01-27", "Adani Enterprises' FPO opens"),
                ("2023-02-01", "FPO withdrawn"), ("2023-02-03", "Adani Enterprises touches ₹1,017 intraday"),
                ("2023-03-02", "GQG Partners invests $1.87 billion")),
    ),
]
BY_ID = {t.id: t for t in CATALOGUE}


def all_symbols() -> list[str]:
    return sorted({s for t in CATALOGUE for s in t.symbols()} | set(VOL_INDEX.values()) | {"^IRX"})


# -------------------------------------------------------------- helpers
def _ndtr(x):
    return 0.5 * (1 + _erf(x / math.sqrt(2)))


def _erf(x):
    x = np.asarray(x, float)
    s = np.sign(x)
    a = np.abs(x)
    t = 1 / (1 + 0.3275911 * a)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * np.exp(-a * a)
    return s * y


def bs_vec(S0, K, T, r, sigma, call: bool) -> np.ndarray:
    """Vectorised Black-Scholes (no scipy needed)."""
    S0, K, T, r, sigma = np.broadcast_arrays(*(np.asarray(x, float) for x in (S0, K, T, r, sigma)))
    intrinsic = np.maximum(0.0, S0 - K) if call else np.maximum(0.0, K - S0)
    live = (T > 1e-9) & (sigma > 0)
    Ts = np.where(live, T, 1.0)
    sg = np.where(live, sigma, 1.0)
    sq = np.sqrt(Ts)
    d1 = (np.log(S0 / K) + (r + 0.5 * sg ** 2) * Ts) / (sg * sq)
    d2 = d1 - sg * sq
    if call:
        p = S0 * _ndtr(d1) - K * np.exp(-r * Ts) * _ndtr(d2)
    else:
        p = K * np.exp(-r * Ts) * _ndtr(-d2) - S0 * _ndtr(-d1)
    return np.where(live, p, intrinsic)


class Market:
    """Price panel for one trade: the legs on the first leg's trading calendar."""

    def __init__(self, px: pd.DataFrame, trade: Trade):
        cols = [s for s in trade.symbols() if s in px.columns]
        missing = [s for s in trade.symbols() if s not in px.columns or px[s].dropna().empty]
        if missing:
            raise LookupError(f"Prices for {', '.join(U.short(s) for s in missing)} are still downloading.")
        lead = trade.legs[0].symbol
        cal = px[lead].dropna().index
        self.px = px.loc[px.index.isin(cal), cols].ffill(limit=5)
        self.dates = self.px.index
        aux = px.loc[px.index.isin(cal)]
        self.rate = (aux["^IRX"].ffill().bfill() / 100).to_numpy() if "^IRX" in px.columns else np.full(len(cal), 0.02)
        self._trend = None
        self.vol = {}
        for leg in trade.legs:
            s = leg.symbol
            vix = VOL_INDEX.get(s)
            if vix and vix in px.columns and px[vix].notna().any():
                v = aux[vix].ffill().bfill().to_numpy() / 100 * ATM_FACTOR
            else:
                r = np.log(self.px[s]).diff()
                rv = r.rolling(21, min_periods=10).std().shift(1) * math.sqrt(252)
                v = (rv.bfill().fillna(0.2) * 1.10).clip(lower=0.08).to_numpy()
            self.vol[s] = v

    def trend_inputs(self) -> tuple[np.ndarray, np.ndarray]:
        """Daily returns and the trend rule's weights (computed once per trade): the average sign of
        the 1-, 3- and 12-month returns, sized 40% / volatility / number of markets, set each Friday."""
        if self._trend is None:
            px = self.px
            rets = np.log(px).diff()
            sig = sum(np.sign(px / px.shift(k) - 1).fillna(0) for k in (21, 63, 252)) / 3
            vol = (rets ** 2).ewm(halflife=30, min_periods=20).mean().pow(0.5) * math.sqrt(252)
            w = (sig * TREND_TARGET / px.shape[1] / vol.clip(lower=0.03)).fillna(0)
            fridays = pd.Series(self.dates.weekday == 4, index=self.dates)
            w = w.where(fridays, np.nan).ffill().fillna(0)
            self._trend = (px.pct_change().fillna(0).to_numpy(), w.to_numpy())
        return self._trend

    def index_of(self, date: str, shift: int = 0) -> int:
        i = int(self.dates.searchsorted(pd.Timestamp(date)))
        return int(min(max(i + shift, 0), len(self.dates) - 1))


def _leg_return(price: np.ndarray, p0: float, symbol: str) -> np.ndarray:
    """Return of a long position from p0: inverse-quoted currencies (rupees or yen per dollar)
    are measured for a dollar-based fund: long USD/INR = 1 - p0/p."""
    if symbol in INVERSE_QUOTE:
        return 1 - p0 / price
    return price / p0 - 1


def _path(trade: Trade, mk: Market, i0: int, i1: int, structure: str, size: float, budget: float, flip: bool,
          stop: float | None) -> dict:
    """Daily P&L of the trade (fraction of the fund) from i0 (entry close) to i1 (exit close)."""
    n = i1 - i0 + 1
    sign = -1 if flip else 1
    pnl = np.zeros(n)
    legs_out = []
    extra: dict = {}
    if structure == "trend":
        cols = list(mk.px.columns)
        r_simple, W = mk.trend_inputs()
        day = sign * size * np.nansum(W[i0:i1] * r_simple[i0 + 1:i1 + 1], axis=1)
        pnl[1:] = np.cumprod(1 + day) - 1
        gross = np.abs(W[i0:i1]).sum(axis=1) * size
        contrib = sign * size * np.nansum(W[i0:i1] * r_simple[i0 + 1:i1 + 1], axis=0)
        last_w = W[i1 - 1] if i1 - 1 >= i0 else W[i0]
        for j, c in enumerate(cols):
            legs_out.append({"symbol": c, "ticker": U.short(c), "name": U.name(c), "side": int(np.sign(last_w[j]) * sign) or 0,
                             "weight": float(abs(last_w[j]) * size), "p0": float(mk.px[c].iloc[i0]), "p1": float(mk.px[c].iloc[i1]),
                             "move": float(mk.px[c].iloc[i1] / mk.px[c].iloc[i0] - 1), "contribution": float(contrib[j])})
        extra["avg_gross"] = float(gross.mean()) if len(gross) else 0.0
    elif structure == "options":
        premium_total = 0.0
        value = np.zeros(n)
        mults = []
        for leg in trade.legs:
            p = mk.px[leg.symbol].to_numpy()
            side = leg.side * sign
            call = side > 0
            S0 = p[i0]
            K = S0 * (1 + trade.otm) if call else S0 * (1 - trade.otm)
            days_left = np.maximum(0, trade.tenor_days - np.arange(n))
            T = days_left / 252
            S = p[i0:i1 + 1]
            mny = np.log(np.maximum(S, 1e-9) / K)
            # far out-of-the-money options cost more volatility than at-the-money ones (the "skew")
            skew = np.clip(1 + SKEW * (mny if not call else -mny), 1.0, SKEW_CAP)
            sigma = mk.vol[leg.symbol][i0:i1 + 1] * skew
            r = mk.rate[i0:i1 + 1]
            price = bs_vec(S, K, T, r, sigma, call)
            # after expiry the payoff is frozen at its expiry value
            exp_k = min(trade.tenor_days, n - 1)
            if trade.tenor_days < n:
                price[exp_k:] = price[exp_k]
            p0 = max(float(price[0]), 1e-6 * S0)
            spend = budget * leg.weight
            units = spend / p0
            value += units * price
            premium_total += spend
            mults.append(float(price[-1] / p0))
            legs_out.append({"symbol": leg.symbol, "ticker": U.short(leg.symbol), "name": U.name(leg.symbol), "side": side,
                             "weight": float(spend), "p0": float(S0), "p1": float(S[-1]), "move": float(S[-1] / S0 - 1),
                             "contribution": float(units * (price[-1] - p0)), "option": "call" if call else "put",
                             "strike": float(K), "premium_pct_spot": float(p0 / S0), "iv0": float(sigma[0]),
                             "multiple": float(price[-1] / p0), "expiry_days": trade.tenor_days})
        pnl = value - premium_total
        pnl[0] = 0.0
        extra["premium"] = premium_total
        extra["multiple"] = float((pnl[-1] + premium_total) / premium_total) if premium_total else None
    else:   # linear
        for leg in trade.legs:
            p = mk.px[leg.symbol].to_numpy()
            side = leg.side * sign
            notional = size * leg.weight
            ret = _leg_return(p[i0:i1 + 1], p[i0], leg.symbol)
            leg_pnl = side * notional * ret
            if side < 0 and trade.borrow:
                leg_pnl -= notional * trade.borrow * np.arange(n) / 252
            pnl += leg_pnl
            legs_out.append({"symbol": leg.symbol, "ticker": U.short(leg.symbol), "name": U.name(leg.symbol), "side": side,
                             "weight": float(notional), "p0": float(p[i0]), "p1": float(p[i1]), "move": float(ret[-1]),
                             "contribution": float(leg_pnl[-1])})
        cost = TRADING_COST * size
        pnl -= cost
        pnl[0] = -cost
        pnl[-1] -= cost
    # stop-loss: get out at the first close where the loss reaches the limit
    stopped = None
    if stop:
        hit = np.where(pnl <= -stop)[0]
        hit = hit[hit > 0]
        if len(hit):
            k = int(hit[0])
            pnl[k + 1:] = pnl[k]
            stopped = k
    return {"pnl": pnl, "legs": legs_out, "stopped": stopped, **extra}


def _defaults(trade: Trade) -> dict:
    return {"entry_shift": 0, "exit_shift": 0, "size": trade.size, "budget": trade.budget, "stop": None,
            "structure": trade.structure, "flip": False}


def _clean_params(trade: Trade, p: dict | None) -> dict:
    out = _defaults(trade)
    for k, v in (p or {}).items():
        if v is None or k not in out:
            continue
        out[k] = v
    out["entry_shift"] = int(max(-SHIFT_RANGE, min(SHIFT_RANGE, out["entry_shift"])))
    out["exit_shift"] = int(max(-SHIFT_RANGE, min(SHIFT_RANGE * 2, out["exit_shift"])))
    out["size"] = float(max(0.01, min(5.0, out["size"])))
    out["budget"] = float(max(0.0005, min(0.5, out["budget"])))
    out["stop"] = float(out["stop"]) if out["stop"] else None
    if out["stop"] is not None and not (0 < out["stop"] < 5):
        out["stop"] = None
    allowed = structures(trade)
    if out["structure"] not in allowed:
        out["structure"] = trade.structure
    out["flip"] = bool(out["flip"])
    return out


def structures(trade: Trade) -> list[str]:
    if trade.structure == "trend":
        return ["trend"]
    return ["linear", "options"]


def _window(trade: Trade, mk: Market, p: dict) -> tuple[int, int]:
    i0 = mk.index_of(trade.entry, p["entry_shift"])
    i1_base = mk.index_of(trade.exit)
    hold = max(1, i1_base - mk.index_of(trade.entry))
    i1 = min(len(mk.dates) - 1, i0 + max(1, hold + p["exit_shift"]))
    if i1 <= i0:
        raise ValueError("the exit must come after the entry")
    return i0, i1


def run(trade: Trade, mk: Market, params: dict | None = None) -> dict:
    p = _clean_params(trade, params)
    i0, i1 = _window(trade, mk, p)
    res = _path(trade, mk, i0, i1, p["structure"], p["size"], p["budget"], p["flip"], p["stop"])
    pnl = res["pnl"]
    nav = 1 + pnl
    dd = nav / np.maximum.accumulate(nav) - 1
    exposure = p["budget"] if p["structure"] == "options" else (res.get("avg_gross") or p["size"])
    days = i1 - i0
    final = float(pnl[res["stopped"]] if res["stopped"] is not None else pnl[-1])
    years = max(days / 252, 1 / 252)
    under = 0
    longest = 0
    for x in pnl:
        under = under + 1 if x < 0 else 0
        longest = max(longest, under)
    return {
        "params": p, "entry_date": mk.dates[i0].strftime("%Y-%m-%d"), "exit_date": mk.dates[i1].strftime("%Y-%m-%d"),
        "dates": [d.strftime("%Y-%m-%d") for d in mk.dates[i0:i1 + 1]], "pnl": pnl,
        "fund_return": final, "position_return": final / exposure if exposure else None, "exposure": exposure,
        "max_dd": float(dd.min()), "worst": float(pnl.min()), "best": float(pnl.max()),
        "worst_date": mk.dates[i0 + int(pnl.argmin())].strftime("%Y-%m-%d"),
        "days": days, "annualised": float((1 + final) ** (1 / years) - 1) if final > -1 else -1.0,
        "longest_underwater": longest, "stopped": mk.dates[i0 + res["stopped"]].strftime("%Y-%m-%d") if res["stopped"] is not None else None,
        "legs": res["legs"], "premium": res.get("premium"), "multiple": res.get("multiple"),
    }


def timing(trade: Trade, mk: Market, params: dict | None = None, step: int = 5) -> dict:
    """Fund return of the same trade entered earlier/later (same holding period), and exited earlier/later."""
    p = _clean_params(trade, params)
    base_i0 = mk.index_of(trade.entry)
    hold = max(1, mk.index_of(trade.exit) - base_i0)
    entry_pts, exit_pts = [], []
    for sh in range(-SHIFT_RANGE, SHIFT_RANGE + 1, step):
        i0 = base_i0 + sh
        i1 = i0 + max(1, hold + p["exit_shift"])
        if (trade.structure == "trend" and i0 < 260) or i0 < 1 or i1 >= len(mk.dates):
            continue
        r = _path(trade, mk, i0, i1, p["structure"], p["size"], p["budget"], p["flip"], p["stop"])
        v = r["pnl"][r["stopped"]] if r["stopped"] is not None else r["pnl"][-1]
        entry_pts.append({"shift": sh, "date": mk.dates[i0].strftime("%Y-%m-%d"), "ret": float(v)})
    i0 = base_i0 + p["entry_shift"]
    if 0 < i0 < len(mk.dates) - 1:
        for sh in range(-hold + 1, SHIFT_RANGE * 2 + 1, step):
            i1 = i0 + hold + sh
            if i1 <= i0 or i1 >= len(mk.dates):
                continue
            r = _path(trade, mk, i0, i1, p["structure"], p["size"], p["budget"], p["flip"], p["stop"])
            v = r["pnl"][r["stopped"]] if r["stopped"] is not None else r["pnl"][-1]
            exit_pts.append({"shift": sh, "date": mk.dates[i1].strftime("%Y-%m-%d"), "ret": float(v)})
    share = float(np.mean([x["ret"] > 0 for x in entry_pts])) if entry_pts else None
    return {"entry": entry_pts, "exit": exit_pts, "share_profitable": share}


def context(trade: Trade, mk: Market, i0: int, i1: int, pad: int = 126) -> dict:
    """Each leg's price around the trade, indexed to 100 at the entry."""
    a, b = max(0, i0 - pad), min(len(mk.dates) - 1, i1 + pad)
    out = {"dates": [d.strftime("%Y-%m-%d") for d in mk.dates[a:b + 1]], "entry_index": i0 - a, "exit_index": i1 - a, "series": []}
    syms = trade.symbols() if trade.structure != "trend" else ["^GSPC", "TLT", "BZ=F", "GC=F", "JPY=X"]
    for s in syms:
        if s not in mk.px.columns:
            continue
        p = mk.px[s].to_numpy()
        out["series"].append({"symbol": s, "ticker": U.short(s), "name": U.name(s),
                              "values": [round(float(x / p[i0] * 100), 3) if np.isfinite(x) else None for x in p[a:b + 1]]})
    return out


def events(trade: Trade, mk: Market, i0: int, i1: int, pnl: np.ndarray) -> list[dict]:
    out = []
    for d, text in trade.events:
        i = int(mk.dates.searchsorted(pd.Timestamp(d)))
        if i >= len(mk.dates):
            continue
        k = i - i0
        out.append({"date": d, "text": text, "in_trade": 0 <= k <= i1 - i0,
                    "pnl": float(pnl[k]) if 0 <= k < len(pnl) else None})
    return out


def card(trade: Trade) -> dict:
    return {
        "id": trade.id, "title": trade.title, "fund": trade.fund, "manager": trade.manager, "period": trade.period,
        "region": trade.region, "style": trade.style, "entry": trade.entry, "exit": trade.exit, "structure": trade.structure,
        "size": trade.size, "budget": trade.budget, "reported": trade.reported, "summary": trade.summary,
        "proxy": bool(trade.proxy_note), "symbols": [U.short(s) for s in trade.symbols()][:6],
        "n_legs": len(trade.legs), "structures": structures(trade),
    }


def detail_static(trade: Trade) -> dict:
    return {**card(trade), "reported_note": trade.reported_note, "actual_instruments": trade.actual_instruments,
            "proxy_note": trade.proxy_note, "thesis": list(trade.thesis), "how_it_paid": trade.how_it_paid,
            "other_side": trade.other_side, "lesson": trade.lesson, "otm": trade.otm, "tenor_days": trade.tenor_days,
            "legs_def": [{"symbol": leg.symbol, "ticker": U.short(leg.symbol), "name": U.name(leg.symbol), "side": leg.side,
                          "weight": leg.weight} for leg in trade.legs]}


def replay(px: pd.DataFrame, trade_id: str, params: dict | None = None, with_timing: bool = True) -> dict:
    trade = BY_ID.get(trade_id)
    if trade is None:
        raise ValueError(f"unknown trade '{trade_id}'")
    mk = Market(px, trade)
    res = run(trade, mk, params)
    base = run(trade, mk, None)
    p = res["params"]
    i0, i1 = _window(trade, mk, p)
    out = {
        "trade": detail_static(trade), "result": {k: v for k, v in res.items() if k not in ("pnl", "dates")},
        "as_traded": {k: base[k] for k in ("fund_return", "position_return", "max_dd", "days", "entry_date", "exit_date", "multiple")},
        "curve": {"dates": res["dates"], "pnl": [round(float(x), 6) for x in res["pnl"]]},
        "context": context(trade, mk, i0, i1), "events": events(trade, mk, i0, i1, res["pnl"]),
        "limits": {"first": mk.dates[0].strftime("%Y-%m-%d"), "last": mk.dates[-1].strftime("%Y-%m-%d"),
                   "max_entry_shift": int(min(SHIFT_RANGE, len(mk.dates) - 2 - mk.index_of(trade.entry))),
                   "min_entry_shift": int(max(-SHIFT_RANGE, -mk.index_of(trade.entry) + 1)),
                   "hold": int(mk.index_of(trade.exit) - mk.index_of(trade.entry))},
    }
    if with_timing:
        out["timing"] = timing(trade, mk, params)
    return S.clean(out)


def summary(px: pd.DataFrame) -> list[dict]:
    """The catalogue with each trade's default replay (for the cards and the league table)."""
    out = []
    for t in CATALOGUE:
        row = card(t)
        try:
            mk = Market(px, t)
            r = run(t, mk, None)
            row.update({"fund_return": r["fund_return"], "position_return": r["position_return"], "max_dd": r["max_dd"],
                        "days": r["days"], "multiple": r["multiple"], "exposure": r["exposure"],
                        "spark": [round(float(x), 5) for x in r["pnl"][:: max(1, len(r["pnl"]) // 60)]],
                        "entry_date": r["entry_date"], "exit_date": r["exit_date"]})
        except LookupError as exc:
            row["error"] = str(exc)
        out.append(row)
    return S.clean(out)
