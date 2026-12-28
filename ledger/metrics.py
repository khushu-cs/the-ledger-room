"""The numbers the newsroom tracks, and the XBRL tags each one can come from.

Banks don't all use the same tag for the same idea, so every metric has a list of candidate tags in
order of preference. For each bank the pipeline picks ONE tag per metric (the one with the best recent
coverage), so a bank's history is never stitched together from tags that mean slightly different things.
The tag that was used is shown in every receipt.
"""

# kind: "instant" = a balance on the last day of the quarter; "flow" = an amount earned or spent during it
METRICS = {
    "deposits": {
        "label": "Total deposits",
        "plain": "Money customers keep at the bank, the bank's main source of funding.",
        "kind": "instant",
        "tags": ["Deposits"],
    },
    "loans": {
        "label": "Total loans",
        "plain": "Money the bank has lent out, before setting anything aside for bad loans.",
        "kind": "instant",
        "tags": [
            "FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss",
            "LoansAndLeasesReceivableNetOfDeferredIncome",
            "NotesReceivableGross",
        ],
        # Some banks only tag loans after the allowance. Loans before it = that figure + the allowance.
        "derive": ("FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss", "+", "allowance"),
    },
    "nii": {
        "label": "Net interest income",
        "plain": "What the bank earns on loans and investments minus what it pays savers and lenders.",
        "kind": "flow",
        "tags": ["InterestIncomeExpenseNet"],
    },
    "netincome": {
        "label": "Net income",
        "plain": "Profit for the quarter after all costs and taxes.",
        "kind": "flow",
        "tags": ["NetIncomeLoss", "ProfitLoss"],
        "notes": {"ProfitLoss": "includes the share owned by minority holders"},
    },
    "provision": {
        "label": "Provision for credit losses",
        "plain": "Money set aside this quarter for loans expected to go bad. Rising provisions signal worry.",
        "kind": "flow",
        "tags": [
            "ProvisionForLoanLeaseAndOtherLosses",
            "ProvisionForLoanLossesExpensed",
            "FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal",
        ],
        "notes": {"FinancingReceivableExcludingAccruedInterestCreditLossExpenseReversal": "loans only, excludes unfunded commitments"},
        "may_be_negative": True,  # a bank can release reserves, which shows as a negative provision
    },
    "allowance": {
        "label": "Allowance for credit losses",
        "plain": "The total cushion the bank holds against loans going bad.",
        "kind": "instant",
        "tags": [
            "FinancingReceivableAllowanceForCreditLossExcludingAccruedInterest",
            "FinancingReceivableAllowanceForCreditLosses",
        ],
    },
}

ORDER = ["deposits", "loans", "nii", "netincome", "provision", "allowance"]

# Numbers that live in filing text rather than the structured data. They come in a later stage.
TEXT_METRICS = {
    "cet1": "CET1 capital ratio",
    "uninsured": "Uninsured deposits",
}

ALL_TAGS = sorted({t for m in METRICS.values() for t in m["tags"]} | {m["derive"][0] for m in METRICS.values() if "derive" in m})
