# Token accounting

Every edition prints one best-known total for the language-model tokens used to report, deliberate, edit, audit and produce it. The number is operational transparency, not a price.

## Preferred measurement

Each role records a separate usage part under `reports/token-usage-parts/`. Use provider or runtime telemetry when it is exposed. Record the provider's non-overlapping total as `total_tokens`; optional input, output, reasoning and cache figures are explanatory breakdowns and are not added again.

If telemetry is missing, a role may make a documented estimate and mark it `estimated`. Never turn an estimate into a falsely precise measured figure.

The managing editor runs:

```sh
python3 src/token_usage.py reconcile --edition <slug>
```

The reconciler sums role totals and labels the edition:

- `measured` when every contribution comes from telemetry;
- `mixed` when measured and estimated contributions coexist;
- `estimated` when no measured contribution is available.

If no role reports exist, the reconciler produces a visibly approximate fallback from the retained edition text, using four characters per token and a 2.5x allowance for prompts and deliberation that were not retained. This is intentionally conservative about its uncertainty, not a claim about hidden provider accounting.

## Printed and archived recorddoes

The paper prints a compact colophon such as `TOKEN USE 84.2K MEASURED` or `TOKEN USE ~84.2K MIXED`. The full `reports/token-usage.json` preserves the total, status, basis, coverage and caveat. Compact archives retain the reconciled report but may discard the role-level parts after their totals have been verified.

Reconcile again if the edition is materially regenerated. The final release must not carry a stale total from an earlier production attempt.
