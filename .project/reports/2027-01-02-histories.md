# Compare two designs over the same set of operating histories

[The API and example](../../docs/evaluation-and-study.md#compare-histories-inside-each-draw) take a pair of designs per sampled draw. The caller lists every expected draw and required history. A design must pass every history to pass the draw. Compare numerical outcomes within the same history before taking the extremes. This keeps a change in weather or shutdown timing from entering the reported difference between designs.

Tests cover missing histories on both sides, mismatched coverage, duplicate keys, failure transitions, missing values, nonfinite values, overflowing differences, ties and order invariance. All 25 new tests and all 713 repository tests passed. The documented example ran from the checkout.

For a separate check, I read the 512 verified dispatch blocks behind dc3’s original portfolio validation. For three pairs, I compared average annual diesel liters on 4,096 draws with 72 histories each. All 884,736 matched differences contributed. Each minimum, maximum, corresponding history and list of service failures agreed with direct NumPy calculations. The service test here means meeting demand under the original dispatch before enforcing annual fuel cutoffs.

For the two purchases with three storage units, service held throughout. Replacing a lithium unit with Energy Dome raised fuel use in every matched history. For the single lithium purchase, revising maintenance and recovery regained 37 service draws and lost one. On 2,577 draws the direction of the fuel change depended on history. Expanding the revised design’s solar field by three blocks reduced fuel use in every matched history.
