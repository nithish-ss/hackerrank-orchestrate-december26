# Full-run model and cost report

## Runtime provider usage

| Field | Full scored run |
|---|---:|
| External model provider | None |
| Runtime model | None |
| External model/API calls | 0 |
| Input tokens | 0 |
| Output tokens | 0 |
| Total tokens | 0 |
| Average tokens per scored request | 0 |
| Estimated API cost | USD 0.00 |
| Estimated API cost per request | USD 0.00 |

The submitted runtime uses deterministic Python 3.12 and SQLite. It does not call an external LLM or other metered model API, so no provider/model token telemetry exists for the scored run. The interactive ChatGPT development session helped inspect the data and author/debug the implementation, but it was not an API call made by the submitted runtime; ChatGPT platform token telemetry was unavailable and is not represented as API usage here.

## Reproduction

From the repository root, run python code/main.py followed by python code/evaluation/main.py output.csv dataset/marketing_requests.csv.

The evaluation report is generated at code/evaluation/evaluation.md. No API key, network access, or nondeterministic model response is required.
