"""Tests for the Reporter's data step. Run with:  pytest -q"""
import json
from pathlib import Path

import pytest

from ledger import facts, quality, transform
from ledger.metrics import ALL_TAGS
from ledger.sec import SecClient, filing_url

ROOT = Path(__file__).resolve().parents[1]


def rec(tag, start, end, val, accn="0000000001-26-000001", first=None, ticker="JPM"):
    return facts.record(ticker, tag, start, end, val, accn, "10-Q", "2026-01-01", "companyfacts", first)


# ---------- quarters from year-to-date figures ----------

def test_q4_is_full_year_minus_nine_months():
    recs = [
        rec("NetIncomeLoss", "2025-01-01", "2025-03-31", 10),
        rec("NetIncomeLoss", "2025-01-01", "2025-06-30", 25),
        rec("NetIncomeLoss", "2025-01-01", "2025-09-30", 45),
        rec("NetIncomeLoss", "2025-01-01", "2025-12-31", 70),
    ]
    s = transform.flow_series(recs)
    assert s["2025Q1"]["val"] == 10 and s["2025Q1"]["derived"] is None
    assert s["2025Q2"]["val"] == 15 and s["2025Q2"]["derived"] == "ytd"
    assert s["2025Q3"]["val"] == 20
    assert s["2025Q4"]["val"] == 25


def test_three_month_figure_wins_over_derivation():
    recs = [
        rec("NetIncomeLoss", "2025-01-01", "2025-06-30", 25),
        rec("NetIncomeLoss", "2025-01-01", "2025-09-30", 45),
        rec("NetIncomeLoss", "2025-07-01", "2025-09-30", 19),  # tagged directly; trust it
    ]
    assert transform.flow_series(recs)["2025Q3"]["val"] == 19


def test_balances_only_at_quarter_end():
    recs = [rec("Deposits", None, "2025-09-30", 100), rec("Deposits", None, "2025-10-15", 999)]
    s = transform.instant_series(recs)
    assert list(s) == ["2025Q3"]


# ---------- picking one tag per metric ----------

def test_one_tag_per_metric_best_coverage():
    recs = [rec("NetIncomeLoss", "2026-07-01", "2026-09-30", 5)]  # only one recent quarter
    for start, end in [("2025-10-01", "2025-12-31"), ("2026-01-01", "2026-03-31"),
                       ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")]:
        recs.append(rec("ProfitLoss", start, end, 6))
    data = transform.build(recs, "2026Q3")
    assert data["JPM"]["netincome"]["tag"] == "ProfitLoss"  # better coverage beats preference


def test_loans_derived_from_net_plus_allowance():
    recs = [
        rec("FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss", None, "2026-09-30", 98),
        rec("FinancingReceivableAllowanceForCreditLossExcludingAccruedInterest", None, "2026-09-30", 2),
    ]
    p = transform.build(recs, "2026Q3")["JPM"]["loans"]["points"][-1]
    assert p["val"] == 100 and p["derived"] == "sum"


def test_missing_metric_is_a_gap_not_a_guess():
    data = transform.build([rec("Deposits", None, "2026-09-30", 1)], "2026Q3")
    assert data["JPM"]["loans"]["tag"] is None and data["JPM"]["loans"]["points"] == []


def test_restatement_is_flagged_but_rounding_is_not():
    assert transform.instant_series([rec("Deposits", None, "2026-09-30", 100e9, first=98e9)])["2026Q3"]["restated"]
    assert not transform.instant_series([rec("Deposits", None, "2026-09-30", 100e9, first=100.1e9)])["2026Q3"]["restated"]


def test_no_percent_change_across_a_sign_flip():
    assert transform._change(-5, 10) is None
    assert transform._change(11, 10) == pytest.approx(0.1)


# ---------- reading a filing's own XBRL (the Citigroup fallback) ----------

INSTANCE = b"""<?xml version="1.0"?>
<xbrl xmlns="http://www.xbrl.org/2003/instance" xmlns:us-gaap="http://fasb.org/us-gaap/2026"
      xmlns:xbrldi="http://xbrl.org/2006/xbrldi">
  <context id="q3"><entity><identifier scheme="x">1</identifier></entity><period><startDate>2026-07-01</startDate><endDate>2026-09-30</endDate></period></context>
  <context id="i3"><entity><identifier scheme="x">1</identifier></entity><period><instant>2026-09-30</instant></period></context>
  <context id="seg"><entity><identifier scheme="x">1</identifier><segment><xbrldi:explicitMember dimension="a">b</xbrldi:explicitMember></segment></entity><period><instant>2026-09-30</instant></period></context>
  <us-gaap:Deposits contextRef="i3" unitRef="usd" decimals="-6">1505322000000</us-gaap:Deposits>
  <us-gaap:Deposits contextRef="seg" unitRef="usd" decimals="-6">7</us-gaap:Deposits>
  <us-gaap:NetIncomeLoss contextRef="q3" unitRef="usd" decimals="-6">5245000000</us-gaap:NetIncomeLoss>
  <us-gaap:SomethingElse contextRef="q3" unitRef="usd">1</us-gaap:SomethingElse>
</xbrl>"""


def test_instance_xml_keeps_company_totals_only():
    recs = facts.from_instance_xml("C", INSTANCE, "0000831001-26-000056", "10-Q", "2026-11-05", ALL_TAGS)
    got = {(r["tag"], r["start"], r["end"]): r["val"] for r in recs}
    assert got == {("Deposits", None, "2026-09-30"): 1505322000000.0,
                   ("NetIncomeLoss", "2026-07-01", "2026-09-30"): 5245000000.0}
    assert all(r["source"] == "filing" for r in recs)


def test_merge_only_fills_missing_periods():
    a = [rec("Deposits", None, "2025-12-31", 1)]
    b = [rec("Deposits", None, "2025-12-31", 2), rec("Deposits", None, "2026-03-31", 3)]
    assert [r["val"] for r in facts.merge(a, b)] == [1, 3]


# ---------- data quality checks ----------

def test_quality_flags_bad_values_as_fail():
    data = transform.build([rec("Deposits", None, "2026-09-30", -5)], "2026Q3")
    found = quality.run(data, {"JPM": "2026Q3"}, "2026Q3", {})
    assert any(f["level"] == "fail" and f["check"] == "sanity" for f in found)


def test_quality_flags_stale_data():
    data = transform.build([rec("Deposits", None, "2025-12-31", 5)], "2026Q3")
    found = quality.run(data, {"JPM": "2026Q3"}, "2026Q3", {})
    assert any(f["check"] == "freshness" for f in found)


# ---------- being polite to the SEC ----------

def test_client_requires_a_declared_contact(tmp_path, monkeypatch):
    monkeypatch.delenv("LEDGER_CONTACT", raising=False)
    with pytest.raises(ValueError):
        SecClient(tmp_path)
    c = SecClient(tmp_path, contact="The Ledger Room someone@example.com")
    assert c.session.headers["User-Agent"].endswith("someone@example.com")


def test_receipt_url():
    assert filing_url(831001, "0000831001-26-000056") == \
        "https://www.sec.gov/Archives/edgar/data/831001/000083100126000056/0000831001-26-000056-index.htm"


# ---------- the built data ----------

def test_built_site_data_is_complete():
    d = json.loads((ROOT / "docs" / "data" / "ledger.json").read_text())
    assert len(d["banks"]) == 18
    for b in d["banks"]:
        for v in b["metrics"].values():
            for p in v["points"]:
                assert len(p["accn"]) == 20 and (p.get("tag") or v["tag"])
