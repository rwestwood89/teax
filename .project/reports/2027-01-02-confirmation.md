# Confirm several service and price targets on the same draws

A study can now decide whether a fixed design meets a target success rate on a new random sample. [Declare the family](../../docs/evaluation-and-study.md#confirm-success-rates-on-fresh-draws) before sampling. Inspect the pass counts that support or contradict each claim. After evaluation, supply one Boolean for every draw under every claim. Keep each failed draw in the denominator.

## Decision

Use exact two-sided binomial intervals and divide the total probability of missing an interval across the claims and their two tails. The union bound permits dependence between claims. In particular, the same weather and equipment draw can test multiple offers. The draws themselves must be independent and follow the same distribution. The output includes the plan and outcome identifiers. The caller preserves the original plan, input settings and sample evidence. The API cannot establish that a caller fixed a design before sampling.

SciPy is an optional package extra. Planning needs only the standard library. The interval calculation uses the inverse beta functions, including the complementary inverse to avoid subtracting a small tail from one. For a decision extremely close to a rational target, evaluate the finite binomial sum with integer arithmetic. Equality supports the lower endpoint and leaves the upper endpoint unresolved.

## Checks

Replayed all 12 decisions from dc3's 9,216-draw confirmation. Both endpoints, the counts and decisions matched for every test. Cross-checked the pass count boundaries with binomial tail quantiles at 4,096, 9,216 and 12,288 samples for two success rates and two family sizes. The new dc3 plan fixes 24 tests over 12,288 samples. With family risk 1/20, a target of 999/1,000 needs 12,286 passes for support and at most 12,263 for a shortfall. A target of 922/1,024 needs 11,166 passes for support and at most 10,960 for a shortfall.

Tests cover complete counts in small samples, endpoints by direct summation, exact ties, duplicate keys, omitted checks, altered inputs, input order and changes in which draws passed. The documentation example is executable.
