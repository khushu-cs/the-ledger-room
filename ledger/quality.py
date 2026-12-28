"""The Reporter's data checks.

Every run checks the data before anything is built on it. Each check returns findings at one of
three levels:
- fail: something is wrong and nothing should be published from this data
- warn: worth a human look (a big jump, data that's behind)
- info: worth knowing (a gap that is explained, a number the bank restated)
"""
import pandas as pd
import pandera.pandas as pa

from .banks import BY_TICKER
from .metrics import METRICS, ORDER
from .transform import recent_quarters

SCHEMA = pa.DataFrameSchema(
    {
        "ticker": pa.Column(str, pa.Check.isin(list(BY_TICKER))),
        "metric": pa.Column(str, pa.Check.isin(ORDER)),
        "q": pa.Column(str, pa.Check.str_matches(r"^20\d\dQ[1-4]$")),
        "val": pa.Column(float, nullable=False),
        "accn": pa.Column(str, pa.Check.str_matches(r"^\d{10}-\d{2}-\d{6}$")),
        "filed": pa.Column(str, pa.Check.str_matches(r"^\d{4}-\d{2}-\d{2}$"), nullable=True),
    },
    unique=["ticker", "metric", "q"],
)


def flat(data: dict) -> pd.DataFrame:
    rows = [{"ticker": t, "metric": m, "q": p["q"], "val": p["val"], "accn": p["accn"], "filed": p["filed"]}
            for t, ms in data.items() for m, v in ms.items() for p in v["points"]]
    return pd.DataFrame(rows, columns=["ticker", "metric", "q", "val", "accn", "filed"])


def run(data: dict, latest_filed: dict, latest: str, filled_from_filings: dict) -> list[dict]:
    """latest_filed: {ticker: latest quarter covered by a 10-Q/10-K on EDGAR}
    filled_from_filings: {ticker: [quarters read straight from filings because the API was behind]}"""
    found = []

    def add(level, check, msg, ticker=None, metric=None):
        found.append({"level": level, "check": check, "ticker": ticker, "metric": metric, "message": msg})

    try:
        SCHEMA.validate(flat(data), lazy=True)
        add("info", "schema", "Every value has a bank, a metric, a quarter, a number and a filing ID, with no duplicates.")
    except pa.errors.SchemaErrors as e:
        for _, row in e.failure_cases.head(20).iterrows():
            add("fail", "schema", f"{row['column']}: {row['check']} failed for {row['failure_case']}")

    window = recent_quarters(latest)
    for t, ms in data.items():
        short = BY_TICKER[t]["short"]
        if t in filled_from_filings:
            qs = ", ".join(ql(q) for q in filled_from_filings[t])
            add("warn", "freshness", f"The SEC's structured data for {short} stops before its latest filings. "
                f"{qs} were read straight from {short}'s own filings instead.", t)
        for key in ORDER:
            v = ms.get(key)
            label = METRICS[key]["label"].lower()
            if not v or not v["points"]:
                add("info", "coverage", f"{short} doesn't report {label} in the SEC's standardized data, so it's left blank rather than guessed.", t, key)
                continue
            have = {p["q"] for p in v["points"]}
            last = max(have)
            if last < latest_filed.get(t, latest):
                add("warn", "freshness", f"{short}'s {label} stops at {ql(last)}, but it has filed through {ql(latest_filed.get(t, latest))}.", t, key)
            missing = [q for q in window if q not in have and q <= last]
            if missing:
                add("warn", "gaps", f"{short}'s {label} is missing {', '.join(ql(q) for q in sorted(missing))}.", t, key)
            for p in v["points"]:
                if p["restated"] and p["q"] in window:
                    add("info", "restated", f"{short} restated its {ql(p['q'])} {label}: first reported {fmt(p['first_val'])}, now {fmt(p['val'])}.", t, key)
                if METRICS[key]["kind"] == "instant" and p["val"] <= 0:
                    add("fail", "sanity", f"{short}'s {label} for {ql(p['q'])} is {fmt(p['val'])}, which can't be right.", t, key)
                if METRICS[key]["kind"] == "instant" and p["q"] in window and p["qoq"] is not None and abs(p["qoq"]) > 0.4:
                    add("warn", "jump", f"{short}'s {label} moved {p['qoq']:+.0%} in {ql(p['q'])}. Check for a merger or a change in how it's reported.", t, key)
        # allowance as a share of loans, checked on the latest quarter both exist
        loans = {p["q"]: p["val"] for p in ms.get("loans", {}).get("points", [])}
        both = [p for p in ms.get("allowance", {}).get("points", []) if p["q"] in loans and p["q"] in window]
        if both:
            p = both[-1]
            ratio = p["val"] / loans[p["q"]]
            if not 0.001 <= ratio <= 0.1:
                add("warn", "sanity", f"{short}'s allowance is {ratio:.2%} of loans in {ql(p['q'])}, outside the usual 0.1% to 10%. "
                    "That can be normal for loans backed by collateral, but it's worth a look.", t, "allowance")
    return found


def ql(q):
    return f"Q{q[5]} {q[:4]}"


def fmt(v):
    a = abs(v)
    s = f"${a / 1e12:.2f} trillion" if a >= 1e12 else f"${a / 1e9:.1f} billion" if a >= 1e9 else f"${a / 1e6:.0f} million"
    return ("-" if v < 0 else "") + s


def blocking(found):
    return [f for f in found if f["level"] == "fail"]
