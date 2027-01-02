# Compare the same draws before interpreting a change

The dc3 solar field comparison prices only plants that meet their operating
limits. Moving from 24 to 27 solar blocks raises the overall median for
the Energy Dome mix, yet lowers its price in 461 of 493 comparable cases.
Expanding the set of priced cases changes the question a median answers.

Keep both marginal distributions and report differences on matched draws.
Count success transitions independently so failures stay visible. Use exact
input identity within one executable for stored study cases. Refuse duplicates
because row order cannot resolve a repeated input after filtering or retry.
For an externally managed experiment the caller supplies common draw keys
and owns their validity. See the [Python examples](../../docs/evaluation-and-study.md#compare-two-designs-on-the-same-draws).

This change reads existing evidence. It leaves the sampling algorithm,
compatibility identities, database and CLI unchanged. The full repository
suite passed 622 tests on 2 January, including 16 paired tests covering
real store failures, order, independent studies, ambiguous matches,
nonfinite measurements and subtraction overflow.
