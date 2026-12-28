# The Ledger Room

**Live site:** https://khushu-cs.github.io/the-ledger-room/

The Ledger Room reads the SEC filings of 18 large US banks and lays out the numbers that matter, with a receipt for every figure. Click any number on the site and you see the filing it came from, the data label the bank used, and how the quarter was worked out.

This is stage one: the data. Next, three AI agents take over. A Reporter, an Analyst and an Editor will write a briefing every Monday, and the Editor will check every number against the filings before anything is published.

## What's tracked

Six numbers for each bank, every quarter since 2021:

| Number | What it tells you |
|---|---|
| Total deposits | Money customers keep at the bank |
| Total loans | Money the bank has lent out, before setting anything aside for bad loans |
| Net interest income | What the bank earns on loans and investments minus what it pays savers |
| Net income | Profit for the quarter |
| Provision for credit losses | Money set aside this quarter for loans expected to go bad |
| Allowance for credit losses | The total cushion held against bad loans |

The banks: JPMorgan Chase, Bank of America, Citigroup, Wells Fargo, Goldman Sachs, Morgan Stanley, U.S. Bancorp, PNC, Truist, Capital One, Charles Schwab, BNY, State Street, Citizens, Fifth Third, M&T, Huntington and KeyCorp.

Two more numbers, the CET1 capital ratio and uninsured deposits, live in the filing text rather than the structured data. They come in a later stage.

## How it works

1. **Fetch.** `ledger/sec.py` downloads each bank's data from the SEC's free EDGAR service. It declares a contact in every request and stays at half the SEC's limit of 10 requests a second, as the SEC asks. Every download is cached, so a run only fetches what's new.
2. **Read.** `ledger/facts.py` turns the SEC data into one list of reported numbers, each tied to the filing it came from.
3. **Shape.** `ledger/transform.py` builds one quarterly series per bank and number. Balances are read on the last day of each quarter. Income and provisions use the three-month figure when the filing tags one; otherwise the quarter is worked out from year-to-date totals (Q4 is the full year minus nine months), and the receipt shows both filings.
4. **Check.** `ledger/quality.py` runs the data checks with [Pandera](https://pandera.readthedocs.io/). A failed check stops the run. Warnings and notes are published on the site's data desk.
5. **Write.** `ledger/build.py` writes the site data and a DuckDB database.

### One label per bank

Banks don't all label the same idea the same way. Each number has a short list of acceptable labels, and each bank gets the one with the best coverage of the last eight quarters. A series never mixes labels that mean slightly different things, and the receipt names the label used. If a bank doesn't report a number in the standard data, the line is left blank rather than guessed. Wells Fargo, for example, reports loans and its allowance under its own labels, so those lines are blank for now.

### When the SEC's data service is behind

In December 2026 the SEC's data service had no 2026 numbers for Citigroup, even though Citi had filed three quarterly reports. The freshness check compares each bank's latest filing with the latest data available. When the data is behind, the Reporter reads the numbers straight from the filing's own XBRL file instead, and the site says so.

## What the checks found (December 2026)

- Citigroup: the SEC's structured data stopped at 2025; Q1 to Q3 2026 were read from Citi's own filings.
- Truist: total deposits are missing for Q1 to Q3 2025 and for 2026 in the standard data.
- Large jumps flagged for a human look: Capital One's allowance (+50% in Q2 2025), Fifth Third's loans (+44% in Q1 2026) and Goldman Sachs's allowance (−52% in Q4 2025).
- Restated numbers, such as several of Bank of America's 2024 and 2025 quarterly profits, are noted, and the receipt shows both the first and the revised figure.

## Run it yourself

```
pip install -r requirements.txt
python -m ledger.build --offline        # rebuild from the saved snapshot in data/snapshot/
LEDGER_CONTACT="Your Name you@example.com" python -m ledger.build   # live, from SEC EDGAR
pytest -q
```

Then serve the `docs/` folder with any local web server, for example `python -m http.server -d docs`.

The snapshot in `data/snapshot/` was taken on December 26, 2026, so the site can be rebuilt and tested without downloading anything.

## Not investment advice

The Ledger Room reports what banks filed with the SEC. It doesn't recommend buying or selling anything.

Built by [Khushi Patel](https://khushu-cs.github.io/). Data from SEC EDGAR, which is public and free to use.
