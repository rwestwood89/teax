# Different offers covering the same draws

The [two-price calculation](../../docs/evaluation-and-study.md#compare-two-different-prices-on-the-same-draws) finds 27 ways to price two dc3 storage offers at the boundary for 3,688 shared draws out of 4,096. Both include lithium and Fourth Power. One adds another lithium battery, the other adds Energy Dome.

| Two lithium, USD/MWh | Energy Dome mix, USD/MWh | Shared draws |
|---:|---:|---:|
| 344.31 | 370.69 | 3,688 |
| 344.32 | 370.22 | 3,688 |
| 345.51 | 369.31 | 3,688 |
| 346.12 | 369.29 | 3,688 |

These are the first and last two pairs. Raising the first offer by one cent from its minimum lets the second fall by 47 cents while preserving the count. The membership can change. To preserve particular draws, pass their keys in `retain`. These are sample comparisons under the original guide assumptions, including zero inverter standby.

## Why the list is complete

Both offers must cover the retained draws. Raise every requirement below the corresponding retained maximum to that maximum. This leaves coverage unchanged for any feasible offer. Group the remaining draws by increasing left price. After each group, the right price must reach the requested rank among all draws now available. Keep the smallest values in a heap. Counts at the boundary include ties outside the heap.

No intermediate left price changes the set of available draws. Discard any later pair whose right price equals an earlier one. This leaves every minimal pair in time proportional to the number of draws times its logarithm and space proportional to the number of draws.

## Checks

Before implementation the new tests failed to import the function. The full suite passed 764 tests. The [tests](../../packages/teax-simkit/simkit/tests/study/test_price_pairs.py) compare every pair with enumeration on small grids and 100 larger randomized examples. They include blocked draws, retained draws, ties and integers above floating point precision.

On dc3 local main 5da7353, read the eleven price columns from `exploration.study_guide.build.contracts()["rows"]`, using field zero of each draw. For all 55 distinct purchase pairs at 3,688, 3,892 and 4,096 draws, scan the possible right prices and independently select the required left price with NumPy partition. All 3,132 pairs agreed, including 26 with extra ties. Of the 165 comparisons, 40 were infeasible and 82 had several solutions. Every lowest common price also agreed with the existing joint threshold.
