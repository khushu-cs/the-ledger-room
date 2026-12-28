"""Turn fact records into one clean quarterly series per bank and metric.

Rules
- Balances (deposits, loans, allowance) are read on the last day of each quarter.
- Amounts for a period (income, provisions) come from the 3-month figure when the filing tags one.
  Otherwise the quarter is worked out from year-to-date figures, e.g. Q3 = nine months minus six months,
  and Q4 = the full year minus nine months. Those points are marked as derived and keep both sources.
- One tag per bank per metric, chosen by best coverage of the last eight quarters (ties go to the
  preferred tag), so a series never mixes tags with slightly different meanings.
"""
from collections import defaultdict
from datetime import date

from .metrics import METRICS

QUARTER_ENDS = {"03-31": 1, "06-30": 2, "09-30": 3, "12-31": 4}
FIRST_QUARTER = "2021Q1"


def quarter(end: str) -> str | None:
    q = QUARTER_ENDS.get(end[5:])
    return f"{end[:4]}Q{q}" if q else None


def days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def prev_quarter(q: str) -> str:
    y, n = int(q[:4]), int(q[5])
    return f"{y - 1}Q4" if n == 1 else f"{y}Q{n - 1}"


def recent_quarters(latest: str, n: int = 8) -> list[str]:
    out = [latest]
    while len(out) < n:
        out.append(prev_quarter(out[-1]))
    return out


def _restated(r):
    return abs(r["first_val"] - r["val"]) > max(1e6, 0.005 * abs(r["val"]))


def _point(r, **extra):
    p = {"q": quarter(r["end"]), "end": r["end"], "val": r["val"], "tag": r["tag"], "accn": r["accn"],
         "form": r["form"], "filed": r["filed"], "source": r["source"],
         "restated": _restated(r), "first_val": r["first_val"], "derived": None}
    p.update(extra)
    return p


def instant_series(recs):
    out = {}
    for r in recs:
        q = quarter(r["end"])
        if r["start"] is None and q:
            out[q] = _point(r)
    return out


def flow_series(recs):
    three, ytd = {}, {}
    for r in recs:
        q = quarter(r["end"])
        if not q or not r["start"]:
            continue
        d = days(r["start"], r["end"])
        if 80 <= d <= 100:
            three[q] = r
        elif r["start"][5:] == "01-01" and r["start"][:4] == r["end"][:4]:
            ytd[q] = r  # year to date: 6, 9 or 12 months
    out = {q: _point(r) for q, r in three.items()}
    for q, r in ytd.items():
        if q in out or q.endswith("Q1"):
            continue
        prev = ytd.get(prev_quarter(q)) or (three.get(prev_quarter(q)) if q.endswith("Q2") else None)
        if prev is None:
            continue
        val = r["val"] - prev["val"]
        first = r["first_val"] - prev["first_val"]
        # A derived quarter counts as restated only if the year-to-date figure itself was restated;
        # otherwise mixing an old and a new six-month figure would look like a restatement that never happened.
        restated = _restated(r)
        out[q] = _point({**r, "val": val, "first_val": first if restated else val}, derived="ytd",
                        parts=[r["accn"], prev["accn"]], restated=restated)
    return out


def series_for(recs, kind):
    return instant_series(recs) if kind == "instant" else flow_series(recs)


def build(records: list[dict], latest: str) -> dict:
    """Returns {ticker: {metric: {"tag", "note", "points": [...]}}}."""
    by = defaultdict(lambda: defaultdict(list))
    for r in records:
        by[r["ticker"]][r["tag"]].append(r)
    window = set(recent_quarters(latest))
    result = {}
    for ticker, tags in by.items():
        result[ticker] = {}
        for key in ("allowance", "deposits", "nii", "netincome", "provision", "loans"):  # allowance first: loans may need it
            m = METRICS[key]
            best = None
            for rank, tag in enumerate(m["tags"]):
                if tag not in tags:
                    continue
                s = series_for(tags[tag], m["kind"])
                cover = len(window & set(s))
                if cover and (best is None or cover > best[0]):
                    best = (cover, tag, s)
            if "derive" in m:
                base_tag, _, other = m["derive"]
                other_s = result[ticker].get(other, {}).get("_series", {})
                if base_tag in tags and other_s:
                    base = series_for(tags[base_tag], m["kind"])
                    s = {}
                    for q, p in base.items():
                        if q in other_s:
                            o = other_s[q]
                            s[q] = {**p, "val": p["val"] + o["val"], "first_val": p["first_val"] + o["first_val"],
                                    "tag": f"{base_tag} + allowance", "derived": "sum", "parts": [p["accn"], o["accn"]]}
                    cover = len(window & set(s))
                    if cover and (best is None or cover > best[0]):
                        best = (cover, f"{base_tag} + allowance", s)
            if best is None:
                result[ticker][key] = {"tag": None, "note": "not in the SEC's standardized data", "points": [], "_series": {}}
                continue
            _, tag, s = best
            pts = [s[q] for q in sorted(s) if q >= FIRST_QUARTER]
            for i, p in enumerate(pts):
                prev = s.get(prev_quarter(p["q"]))
                yago = s.get(f"{int(p['q'][:4]) - 1}{p['q'][4:]}")
                p["qoq"] = _change(p["val"], prev["val"]) if prev else None
                p["yoy"] = _change(p["val"], yago["val"]) if yago else None
            result[ticker][key] = {"tag": tag, "note": m.get("notes", {}).get(tag), "points": pts, "_series": s}
    for t in result.values():
        for v in t.values():
            v.pop("_series", None)
    return result


def _change(now, before):
    if before in (0, None) or now is None:
        return None
    if before < 0 or now < 0:
        return None  # a % change across a sign flip (e.g. a reserve release) means nothing
    return now / before - 1
