# Campaign allocation agent

## Runtime

- Python 3.12 or newer.
- Standard library only; no pip packages and no external API key.
- Run from the repository root with the supplied dataset/ folder present.

Reproduce output.csv: python code/main.py

Run the internal evaluator: python code/evaluation/main.py output.csv dataset/marketing_requests.csv

The first command generates output.csv from the 500 scored requests. Do not edit the CSV manually; change the implementation and rerun it instead.

## Decision process

1. Read the campaign request and campaign brief. Treat as_of as a strict cutoff for delivery, outcome, secondary-metric, test, and ad-limit evidence.
2. Join campaign ads to delivery records through ad_id, and link outcome/secondary reports through delivery_id.
3. Select the latest report snapshot available by the cutoff for each delivery and metric. Do not add superseded cumulative snapshots together. A report whose settlement date is after the cutoff remains pending.
4. Exclude peer ads, ineligible scopes, zero-capacity placements, and creatives that fail a current signed placement/trafficking requirement.
5. Require a confirmed secondary-metric result that satisfies the request's operator and limit. Rank by the stated objective; use net contribution per dollar for efficiency-based net-value requests.
6. Respect both scope-level and ad-specific caps. Share the scope cap across variants rather than treating it as a separate budget for each ad.
7. Treat signed indivisible bookings as full-block choices. Project whole outcomes from historical outcomes per ad dollar and do not prorate a fixed booking.
8. For explicit bundled booking alternatives, evaluate the bundle as one combined option and check account-wide and per-market guardrails.
9. For completed A/B tests, aggregate all deliveries in each arm using the latest settled reports and report both primary and secondary results. Do not attribute an outcome to an element the test did not isolate.
10. When a signed test quote exists, calculate full two-arm cost, sample availability, delivery days, review days, and result date. Compare those with the remaining budget and requested readout date.
11. Cite campaign, scope, ad, delivery, report, test, limit, and served-video-segment evidence in evidence_refs_json.

## Creative review

Creative constraints are applied to the asset and, for video, the segments recorded as actually served in video_segment_metrics.sqlite. The implementation checks signed requirements for supplied campaign assets (for example, the opening problem shot, setup dialog, populated schedule, checkout/payment-method list, title card, language, product image, or PDF edition). A segment elsewhere in the source video does not satisfy a placement if that segment was not delivered.

## Comparisons and tests

Completed A/B comparisons are retrieved from ab_tests.sqlite; arm delivery IDs are grouped, metrics are aggregated, and changed/held-fixed fields are retained. A proposed test is a one-variable comparison with an explicit decision rule. Signed costs, inventory minimums, daily delivery capacity, review delay, and readout timing are included when source notes provide them.

## Evaluation

code/evaluation/main.py checks the exact CSV contract, 500-case coverage, JSON arrays, budget reconciliation, campaign-ad and eligible-scope membership, scope/ad caps, selected primary/secondary metrics, creative compliance, evidence references, and quoted-test feasibility fields. Its verdicts are an internal deterministic audit, not an official HackerRank score.

## Reproducibility and model usage

The submitted runtime is deterministic Python/SQLite and makes no external LLM/API calls. No API key is required. The same dataset and Python version should produce the same output. The usage report records zero runtime model calls and zero API token/cost usage. Interactive development assistance is not counted as an API call because no provider API was invoked and platform token telemetry is unavailable.
