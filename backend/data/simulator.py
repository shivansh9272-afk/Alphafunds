"""
simulator.py
------------
An offline, simulated market for demos and tests (``run.py --synthetic``).

Real data is always better - this exists so the app and its tests run with no
internet, and it is labelled "Simulated market" everywhere it is used. It is
built to behave like the real thing in the ways the desks care about:

* Index, oil, gold, currency and interest-rate paths pass through
  approximate real historical levels ("knots" - e.g. Brent near $146 in July
  2008, $20 in April 2020, $128 in March 2022), with random day-to-day moves
  in between (a Brownian bridge), and calm and crisis periods (2008, 2020...).
* Stocks = market beta + sector moves + an oil sensitivity that depends on
  the company's role (Indian refiners lose when crude rises; producers gain)
  + a slowly drifting company trend (so momentum exists, weakly) + noise.
* A few same-sector pairs share a common trend (cointegrated), which the
  statistical-arbitrage desk should find; India's July 2022 windfall tax hits
  the oil producers on that day.
* VIX = recent realised volatility plus a premium, so selling volatility pays
  on average and loses in crashes, as it does in reality.
"""

from __future__ import annotations

import math
import zlib
from datetime import date

import numpy as np
import pandas as pd

from .. import universe as U
from ..config import HISTORY_START

NOW = "now"   # placeholder for the last simulated day in the knot lists

# ------------------------------------------------------------- level knots
# (date, level) pairs the simulated path passes through - approximate real values.
KNOTS: dict[str, list[tuple[str, float]]] = {
    "^GSPC": [("2007-01-02", 1418), ("2007-10-09", 1565), ("2008-09-12", 1252), ("2008-11-20", 752), ("2009-03-09", 677),
              ("2010-04-23", 1217), ("2010-07-02", 1022), ("2011-04-29", 1364), ("2011-10-03", 1099), ("2013-12-31", 1848),
              ("2015-07-20", 2128), ("2016-02-11", 1829), ("2018-01-26", 2873), ("2018-12-24", 2351), ("2020-02-19", 3386),
              ("2020-03-23", 2237), ("2021-12-31", 4766), ("2022-10-12", 3577), ("2023-12-29", 4770), ("2024-12-31", 5882),
              ("2025-02-19", 6144), ("2025-04-08", 4983), ("2025-12-31", 6850), (NOW, 6700)],
    "^NDX": [("2007-01-02", 1756), ("2009-03-09", 1043), ("2015-12-31", 4593), ("2020-02-19", 9718), ("2020-03-20", 6994),
             ("2021-11-19", 16573), ("2022-12-28", 10679), ("2024-12-31", 21012), ("2025-04-08", 17090),
             ("2025-12-31", 25300), (NOW, 24600)],
    "^NSEI": [("2007-01-02", 3966), ("2008-01-08", 6287), ("2008-10-27", 2524), ("2009-03-09", 2573), ("2010-11-05", 6312),
              ("2011-12-20", 4544), ("2013-12-31", 6304), ("2015-03-03", 8996), ("2016-02-29", 6987), ("2017-12-29", 10531),
              ("2020-01-14", 12362), ("2020-03-23", 7610), ("2021-10-18", 18477), ("2022-06-17", 15294), ("2022-12-30", 18105),
              ("2023-12-29", 21731), ("2024-09-26", 26216), ("2025-03-03", 21800), ("2025-12-31", 26100), (NOW, 25100)],
    "^N225": [("2007-01-04", 17353), ("2009-03-10", 7055), ("2012-11-13", 8661), ("2012-12-28", 10395),
              ("2013-04-03", 12362), ("2013-04-05", 12834), ("2013-05-22", 15627), ("2013-05-23", 14484),
              ("2013-06-13", 12445), ("2013-12-30", 16291), ("2015-06-24", 20868), ("2020-03-19", 16553),
              ("2021-09-14", 30670), ("2024-07-11", 42224), ("2025-04-07", 31136), ("2025-12-30", 50300), (NOW, 48500)],
    "^FTSE": [("2007-01-02", 6220), ("2009-03-03", 3512), ("2018-05-22", 7877), ("2020-03-23", 4994), ("2025-12-31", 9900),
              (NOW, 9400)],
    "^GDAXI": [("2007-01-02", 6681), ("2009-03-06", 3666), ("2015-04-10", 12375), ("2020-02-19", 13789), ("2020-03-18", 8442),
               ("2025-12-30", 24500), (NOW, 24100)],
    "^HSI": [("2007-01-02", 20311), ("2007-10-30", 31638), ("2008-10-27", 11016), ("2018-01-26", 33154), ("2024-01-22", 14961),
             ("2025-12-31", 25700), (NOW, 26000)],
    "BZ=F": [("2007-01-02", 61), ("2008-07-11", 146), ("2008-12-24", 37), ("2009-12-31", 78), ("2010-12-31", 95),
             ("2011-04-08", 127), ("2011-12-30", 107), ("2012-03-13", 125), ("2012-06-22", 89), ("2013-12-31", 111),
             ("2014-06-19", 115), ("2014-11-26", 78), ("2014-11-28", 70), ("2014-12-31", 57), ("2015-05-13", 67),
             ("2016-01-20", 28), ("2016-06-08", 52), ("2016-11-29", 46.4), ("2016-11-30", 50.5), ("2017-06-21", 44.8),
             ("2018-10-03", 86), ("2018-12-24", 50.5), ("2019-04-25", 74.6), ("2019-09-13", 60.2), ("2019-09-16", 69.0),
             ("2019-12-31", 66), ("2020-03-06", 45.3), ("2020-03-09", 34.4), ("2020-04-21", 19.3), ("2020-12-31", 51.8),
             ("2021-10-26", 86.4), ("2021-12-01", 68.9), ("2021-12-31", 77.8), ("2022-01-03", 79.0),
             ("2022-02-23", 96.8), ("2022-02-24", 99.1), ("2022-03-08", 128), ("2022-04-11", 98.5),
             ("2022-06-08", 123.6), ("2022-07-01", 111.6), ("2022-09-26", 84.1), ("2022-10-21", 93.5), ("2022-11-07", 98.6),
             ("2022-12-30", 85.9), ("2023-03-31", 79.8), ("2023-04-03", 84.9),
             ("2023-06-12", 72), ("2023-09-27", 96.6), ("2023-10-06", 84.6), ("2023-10-09", 88.2), ("2024-04-05", 91.2),
             ("2024-09-10", 69.2), ("2024-10-03", 77.6), ("2025-01-15", 82), ("2025-05-05", 60.2), ("2025-06-12", 69.4),
             ("2025-06-13", 74.2), ("2025-06-20", 77), ("2025-06-24", 67.1), ("2025-12-31", 61), (NOW, 65)],
    "NG=F": [("2007-01-02", 6.3), ("2008-07-03", 13.3), ("2009-09-03", 2.5), ("2012-04-19", 1.9), ("2014-02-24", 6.1),
             ("2016-03-03", 1.6), ("2018-11-14", 4.8), ("2020-06-25", 1.5), ("2022-08-22", 9.7), ("2023-02-22", 2.0),
             ("2024-02-20", 1.6), ("2025-03-10", 4.4), ("2025-12-31", 4.0), (NOW, 3.4)],
    "GC=F": [("2007-01-02", 630), ("2008-03-17", 1003), ("2008-10-24", 720), ("2009-04-01", 920), ("2009-12-02", 1215),
             ("2010-02-05", 1050), ("2010-12-31", 1420), ("2011-08-22", 1890), ("2011-09-06", 1875), ("2011-12-29", 1540),
             ("2012-10-04", 1790), ("2013-04-11", 1560), ("2013-04-15", 1360), ("2013-06-27", 1200),
             ("2015-12-17", 1050), ("2016-07-06", 1370), ("2018-08-16", 1170), ("2020-08-06", 2060), ("2021-03-08", 1680),
             ("2022-03-08", 2050), ("2022-09-27", 1630), ("2023-12-29", 2070), ("2024-10-30", 2790), ("2024-12-31", 2640),
             ("2025-04-21", 3420), ("2025-10-20", 4350), ("2025-12-31", 4300), (NOW, 4100)],
    "SI=F": [("2007-01-02", 13), ("2008-10-28", 9), ("2011-04-28", 48), ("2015-12-14", 13.7), ("2020-03-18", 12),
             ("2020-08-06", 29), ("2024-10-22", 34.5), ("2025-12-31", 60), (NOW, 55)],
    "HG=F": [("2007-01-02", 2.9), ("2008-12-24", 1.3), ("2011-02-14", 4.6), ("2016-01-15", 2.0), ("2020-03-23", 2.1),
             ("2021-05-10", 4.8), ("2022-07-14", 3.2), ("2024-05-20", 5.0), ("2025-12-31", 5.4), (NOW, 5.0)],
    "AGRI": [("2007-01-02", 28), ("2008-02-27", 42), ("2010-06-07", 25), ("2011-03-04", 34), ("2016-01-20", 20),
             ("2020-04-21", 13.5), ("2022-04-21", 22.5), ("2024-12-31", 27), (NOW, 26)],
    "INR=X": [("2007-01-02", 44.2), ("2007-12-31", 39.4), ("2009-03-03", 51.9), ("2011-07-27", 44.0), ("2013-05-01", 53.9),
              ("2013-05-22", 55.4), ("2013-06-20", 59.6), ("2013-07-08", 60.7), ("2013-08-16", 62.0), ("2013-08-28", 68.0),
              ("2013-09-04", 67.0), ("2013-09-19", 61.8), ("2013-12-31", 61.9),
              ("2016-11-24", 68.7), ("2018-01-25", 63.5), ("2018-10-09", 74.4), ("2020-04-16", 76.9), ("2022-10-19", 83.2),
              ("2024-12-31", 85.6), ("2025-12-31", 90.0), (NOW, 88.8)],
    "EURUSD=X": [("2007-01-02", 1.32), ("2008-07-15", 1.59), ("2008-10-27", 1.25), ("2011-05-04", 1.48), ("2015-03-13", 1.05),
                 ("2018-02-15", 1.25), ("2022-01-03", 1.13), ("2022-09-27", 0.96),
                 ("2022-10-21", 0.986), ("2023-07-17", 1.12), ("2025-01-13", 1.02), ("2025-09-16", 1.18),
                 (NOW, 1.16)],
    "JPY=X": [("2007-01-02", 119), ("2011-10-31", 76), ("2012-11-13", 79.4), ("2012-12-17", 84.2), ("2013-04-03", 93.3),
              ("2013-04-05", 97.6), ("2013-05-22", 103.2), ("2013-06-13", 94.2), ("2015-06-05", 125), ("2016-06-24", 100), ("2022-01-03", 115.3), ("2022-10-20", 150.1),
              ("2022-10-21", 147.6),
              ("2024-07-03", 161), ("2025-04-21", 140), (NOW, 151)],
    "GBPUSD=X": [("2007-01-02", 1.96), ("2008-12-29", 1.44), ("2016-06-22", 1.470), ("2016-06-23", 1.488),
                 ("2016-06-24", 1.368), ("2016-06-27", 1.322), ("2016-07-06", 1.296), ("2016-10-06", 1.262), ("2016-10-07", 1.240),
                 ("2022-01-03", 1.35), ("2022-09-26", 1.07), ("2022-10-21", 1.13), ("2024-09-27", 1.34),
                 (NOW, 1.33)],
    "AUDUSD=X": [("2007-01-02", 0.79), ("2008-10-27", 0.63), ("2011-07-27", 1.10), ("2015-09-04", 0.69), ("2020-03-19", 0.57),
                 ("2021-02-25", 0.80), ("2022-10-13", 0.62), ("2025-04-08", 0.60), (NOW, 0.66)],
}
YIELD_KNOTS: dict[str, list[tuple[str, float]]] = {      # percent
    "^TNX": [("2007-01-02", 4.7), ("2007-06-12", 5.2), ("2008-12-18", 2.1), ("2009-06-10", 3.9), ("2010-10-08", 2.4),
             ("2011-02-08", 3.7), ("2012-07-24", 1.4), ("2013-12-31", 3.0), ("2015-01-30", 1.7), ("2015-12-31", 2.3),
             ("2016-07-08", 1.4), ("2018-11-08", 3.2), ("2019-08-28", 1.5), ("2020-03-09", 0.6), ("2020-08-04", 0.5),
             ("2021-03-31", 1.7), ("2021-12-31", 1.5), ("2022-06-14", 3.5), ("2022-10-21", 4.3), ("2023-04-06", 3.3),
             ("2023-10-19", 5.0), ("2023-12-27", 3.8), ("2024-04-25", 4.7), ("2024-09-16", 3.6), ("2025-01-14", 4.8),
             ("2025-12-31", 4.15), (NOW, 4.05)],
    "^IRX": [("2007-01-02", 5.0), ("2007-08-20", 3.9), ("2008-03-17", 1.0), ("2008-12-10", 0.02), ("2015-11-30", 0.2),
             ("2016-12-30", 0.5), ("2018-12-28", 2.4), ("2019-07-31", 2.0), ("2020-03-31", 0.05), ("2022-02-28", 0.3),
             ("2022-12-30", 4.3), ("2023-07-31", 5.3), ("2024-08-30", 5.1), ("2024-12-31", 4.3), ("2025-12-31", 3.6),
             (NOW, 3.5)],
}
# Approximate real closes that a few stocks/ETFs are pinned to (split-adjusted), so the Legendary
# Trades page replays recognisable moves offline. Prices between these points stay random.
PINS: dict[str, list[tuple[str, float]]] = {
    "BAC": [("2007-01-03", 53.3), ("2007-10-01", 51), ("2008-03-17", 35), ("2008-07-15", 19), ("2008-09-12", 33),
            ("2009-02-27", 3.95), ("2009-03-06", 3.14), ("2009-05-08", 14.0), ("2009-10-14", 18.4), ("2009-12-31", 15.06),
            ("2011-12-19", 4.99), ("2016-06-27", 12.2), ("2018-01-26", 32.8), ("2020-02-12", 35.4), ("2020-03-23", 18.1),
            ("2022-01-14", 49.4), ("2023-10-27", 25.5), ("2024-12-31", 44), ("2025-12-31", 52), (NOW, 51)],
    "C": [("2007-01-03", 556), ("2007-12-31", 294), ("2008-03-17", 199), ("2008-11-21", 37.7), ("2009-02-27", 15.0),
          ("2009-03-05", 10.2), ("2009-06-01", 37), ("2009-12-31", 33.1), ("2011-12-30", 26.3), ("2016-02-11", 35),
          ("2018-01-26", 80), ("2020-03-23", 38.3), ("2021-06-01", 81), ("2023-10-27", 38.7), ("2024-12-31", 70.4),
          ("2025-12-31", 110), (NOW, 105)],
    "NVDA": [("2007-01-03", 0.53), ("2007-10-31", 0.88), ("2008-11-20", 0.14), ("2015-12-31", 0.82), ("2018-10-01", 7.0),
             ("2018-12-24", 3.2), ("2020-02-19", 7.8), ("2020-03-18", 4.9), ("2021-11-29", 33.3), ("2022-10-14", 11.23),
             ("2022-11-01", 13.6), ("2022-11-30", 16.9), ("2022-12-30", 14.6), ("2023-05-24", 30.5), ("2023-05-25", 38.0),
             ("2023-07-18", 47.5), ("2023-10-31", 40.8), ("2023-12-29", 49.5), ("2024-02-22", 78.5), ("2024-03-08", 87.5),
             ("2024-03-28", 90.4), ("2024-04-19", 76.2), ("2024-06-18", 135.6), ("2024-08-07", 98.9), ("2024-12-31", 134.3),
             ("2025-01-24", 142.6), ("2025-01-27", 118.4), ("2025-04-04", 94.3), ("2025-10-29", 207), ("2025-12-31", 186),
             (NOW, 190)],
    "TLT": [("2007-01-03", 88), ("2008-12-18", 122), ("2012-07-24", 132), ("2013-12-31", 101), ("2016-07-08", 143),
            ("2018-10-05", 112), ("2020-03-09", 171), ("2021-03-18", 135), ("2022-01-03", 148), ("2022-10-21", 92),
            ("2023-04-05", 108), ("2023-10-19", 83), ("2023-12-27", 100), ("2024-12-31", 87), ("2025-12-31", 88), (NOW, 89)],
    "HYG": [("2007-04-11", 100), ("2008-12-12", 58), ("2009-12-31", 88), ("2015-12-14", 77), ("2018-12-24", 80),
            ("2020-02-20", 88.4), ("2020-03-23", 70.0), ("2020-04-09", 80.0), ("2021-12-31", 87), ("2022-09-30", 70),
            ("2024-12-31", 78.5), (NOW, 80)],
    "ADANIPORTS.NS": [("2007-11-27", 200), ("2008-11-20", 60), ("2015-12-31", 260), ("2019-12-31", 370), ("2020-03-24", 250),
                      ("2022-12-30", 830), ("2023-01-24", 761), ("2023-01-27", 640), ("2023-02-01", 600), ("2023-02-03", 499),
                      ("2023-02-27", 563), ("2023-03-31", 640), ("2024-06-03", 1580), ("2024-11-21", 1110),
                      ("2025-12-31", 1450), (NOW, 1420)],
    "DHI": [("2007-01-03", 26.5), ("2007-12-31", 12.9), ("2008-03-17", 12.0), ("2008-11-20", 4.1), ("2009-12-31", 10.9),
            ("2012-12-31", 19.8), ("2015-12-31", 32), ("2020-02-19", 62), ("2020-03-23", 27), ("2021-12-31", 108),
            ("2023-12-29", 152), ("2024-09-19", 199), ("2025-12-31", 150), (NOW, 160)],
    "LEN": [("2007-01-03", 54), ("2007-12-31", 17.9), ("2008-03-17", 15.5), ("2008-11-20", 5.8), ("2009-03-06", 6.0),
            ("2012-12-31", 38.7), ("2020-03-23", 33), ("2021-12-31", 116), ("2023-12-29", 149), ("2024-09-19", 190),
            ("2025-12-31", 115), (NOW, 125)],
    "KBH": [("2007-01-03", 51), ("2007-12-31", 21.6), ("2008-03-17", 21), ("2008-11-20", 7.0), ("2009-12-31", 13.7),
            ("2012-12-31", 15.8), ("2020-03-23", 13), ("2021-12-31", 44.7), ("2023-12-29", 62), ("2024-09-19", 88),
            ("2025-12-31", 62), (NOW, 65)],
    "PHM": [("2007-01-03", 33), ("2007-12-31", 10.5), ("2008-03-17", 12), ("2008-11-20", 6.8), ("2009-03-06", 6.5),
            ("2012-12-31", 18), ("2020-03-23", 19), ("2021-12-31", 57), ("2023-12-29", 103), ("2024-09-19", 147),
            ("2025-12-31", 115), (NOW, 120)],
    "GME": [("2007-01-03", 11.0), ("2007-12-31", 15.0), ("2008-11-20", 4.5), ("2013-11-29", 13.8), ("2015-11-30", 11.5),
            ("2017-12-29", 4.5), ("2019-08-15", 0.80), ("2020-04-02", 0.70), ("2020-07-31", 1.00), ("2020-08-28", 1.36),
            ("2020-08-31", 1.68), ("2020-10-08", 3.40), ("2020-11-30", 4.20), ("2020-12-31", 4.71), ("2021-01-12", 4.99),
            ("2021-01-13", 7.85), ("2021-01-21", 10.76), ("2021-01-22", 16.25), ("2021-01-25", 19.20), ("2021-01-26", 36.99),
            ("2021-01-27", 86.88), ("2021-01-28", 48.40), ("2021-01-29", 81.25), ("2021-02-02", 22.50), ("2021-02-04", 13.38),
            ("2021-02-19", 10.15), ("2021-02-24", 22.93), ("2021-02-25", 27.18), ("2021-03-10", 61.70), ("2021-06-08", 75.6),
            ("2021-12-31", 39.3), ("2022-12-30", 18.46), ("2024-05-14", 48.75), ("2024-06-07", 28.2), ("2024-12-31", 31.3),
            ("2025-12-31", 23), (NOW, 24)],
    "ADANIENT.NS": [("2007-01-02", 60), ("2008-01-08", 200), ("2008-11-20", 60), ("2015-12-31", 80), ("2018-12-31", 150),
                    ("2019-12-31", 220), ("2020-03-24", 130), ("2021-12-31", 1720), ("2022-12-21", 4165), ("2023-01-24", 3442),
                    ("2023-01-25", 3389), ("2023-01-27", 2762), ("2023-01-30", 2892), ("2023-01-31", 2973),
                    ("2023-02-01", 2165), ("2023-02-02", 1565), ("2023-02-03", 1531), ("2023-02-06", 1391),
                    ("2023-02-08", 1950), ("2023-02-14", 1720), ("2023-02-27", 1250), ("2023-03-03", 1780), ("2023-03-31", 1750), ("2023-06-30", 2400),
                    ("2023-12-04", 2800), ("2024-01-03", 3050), ("2024-06-03", 3743), ("2024-11-21", 2183),
                    ("2024-12-31", 2550), ("2025-12-31", 2400), (NOW, 2350)],
}

# calm / crisis periods: volatility multipliers
STRESS = [("2008-09-12", "2009-03-31", 3.0), ("2010-05-03", "2010-06-30", 1.6), ("2011-08-01", "2011-10-31", 2.0),
          ("2013-05-22", "2013-08-30", 1.4), ("2015-08-17", "2015-09-30", 1.7), ("2016-01-04", "2016-02-12", 1.5),
          ("2018-02-01", "2018-02-28", 1.8), ("2018-10-01", "2018-12-31", 1.6), ("2020-02-20", "2020-04-30", 3.6),
          ("2020-05-01", "2020-06-30", 1.6), ("2022-01-03", "2022-10-31", 1.4), ("2025-04-01", "2025-04-30", 2.2)]
# first trading day (listing) where it is later than the history start
LISTED = {"META": "2012-05-18", "V": "2008-03-19", "ABBV": "2013-01-02", "PSX": "2012-05-01", "MPC": "2011-07-01",
          "AVGO": "2009-08-06", "COALINDIA.NS": "2010-11-04", "BAJAJFINSV.NS": "2008-05-26", "^INDIAVIX": "2008-03-03",
          "HYG": "2007-04-11", "UNG": "2007-04-18", "DBA": "2007-01-05", "DBC": "2007-01-05"}
# same-sector pairs that share a common trend (cointegrated): (A, B, hedge ratio)
PAIRS = [("KO", "PEP", 1.0), ("XOM", "CVX", 0.95), ("V", "MA", 1.05), ("HD", "LOW", 1.0), ("GS", "MS", 1.1),
         ("HDFCBANK.NS", "ICICIBANK.NS", 1.0), ("TCS.NS", "INFY.NS", 1.0), ("BPCL.NS", "HINDPETRO.NS", 1.1)]
# sector market betas
SECTOR_BETA = {"Technology": 1.25, "Communication": 1.05, "Consumer": 1.05, "Staples": 0.65, "Financials": 1.2,
               "Health Care": 0.8, "Industrials": 1.1, "Utilities": 0.55, "Materials": 1.1, "Real Estate": 0.9,
               "Energy": 1.0}
# oil sensitivity by role: (when crude rises, when crude falls)
OIL_BETA = {("US", "upstream"): (0.45, 0.45), ("US", "refiner"): (0.15, 0.20), ("US", "consumer"): (-0.40, -0.25),
            ("IN", "upstream"): (0.30, 0.40), ("IN", "downstream"): (-0.38, -0.12), ("IN", "gas"): (0.08, 0.08)}
POLICY_JUMPS = {"2022-07-01": {"ONGC.NS": -0.13, "OIL.NS": -0.15, "RELIANCE.NS": -0.07}}   # India's windfall tax


def _us_holidays(idx: pd.DatetimeIndex) -> np.ndarray:
    """Independence Day, Memorial Day (last Monday of May), Labor Day (first Monday
    of September) and Thanksgiving (fourth Thursday of November)."""
    m, d, wd = idx.month, idx.day, idx.weekday
    return (((m == 7) & (d == 4)) | ((m == 5) & (wd == 0) & (d >= 25)) | ((m == 9) & (wd == 0) & (d <= 7))
            | ((m == 11) & (wd == 3) & (d >= 22) & (d <= 28)))


def _in_holidays(idx: pd.DatetimeIndex) -> np.ndarray:
    """Republic Day, Independence Day and Gandhi Jayanti."""
    m, d = idx.month, idx.day
    return ((m == 1) & (d == 26)) | ((m == 8) & (d == 15)) | ((m == 10) & (d == 2))


HOLIDAYS = {"US": _us_holidays, "IN": _in_holidays}


class Simulator:
    name = "Simulated market"

    def __init__(self, seed: int = 17, end: str | date | None = None):
        today = pd.Timestamp.today().normalize()
        last = pd.Timestamp(end) if end is not None else (today - pd.offsets.BDay(1))
        days = pd.bdate_range(HISTORY_START, last)
        self.days = days[~(((days.month == 1) & (days.day == 1)) | ((days.month == 12) & (days.day == 25)))]
        self.n = len(self.days)
        self.seed = seed
        self._frames: dict[str, pd.DataFrame] | None = None

    # ------------------------------------------------------------- helpers
    def _rng(self, key: str) -> np.random.Generator:
        """A random generator per purpose - the same numbers on every run and PC."""
        return np.random.default_rng([self.seed, zlib.crc32(key.encode())])

    def _idx(self, d: str) -> int:
        if d == NOW:
            return self.n - 1
        return int(min(self.n - 1, self.days.searchsorted(pd.Timestamp(d))))

    def _vol_mult(self) -> np.ndarray:
        m = np.ones(self.n)
        for a, b, k in STRESS:
            m[(self.days >= a) & (self.days <= b)] = k
        # crises fade in and out rather than switch on and off
        return pd.Series(m).ewm(halflife=6).mean().to_numpy()

    def _bridge(self, knots: list[tuple[str, float]], vol: float, z: np.ndarray, log: bool = True) -> np.ndarray:
        """Path through the knots with random moves between them (a Brownian
        bridge: the random walk minus its own straight line between knots)."""
        pts = sorted({self._idx(d): v for d, v in knots if d == NOW or pd.Timestamp(d) <= self.days[-1]}.items())
        if pts[0][0] != 0:
            pts.insert(0, (0, pts[0][1]))
        if pts[-1][0] != self.n - 1:
            pts.append((self.n - 1, pts[-1][1]))
        xs = np.array([p[0] for p in pts])
        ys = np.array([math.log(p[1]) if log else p[1] for p in pts])
        base = np.interp(np.arange(self.n), xs, ys)
        walk = np.cumsum(z * vol)
        walk = np.r_[0.0, walk[1:]]
        bridge = walk - np.interp(np.arange(self.n), xs, walk[xs])
        return base + bridge

    def _pin(self, close: np.ndarray, knots: list[tuple[str, float]]) -> np.ndarray:
        """Bend a simulated path so it passes through the knots, keeping its own day-to-day
        wiggles: the log-gap to each knot is interpolated linearly between knots."""
        pts = sorted({self._idx(d): v for d, v in knots if d == NOW or pd.Timestamp(d) <= self.days[-1]}.items())
        xs = np.array([p[0] for p in pts])
        gap = np.log([p[1] for p in pts]) - np.log(close[xs])
        return close * np.exp(np.interp(np.arange(self.n), xs, gap))

    # --------------------------------------------------------------- build
    def _build(self) -> dict[str, pd.DataFrame]:
        n, days = self.n, self.days
        vm = self._vol_mult()
        rng = self._rng("factors")
        z_us = rng.standard_normal(n)
        z_glob = 0.6 * z_us + 0.8 * rng.standard_normal(n)
        sd = 1 / math.sqrt(252)
        closes: dict[str, np.ndarray] = {}

        def corr_z(base: np.ndarray, rho: float) -> np.ndarray:
            return rho * base + math.sqrt(1 - rho * rho) * rng.standard_normal(n)

        # equity indices
        closes["^GSPC"] = np.exp(self._bridge(KNOTS["^GSPC"], 0.14 * sd, z_us * vm))
        closes["^NDX"] = np.exp(self._bridge(KNOTS["^NDX"], 0.17 * sd, corr_z(z_us, 0.92) * vm))
        z_in = corr_z(z_us, 0.45)
        closes["^NSEI"] = np.exp(self._bridge(KNOTS["^NSEI"], 0.16 * sd, z_in * vm))
        closes["^BSESN"] = closes["^NSEI"] * 3.27 * np.exp(np.cumsum(rng.normal(0, 0.0012, n)) * 0.2)
        for sym in ("^N225", "^FTSE", "^GDAXI", "^HSI"):
            closes[sym] = np.exp(self._bridge(KNOTS[sym], 0.16 * sd, corr_z(z_glob, 0.7) * vm))
        # commodities
        z_oil = corr_z(z_glob, 0.25)
        closes["BZ=F"] = np.exp(self._bridge(KNOTS["BZ=F"], 0.30 * sd, z_oil * np.sqrt(vm)))
        closes["CL=F"] = closes["BZ=F"] * np.exp(-0.06 + self._bridge([("2007-01-02", 0.0), (NOW, 0.0)], 0.02 * sd,
                                                                       rng.standard_normal(n), log=False))
        closes["NG=F"] = np.exp(self._bridge(KNOTS["NG=F"], 0.45 * sd, corr_z(z_oil, 0.3) * np.sqrt(vm)))
        z_gold = corr_z(z_glob, -0.1)
        closes["GC=F"] = np.exp(self._bridge(KNOTS["GC=F"], 0.15 * sd, z_gold))
        silver = np.exp(self._bridge(KNOTS["SI=F"], 0.26 * sd, corr_z(z_gold, 0.8)))
        closes["HG=F"] = np.exp(self._bridge(KNOTS["HG=F"], 0.22 * sd, corr_z(z_glob, 0.5) * np.sqrt(vm)))
        agri = np.exp(self._bridge(KNOTS["AGRI"], 0.15 * sd, rng.standard_normal(n)))
        # currencies
        closes["INR=X"] = np.exp(self._bridge(KNOTS["INR=X"], 0.05 * sd, corr_z(z_in, -0.35) * np.sqrt(vm)))
        for sym in ("EURUSD=X", "JPY=X", "GBPUSD=X", "AUDUSD=X"):
            rho = {"EURUSD=X": 0.1, "JPY=X": -0.2, "GBPUSD=X": 0.15, "AUDUSD=X": 0.45}[sym]
            closes[sym] = np.exp(self._bridge(KNOTS[sym], 0.08 * sd, corr_z(z_glob, rho)))
        closes["DX-Y.NYB"] = 50.14348 * (closes["EURUSD=X"] ** -0.576 * closes["JPY=X"] ** 0.136
                                         * closes["GBPUSD=X"] ** -0.119) * 1.0
        closes["DX-Y.NYB"] *= 83.7 / closes["DX-Y.NYB"][0]
        # rates (percent) and bond ETFs
        tnx = np.maximum(0.3, self._bridge(YIELD_KNOTS["^TNX"], 0.06, corr_z(z_us, 0.3), log=False))
        irx = np.maximum(0.0, self._bridge(YIELD_KNOTS["^IRX"], 0.02, rng.standard_normal(n), log=False))
        closes["^TNX"], closes["^IRX"] = tnx, irx
        dy = np.r_[0.0, np.diff(tnx)] / 100
        carry = tnx / 100 / 252

        def from_returns(r: np.ndarray, start: float) -> np.ndarray:
            return start * np.exp(np.cumsum(r))

        closes["TLT"] = from_returns(-17 * dy + carry + rng.normal(0, 0.002, n), 89)
        closes["IEF"] = from_returns(-7.5 * dy + carry + rng.normal(0, 0.0012, n), 82)
        r_us = np.r_[0.0, np.diff(np.log(closes["^GSPC"]))]
        r_in = np.r_[0.0, np.diff(np.log(closes["^NSEI"]))]
        r_oil = np.r_[0.0, np.diff(np.log(closes["BZ=F"]))]
        r_inr = np.r_[0.0, np.diff(np.log(closes["INR=X"]))]
        closes["HYG"] = from_returns(0.35 * r_us - 4 * dy + 0.05 / 252 + rng.normal(0, 0.002, n), 100)
        # ETFs on commodities (roll costs drag futures-based ETFs)
        closes["GLD"] = closes["GC=F"] * 0.0995 * np.exp(-0.004 * np.arange(n) / 252)
        closes["SLV"] = silver * 0.95 * np.exp(-0.005 * np.arange(n) / 252)
        closes["USO"] = from_returns(r_oil - 0.06 / 252, 52)
        closes["UNG"] = from_returns(np.r_[0.0, np.diff(np.log(closes["NG=F"]))] - 0.15 / 252, 700)
        closes["DBA"] = agri
        closes["DBC"] = from_returns(0.55 * r_oil + 0.15 * np.r_[0.0, np.diff(np.log(closes["NG=F"]))]
                                     + 0.15 * np.r_[0.0, np.diff(np.log(closes["GC=F"]))]
                                     + 0.15 * np.r_[0.0, np.diff(np.log(closes["HG=F"]))] - 0.02 / 252, 25)
        # volatility indices: recent realised volatility + a premium (+ noise)
        for vix, r, prem in (("^VIX", r_us, 1.12), ("^INDIAVIX", r_in, 1.08)):
            realised = pd.Series(r).rolling(21, min_periods=5).std().bfill().to_numpy() * math.sqrt(252) * 100
            noise = pd.Series(rng.normal(0, 1, n)).ewm(halflife=10).mean().to_numpy()
            closes[vix] = np.maximum(9.0, realised * prem + 2.0 + 2.0 * noise)

        # stocks
        for market, mkt_r in (("US", r_us), ("IN", r_in)):
            sectors = sorted({i.sector for i in U.stocks(market)})
            sec_r = {s: corr_z(np.zeros(n), 0.0) * 0.10 * sd * np.sqrt(vm) for s in sectors}
            for inst in U.stocks(market):
                closes[inst.symbol] = self._stock(inst, mkt_r, sec_r[inst.sector], r_oil, r_inr, vm)
        for inst in U.TRADE_ONLY:
            mkt_r = r_in if inst.market == "IN" else r_us
            closes[inst.symbol] = self._stock(inst, mkt_r, np.zeros(n), r_oil, r_inr, vm)
        for sym, knots in PINS.items():
            if sym in closes:
                closes[sym] = self._pin(closes[sym], knots)
        for a, b, h in PAIRS:                       # B = A's trend x hedge ratio + a mean-reverting gap
            r = self._rng("pair" + a + b)
            spread = np.zeros(n)
            phi = math.exp(-math.log(2) / 12)       # half-life ~12 trading days
            eps = r.normal(0, 0.04 * math.sqrt(1 - phi * phi), n)
            for t in range(1, n):
                spread[t] = phi * spread[t - 1] + eps[t]
            log_b = math.log(closes[b][0]) + h * (np.log(closes[a]) - math.log(closes[a][0])) + spread - spread[0]
            closes[b] = np.exp(log_b)
        for d, jumps in POLICY_JUMPS.items():
            t = self._idx(d)
            for sym, j in jumps.items():
                if sym in closes and pd.Timestamp(d) <= days[-1]:
                    closes[sym][t:] *= 1 + j

        frames = {}
        for sym, c in closes.items():
            frames[sym] = self._bars(sym, np.asarray(c, dtype=float))
        return frames

    def _stock(self, inst: U.Instrument, mkt_r, sec_r, r_oil, r_inr, vm) -> np.ndarray:
        rng = self._rng("stock" + inst.symbol)
        n = self.n
        beta = SECTOR_BETA.get(inst.sector, 1.0) * rng.uniform(0.8, 1.2)
        up, down = OIL_BETA.get((inst.market, inst.segment), (0.25, 0.25) if inst.sector == "Energy" else (-0.03, -0.03))
        # average sensitivity + an asymmetric part (bigger reaction to rises than falls, or the reverse),
        # centred so the asymmetry doesn't add a drift of its own
        oil = 0.5 * (up + down) * r_oil + 0.5 * (up - down) * (np.abs(r_oil) - np.abs(r_oil).mean())
        fx = 0.4 * r_inr if (inst.market == "IN" and inst.sector == "Technology") else 0.0
        # slowly drifting company trend (annual drift, mean-reverting with ~1-year half-life) -> weak momentum
        k = math.log(2) / 250
        mu = np.empty(n)
        mu[0] = rng.normal(0.06, 0.12)
        shocks = rng.normal(0, 0.15 * math.sqrt(2 * k), n)
        for t in range(1, n):
            mu[t] = mu[t - 1] + k * (0.07 - mu[t - 1]) + shocks[t]
        idio = rng.normal(0, rng.uniform(0.16, 0.32) / math.sqrt(252), n) * np.sqrt(vm)
        r = (mu - 0.5 * 0.04) / 252 + beta * mkt_r + sec_r + oil + fx + idio
        r[0] = 0.0
        start = float(np.exp(rng.uniform(math.log(20), math.log(250 if inst.market == "US" else 2500))))
        return start * np.exp(np.cumsum(r))

    def _bars(self, sym: str, close: np.ndarray) -> pd.DataFrame:
        rng = self._rng("bars" + sym)
        n = self.n
        r = np.r_[0.0, np.diff(np.log(np.maximum(close, 1e-6)))]
        sd = max(1e-4, float(np.std(r)))
        open_ = np.r_[close[0], close[:-1]] * np.exp(rng.normal(0, sd * 0.3, n))
        hi = np.maximum(open_, close) * np.exp(np.abs(rng.normal(0, sd * 0.45, n)))
        lo = np.minimum(open_, close) * np.exp(-np.abs(rng.normal(0, sd * 0.45, n)))
        inst = U.BY_SYMBOL.get(sym)
        vol = (rng.lognormal(math.log(5e6), 0.35, n) if inst is not None and inst.kind in ("stock", "etf")
               else np.zeros(n))
        df = pd.DataFrame({"open": open_, "high": hi, "low": lo, "close": close, "adj_close": close, "volume": vol},
                          index=self.days)
        if U.BY_SYMBOL.get(sym) and U.BY_SYMBOL[sym].kind in ("rate", "vol"):
            for col in ("open", "high", "low"):
                df[col] = close
        if sym in LISTED:
            df = df[df.index >= LISTED[sym]]
        # each exchange's own holidays (a few fixed ones), so markets don't share one calendar -
        # just like real data, where the NSE trades on US holidays and the reverse
        mkt = inst.market if inst is not None else "GLOBAL"
        if mkt in HOLIDAYS:
            df = df[~HOLIDAYS[mkt](df.index)]
        df.index.name = "date"
        return df

    # ----------------------------------------------------------------- API
    def history(self, symbols: list[str], start: str, progress=None) -> dict[str, pd.DataFrame]:
        if self._frames is None:
            self._frames = self._build()
        out = {}
        for i, s in enumerate(symbols):
            if s in self._frames:
                df = self._frames[s]
                out[s] = df[df.index >= pd.Timestamp(start)]
            if progress and (i % 20 == 0 or i == len(symbols) - 1):
                progress(i + 1, len(symbols))
        return out
