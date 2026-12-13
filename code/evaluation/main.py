#!/usr/bin/env python3
"""Deterministic submission-contract and evidence audit for the December challenge."""
import csv
import json
import math
import sqlite3
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "dataset"
EXPECTED_HEADER = [
    "case_id", "allocations_json", "unallocated_budget_usd",
    "decision_metrics_json", "creative_recommendations_json",
    "comparisons_json", "evidence_refs_json", "rationale"
]
JSON_COLUMNS = [
    "allocations_json", "decision_metrics_json",
    "creative_recommendations_json", "comparisons_json",
    "evidence_refs_json"
]

def rows(db, table):
    con = sqlite3.connect(DATA / db)
    con.row_factory = sqlite3.Row
    result = [dict(x) for x in con.execute("SELECT * FROM " + table)]
    con.close()
    return result

def as_date(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except Exception:
        return None

def parse_array(value, label, errors):
    try:
        parsed = json.loads(value)
        if not isinstance(parsed, list):
            errors.append(label + " must be a JSON array")
            return []
        if any(not isinstance(x, dict) for x in parsed):
            errors.append(label + " must contain only objects")
        return parsed
    except Exception as exc:
        errors.append(label + " is invalid JSON: " + str(exc))
        return []

def main():
    output_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "output.csv"
    request_path = Path(sys.argv[2]) if len(sys.argv) > 2 else DATA / "marketing_requests.csv"
    with request_path.open(newline="", encoding="utf-8") as f:
        requests = {r["case_id"]: r for r in csv.DictReader(f)}
    with output_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames
        output_rows = list(reader)

    ads = {x["ad_id"]: x for x in rows("ads.sqlite", "ads")}
    scopes = rows("case_scopes.sqlite", "case_scopes")
    scopes_by_case = defaultdict(dict)
    for s in scopes:
        scopes_by_case[s["case_id"]][s["scope_id"]] = s
    limits = rows("ad_limits.sqlite", "ad_limits")
    limits_by_key = defaultdict(list)
    for x in limits:
        limits_by_key[(x["scope_id"], x["ad_id"])].append(x)

    output_by_case = {}
    for r in output_rows:
        output_by_case.setdefault(r.get("case_id"), []).append(r)

    verdicts = []
    if header != EXPECTED_HEADER:
        global_header_error = "Header does not match the exact output contract."
    else:
        global_header_error = None
    if len(output_rows) != len(requests):
        global_count_error = "Expected {} rows; found {}.".format(len(requests), len(output_rows))
    else:
        global_count_error = None

    for case_id, req in requests.items():
        errors = []
        matches = output_by_case.get(case_id, [])
        if global_header_error:
            errors.append(global_header_error)
        if global_count_error:
            errors.append(global_count_error)
        if len(matches) != 1:
            errors.append("Expected exactly one output row for this case; found {}.".format(len(matches)))
            verdicts.append((case_id, "REVIEW", "; ".join(errors) or "Missing/duplicate row"))
            continue
        r = matches[0]
        if r.get("rationale", "").strip() == "":
            errors.append("Rationale is empty.")
        parsed = {name: parse_array(r.get(name, ""), name, errors) for name in JSON_COLUMNS}
        allocations = parsed["allocations_json"]
        metrics = parsed["decision_metrics_json"]
        comparisons = parsed["comparisons_json"]
        evidence = parsed["evidence_refs_json"]

        try:
            budget = float(req["budget_usd"])
            unallocated = float(r["unallocated_budget_usd"])
        except Exception:
            budget = 0.0
            unallocated = -1.0
            errors.append("Budget or unallocated amount is not numeric.")

        allocated_total = 0.0
        by_scope = defaultdict(float)
        by_ad_scope = defaultdict(float)
        metric_index = {
            (m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id")): m
            for m in metrics
        }
        asof = as_date(req.get("as_of"))
        case_scopes = scopes_by_case.get(case_id, {})

        for a in allocations:
            ad_id = a.get("ad_variant_id")
            scope_id = (a.get("scope") or {}).get("scope_id")
            try:
                amount = float(a.get("allocation_usd"))
            except Exception:
                errors.append("Allocation amount is not numeric.")
                continue
            allocated_total += amount
            by_scope[scope_id] += amount
            by_ad_scope[(scope_id, ad_id)] += amount
            if amount <= 0:
                errors.append("Allocation amount must be positive.")
            ad = ads.get(ad_id)
            if not ad:
                errors.append("Unknown ad variant {}.".format(ad_id))
            elif ad.get("ad_source") != "campaign":
                errors.append("Peer ad {} cannot receive campaign budget.".format(ad_id))
            elif ad.get("campaign_id") != req.get("campaign_id"):
                errors.append("Ad {} belongs to a different campaign.".format(ad_id))
            scope = case_scopes.get(scope_id)
            if not scope:
                errors.append("Scope {} is not attached to this case.".format(scope_id))
            elif int(scope.get("eligible") or 0) != 1:
                errors.append("Scope {} is not eligible.".format(scope_id))
            m = metric_index.get((ad_id, scope_id))
            if not m:
                errors.append("No decision metric exists for funded ad/scope {} / {}.".format(ad_id, scope_id))
            else:
                primary = m.get("primary") or {}
                secondary = m.get("secondary") or {}
                if primary.get("status") not in ("confirmed", "projected"):
                    errors.append("Funded ad {} has no confirmed/projected primary evidence.".format(ad_id))
                if secondary.get("meets_limit") is not True:
                    errors.append("Funded ad {} does not have a confirmed/projected secondary pass.".format(ad_id))
                cc = m.get("creative_compliance") or {}
                if cc.get("status") == "not_met":
                    errors.append("Funded ad {} fails its signed creative requirement.".format(ad_id))
            if scope and scope.get("max_spend_usd") not in (None, ""):
                if by_scope[scope_id] > float(scope["max_spend_usd"]) + 0.02:
                    errors.append("Allocations exceed scope cap for {}.".format(scope_id))

        if allocated_total + unallocated < budget - 0.02 or allocated_total + unallocated > budget + 0.02:
            errors.append("Allocated plus unallocated budget does not reconcile to the request budget.")
        if unallocated < -0.02:
            errors.append("Unallocated budget is negative.")

        for (scope_id, ad_id), amount in by_ad_scope.items():
            eligible_limits = []
            for z in limits_by_key.get((scope_id, ad_id), []):
                eff = as_date(z.get("effective_on"))
                rep = as_date(z.get("reported_on"))
                if asof and eff and eff <= asof and (not rep or rep <= asof):
                    eligible_limits.append(z)
            eligible_limits.sort(key=lambda z: (as_date(z.get("effective_on")) or date.min,
                                                 as_date(z.get("reported_on")) or date.min), reverse=True)
            if eligible_limits and eligible_limits[0].get("max_spend_usd") not in (None, ""):
                cap = float(eligible_limits[0]["max_spend_usd"])
                if amount > cap + 0.02:
                    errors.append("Allocation exceeds current ad-specific cap for {} / {}.".format(ad_id, scope_id))

        if not evidence:
            errors.append("Evidence references are empty.")
        for comp in comparisons:
            if comp.get("status") in ("analyzed", "proposed") and not comp.get("finding") and not comp.get("decision_rule"):
                errors.append("Comparison {} lacks a finding or decision rule.".format(comp.get("comparison_id")))
            if comp.get("status") == "proposed":
                quote_exists = False
                for scope_id in case_scopes:
                    for z in limits_by_key.values():
                        for limit in z:
                            if limit.get("scope_id") == scope_id:
                                reason = str(limit.get("reason") or "").lower()
                                if "per arm" in reason or "costs" in reason:
                                    eff = as_date(limit.get("effective_on"))
                                    rep = as_date(limit.get("reported_on"))
                                    if not asof or (eff and eff <= asof and (not rep or rep <= asof)):
                                        quote_exists = True
                if quote_exists:
                    required_fields = ["estimated_cost_usd", "available_for_test_usd", "fits_budget", "fits_deadline", "fits_inventory", "result_date"]
                    missing = [x for x in required_fields if x not in comp]
                    if missing:
                        errors.append("Quoted proposed test is missing feasibility fields: " + ", ".join(missing))

        if not allocations and abs(unallocated - budget) > 0.02:
            errors.append("No allocations were made but the full budget was not preserved.")

        if errors:
            verdicts.append((case_id, "REVIEW", "; ".join(dict.fromkeys(errors))))
        else:
            if allocations:
                reason = "Budget reconciles; funded ads are campaign ads in eligible scopes; caps and selected primary/secondary evidence pass; evidence refs are present."
            else:
                reason = "No placement was funded; full budget is preserved and the decision is documented with evidence."
            verdicts.append((case_id, "PASS", reason))

    pass_count = sum(1 for _, v, _ in verdicts if v == "PASS")
    review_count = len(verdicts) - pass_count
    report = [
        "# Full-run evaluation",
        "",
        "This is an internal deterministic contract/evidence audit, not an official HackerRank score.",
        "",
        "- Requests: {}".format(len(requests)),
        "- Output rows: {}".format(len(output_rows)),
        "- PASS: {}".format(pass_count),
        "- REVIEW: {}".format(review_count),
        "- Header exact: {}".format(header == EXPECTED_HEADER),
        "- Case coverage exact: {}".format(set(output_by_case) == set(requests)),
        "",
        "| case_id | verdict | reason / checks |",
        "|---|---|---|"
    ]
    for case_id, verdict, reason in verdicts:
        report.append("| {} | {} | {} |".format(case_id, verdict, reason.replace("|", "/")))
    evaluation_path = Path(__file__).resolve().parent / "evaluation.md"
    evaluation_path.write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")
    print("ROWS={} PASS={} REVIEW={}".format(len(output_rows), pass_count, review_count))
    print("EVALUATION={}".format(evaluation_path))
    if header != EXPECTED_HEADER or len(output_rows) != len(requests) or set(output_by_case) != set(requests):
        raise SystemExit(2)
    if review_count:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
