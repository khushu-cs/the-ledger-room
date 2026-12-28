"""Stage 1 of the newsroom: the Reporter gathers the data, checks it and writes it out.

    python -m ledger.build            # live: fetch from SEC EDGAR (needs LEDGER_CONTACT)
    python -m ledger.build --offline  # rebuild from the saved snapshot in data/snapshot/
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd

from . import facts, quality, transform
from .banks import BANKS, BY_TICKER, cik10
from .metrics import ALL_TAGS, METRICS, ORDER, TEXT_METRICS
from .sec import SecClient

ROOT = Path(__file__).resolve().parents[1]
SNAP = ROOT / "data" / "snapshot"
SITE_DATA = ROOT / "docs" / "data"


def latest_report_quarters(sub_rows):
    """sub_rows: [[form, filed, reportDate, accn, primaryDoc, items, inline], ...] newest first."""
    return [r for r in sub_rows if r[0] in ("10-Q", "10-K")]


def gather_offline():
    cf = json.loads((SNAP / "companyfacts_snapshot.json").read_text())
    subs = json.loads((SNAP / "submissions_snapshot.json").read_text())
    records, filled = [], {}
    accn_info = {r[3]: (r[0], r[1]) for v in subs.values() for r in v["rows"]}
    for t, *_ in BANKS:
        records += facts.from_snapshot(t, cf[t], accn_info)
    for path in SNAP.glob("filing_xbrl_snapshot_*.json"):
        t = path.stem.rsplit("_", 1)[1]
        filings = {r[3]: (r[0], r[1]) for r in subs[t]["rows"]}
        fb = facts.from_filing_snapshot(t, json.loads(path.read_text()), filings)
        before = len(records)
        records = facts.merge(records, fb)
        if len(records) > before:
            filled[t] = sorted({transform.quarter(r["end"]) for r in records[before:] if transform.quarter(r["end"])})
    return records, subs, filled


def gather_live(cache: Path):
    sec = SecClient(cache)
    records, subs, filled = [], {}, {}
    for t, _short, _name, cik in BANKS:
        c10 = cik10(cik)
        recs = facts.from_companyfacts(t, sec.companyfacts(c10), ALL_TAGS)
        s = sec.submissions(c10)
        f = s["filings"]["recent"]
        rows = [[f["form"][i], f["filingDate"][i], f["reportDate"][i], f["accessionNumber"][i],
                 f["primaryDocument"][i], f["items"][i], f["isInlineXBRL"][i]]
                for i in range(len(f["form"])) if f["filingDate"][i] >= "2025-01-01"]
        subs[t] = {"name": s["name"], "rows": rows}
        # Freshness: is the API behind this bank's own filings? Then read those filings directly.
        have = max((r["end"] for r in recs if r["tag"] in ("Deposits", "InterestIncomeExpenseNet")), default="")
        behind = [r for r in latest_report_quarters(rows) if r[2] > have][:4]
        fb = []
        for form, filed, _rep, accn, *_ in behind:
            idx = sec.filing_index(cik, accn)
            inst = next((i["name"] for i in idx["directory"]["item"] if i["name"].endswith("_htm.xml")), None)
            if inst:
                fb += facts.from_instance_xml(t, sec.filing_file(cik, accn, inst), accn, form, filed, ALL_TAGS)
        before = len(recs)
        recs = facts.merge(recs, fb)
        if len(recs) > before:
            filled[t] = sorted({transform.quarter(r["end"]) for r in recs[before:] if transform.quarter(r["end"])})
        records += recs
    print(f"SEC requests made: {sec.requests_made}", file=sys.stderr)
    return records, subs, filled


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--cache", default=str(ROOT / ".cache" / "sec"))
    args = ap.parse_args(argv)

    records, subs, filled = gather_offline() if args.offline else gather_live(Path(args.cache))
    latest_filed = {}
    for t, v in subs.items():
        reps = latest_report_quarters(v["rows"])
        if reps:
            latest_filed[t] = transform.quarter(reps[0][2])
    latest = max(latest_filed.values())

    data = transform.build(records, latest)
    found = quality.run(data, latest_filed, latest, filled)
    quarterly_df = pd.DataFrame([{"ticker": t, "metric": m, **{k: p[k] for k in ("q", "end", "val", "tag", "accn", "form", "filed", "source", "restated", "derived", "qoq", "yoy")}}
                                 for t, ms in data.items() for m, v in ms.items() for p in v["points"]])

    # Keep the site file small: drop fields that are empty or that the page can rebuild
    # (receipt links are built in the browser from the bank's CIK and the accession number).
    for ms in data.values():
        for v in ms.values():
            for p in v["points"]:
                if not p["restated"]:
                    p.pop("first_val"); p.pop("restated")
                if p["derived"] is None:
                    p.pop("derived")
                if p["source"] == "companyfacts":
                    p.pop("source")
                for k in ("qoq", "yoy"):
                    if p[k] is not None:
                        p[k] = round(p[k], 5)
                if p.get("tag") == v["tag"]:
                    p.pop("tag")  # same as the series tag

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {
        "built": now,
        "mode": "offline snapshot" if args.offline else "live",
        "latest_quarter": latest,
        "metrics": {k: {"label": METRICS[k]["label"], "plain": METRICS[k]["plain"], "kind": METRICS[k]["kind"]} for k in ORDER},
        "coming_later": TEXT_METRICS,
        "banks": [{**BY_TICKER[t], "latest_filed": latest_filed.get(t),
                   "filings": [r[:4] for r in subs[t]["rows"][:12]],
                   "metrics": data.get(t, {})} for t, *_ in BANKS],
    }
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / "ledger.json").write_text(json.dumps(out, separators=(",", ":")))
    (SITE_DATA / "quality.json").write_text(json.dumps({"built": now, "checks": found}, indent=1))

    db = duckdb.connect(str(ROOT / "data" / "ledger.duckdb"))
    records_df = pd.DataFrame(records)
    quality_df = pd.DataFrame(found)
    db.register("records_df", records_df)
    db.register("quarterly_df", quarterly_df)
    db.register("quality_df", quality_df)
    db.execute("create or replace table facts as select * from records_df")
    db.execute("create or replace table quarterly as select * from quarterly_df")
    db.execute("create or replace table quality as select * from quality_df")
    db.close()

    fails = quality.blocking(found)
    counts = {lvl: sum(1 for f in found if f["level"] == lvl) for lvl in ("fail", "warn", "info")}
    print(f"Built {now}: {len(records)} facts, latest quarter {latest}, checks {counts}")
    if fails:
        for f in fails:
            print("FAIL:", f["message"], file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
