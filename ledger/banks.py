"""The 18 banks the newsroom covers. CIK numbers come from the SEC's company_tickers.json."""

BANKS = [
    # ticker, short name, full name, CIK
    ("JPM", "JPMorgan Chase", "JPMorgan Chase & Co.", 19617),
    ("BAC", "Bank of America", "Bank of America Corporation", 70858),
    ("C", "Citigroup", "Citigroup Inc.", 831001),
    ("WFC", "Wells Fargo", "Wells Fargo & Company", 72971),
    ("GS", "Goldman Sachs", "The Goldman Sachs Group, Inc.", 886982),
    ("MS", "Morgan Stanley", "Morgan Stanley", 895421),
    ("USB", "U.S. Bancorp", "U.S. Bancorp", 36104),
    ("PNC", "PNC", "The PNC Financial Services Group, Inc.", 713676),
    ("TFC", "Truist", "Truist Financial Corporation", 92230),
    ("COF", "Capital One", "Capital One Financial Corporation", 927628),
    ("SCHW", "Charles Schwab", "The Charles Schwab Corporation", 316709),
    ("BNY", "BNY", "The Bank of New York Mellon Corporation", 1390777),
    ("STT", "State Street", "State Street Corporation", 93751),
    ("CFG", "Citizens", "Citizens Financial Group, Inc.", 759944),
    ("FITB", "Fifth Third", "Fifth Third Bancorp", 35527),
    ("MTB", "M&T", "M&T Bank Corporation", 36270),
    ("HBAN", "Huntington", "Huntington Bancshares Incorporated", 49196),
    ("KEY", "KeyCorp", "KeyCorp", 91576),
]

BY_TICKER = {b[0]: {"ticker": b[0], "short": b[1], "name": b[2], "cik": b[3]} for b in BANKS}


def cik10(cik: int) -> str:
    return str(cik).zfill(10)
