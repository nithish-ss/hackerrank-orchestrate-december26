# Decision policy

This submission uses a deterministic evidence-and-constraint agent rather than an external language-model API. No model provider, model key, or paid API is required.

For each scored request:

- Use only evidence available on or before as_of.
- Prefer the latest report snapshot per delivery/event or delivery/secondary metric; never sum superseded snapshots.
- Separate confirmed, pending, partial-window, unavailable, zero, and projected values.
- Fund only campaign ads in eligible scopes with positive capacity, settled primary evidence, and a secondary result that passes the request's exact operator and limit.
- Enforce scope and ad-specific caps, including shared scope capacity across creative variants.
- Respect signed booking quotes and indivisible blocks; do not prorate fixed reservations.
- Evaluate combined booking options using combined spend, outcome projection, and account/market guardrails.
- Apply signed creative/trafficking requirements to the actual asset and the video segments recorded as served.
- Use completed A/B tests only for the elements they actually varied; report both arms and held-fixed factors.
- Propose a one-variable follow-up test only when useful. If a signed quote exists, calculate its complete cost, sample feasibility, delivery time, review time, and readout date against remaining budget and deadline.
- Include source references and a concise rationale. Leave unsupported budget unallocated.
