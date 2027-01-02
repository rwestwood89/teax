# One price across several designs

Two offers can each cover 90% of draws at a given price and share fewer than 90% of those draws. Use the [threshold calculation](../../docs/evaluation-and-study.md#cover-the-same-draws-with-one-threshold) to find the first price that covers the requested count on every design together. Choose an integer unit before the comparison to preserve ties. The user can also name draws that must remain covered, including every draw tied at an earlier offer. Keep a known operating failure on the draw as an explicit block. Require every named draw even when all designs failed there.

The API takes a first passing value that keeps passing as the threshold rises. For a fixed dispatch, a higher hourly sale price can satisfy a cash requirement. A larger fuel order may change dispatch and future inventory. The price calculation makes no claim that such an operating rule is monotone.

All 39 new tests and 752 repository tests passed. Tests include enumeration of two designs and two draws with three possible prices and a failure, two count targets and three choices of retained sets. The documented example ran from the checkout.

The dc3 purchase guide independently ranks prices in JavaScript. For the 11 purchases in its January 2 archive, all 55 pairs agreed at counts of 3,688, 3,892 and 4,096. Of 165 comparisons, 40 were infeasible. Among the feasible comparisons, 63 required more than the higher separate offer. In 49, several draws tied at the common price. The limiting draw selected by the guide appeared in the returned boundary in every feasible case. For 280 switches with an initial offer, directly taking the highest new price on the original covered set or refusing a blocked set agreed with the retained-draw calculation.
