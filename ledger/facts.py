"""Turn SEC data into one simple list of fact records.

A fact record is one reported number: which bank, which tag, which period, the value, and the filing it
came from. Records come from two places:

1. The SEC's companyfacts API, the normal source.
2. A filing's own XBRL file, used as a fallback when the API is behind (it happens: in December 2026 the
   API had no 2026 data for Citigroup even though Citi had filed three 10-Qs).
"""
import xml.etree.ElementTree as ET

FORMS = {"10-Q", "10-K", "10-Q/A", "10-K/A"}
SINCE = "2019-01-01"


def record(ticker, tag, start, end, val, accn, form, filed, source, first_val=None, first_accn=None):
    return {
        "ticker": ticker, "tag": tag, "start": start or None, "end": end, "val": float(val),
        "accn": accn, "form": form, "filed": filed, "source": source,
        "first_val": float(first_val if first_val is not None else val),
        "first_accn": first_accn or accn,
    }


def from_companyfacts(ticker: str, cf: dict, tags) -> list[dict]:
    """Keep the latest value for each period (restatements win) but remember what was first reported."""
    gaap = cf.get("facts", {}).get("us-gaap", {})
    out = []
    for tag in tags:
        usd = gaap.get(tag, {}).get("units", {}).get("USD", [])
        periods = {}
        for f in usd:
            if f.get("form") not in FORMS or f["end"] < SINCE:
                continue
            key = (f.get("start"), f["end"])
            cur = periods.setdefault(key, {"first": f, "last": f})
            if f["filed"] < cur["first"]["filed"]:
                cur["first"] = f
            if f["filed"] > cur["last"]["filed"]:
                cur["last"] = f
        for (start, end), p in periods.items():
            last, first = p["last"], p["first"]
            out.append(record(ticker, tag, start, end, last["val"], last["accn"], last["form"], last["filed"],
                              "companyfacts", first["val"], first["accn"]))
    return out


def from_snapshot(ticker: str, snap: dict, accn_info: dict | None = None) -> list[dict]:
    """The development snapshot stores companyfacts in a compact form:
    [start, end, first_val, first_accn, form, filed, fy, fp, last_val, last_accn].
    The snapshot only kept the form and date of the FIRST filing, so for restated values the later
    filing's form and date are looked up in `accn_info` ({accn: (form, filed)}) and left empty if unknown."""
    out = []
    for tag, rows in snap.items():
        for start, end, fval, faccn, form, filed, _fy, _fp, lval, laccn in rows:
            if laccn != faccn:
                form, filed = (accn_info or {}).get(laccn, (None, None))
            out.append(record(ticker, tag, start, end, lval, laccn, form, filed, "companyfacts", fval, faccn))
    return out


def from_instance_xml(ticker: str, xml_bytes: bytes, accn: str, form: str, filed: str, tags) -> list[dict]:
    """Read facts straight from a filing's XBRL instance file (the *_htm.xml next to the filing).
    Only contexts with no dimensions are used, so values are company-wide totals."""
    root = ET.fromstring(xml_bytes)
    contexts = {}
    for ctx in root.iter():
        if not ctx.tag.endswith("}context"):
            continue
        if any(el.tag.endswith("}segment") for el in ctx.iter()):
            continue
        get = lambda name: next((el.text.strip() for el in ctx.iter() if el.tag.endswith("}" + name) and el.text), None)
        contexts[ctx.get("id")] = (get("startDate"), get("endDate") or get("instant"))
    wanted = set(tags)
    seen, out = set(), []
    for el in root:
        if not el.tag.startswith("{http://fasb.org/us-gaap/"):
            continue
        tag = el.tag.split("}")[1]
        period = contexts.get(el.get("contextRef"))
        if tag not in wanted or period is None or el.text is None:
            continue
        key = (tag, period)
        if key in seen:
            continue
        seen.add(key)
        out.append(record(ticker, tag, period[0], period[1], el.text.strip(), accn, form, filed, "filing"))
    return out


def from_filing_snapshot(ticker: str, snap: dict, filings: dict) -> list[dict]:
    """Development copy of facts read from filings: {accn: {fn, recs: [[tag, start, end, val, decimals]]}}.
    `filings` maps accession -> (form, filed) from the submissions data."""
    out = []
    for accn, v in snap.items():
        form, filed = filings[accn]
        for tag, start, end, val, _dec in v["recs"]:
            out.append(record(ticker, tag, start, end, val, accn, form, filed, "filing"))
    return out


def merge(primary: list[dict], fallback: list[dict]) -> list[dict]:
    """Add fallback facts for periods the primary source doesn't have yet."""
    have = {(r["ticker"], r["tag"], r["start"], r["end"]) for r in primary}
    return primary + [r for r in fallback if (r["ticker"], r["tag"], r["start"], r["end"]) not in have]
