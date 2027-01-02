# Current Work

Updated 2 January 2027.

## Open work

The [ticket review](reports/2026-12-30-lane6.md) lists evidence for the seven archives and the remaining tests. The [MATLAB bridge](../thoughts/tickets/synchronous-sim.md) remains open. The [module guide](../docs/adding-modules.md) is implemented and awaits a separate maintainer review.

## Shipped

[Fixed-sample confirmation](reports/2027-01-02-confirmation.md) checks target success rates across a declared family of paired designs. All 801 tests passed, including 37 confirmation tests. The previous 12 dc3 decisions and both endpoints reproduced exactly.

[Two separate offers](reports/2027-01-02-price-pairs.md) can cover the same draws at different prices. All 3,132 minimal pairs across the dc3 guide agreed with direct selection. The full suite passed 764 tests.

[Common prices](reports/2027-01-02-thresholds.md) now report which draws several designs can cover together and what price preserves a previous set of draws. All 752 tests and 165 comparisons with the dc3 guide passed.

[Paired histories](reports/2027-01-02-histories.md) count each draw once, even if the same design fails several of its required scenarios. Matched changes retain the histories at both extremes. All 713 tests passed.

[Input assignment](reports/2027-01-02-assignment.md) gives the smallest and largest attainable pass counts when an uncertain value can move between draws. Each bound includes a permutation for replay. All 688 tests passed.

[Storage fleets](reports/2027-01-02-fleet.md) support independent priority orders and track surplus and deficit separately. All 666 tests passed. The dc3 fleet replay matched all 15 purchases.

[AC storage](reports/2027-01-02-storage.md) in the battery demo takes hourly net power, carries deliverable energy between calls and exposes meter losses. All 649 tests passed. The dc3 check covered eleven generated offers and four additional purchases.

[Paired comparisons](reports/2027-01-02-paired-comparison.md) preserve failures and count price changes on matching draws. The Python API accepts verified study cases or caller-keyed records. All 622 repository tests passed.

[Package reuse](../docs/evaluation-and-study.md) now names the original package directory when rechecking a second identical build fails there. Keep the first package alive for repeated evaluations or start a fresh process. The temporary study folder can still expire.

[Restarting hourly calculations](../docs/fixed-step.md#continue-a-run-after-a-process-stops) keeps complete blocks in a dedicated SQLite file. A restart checks the input series and saved outputs and uses the last feedback values. The caller identifies the implementation.

[Study inspection](../docs/evaluation-and-study.md#inspect-saved-evidence) opens SQLite read-only. Queries and summaries check the evidence digest and executable fingerprint before exposing results. Repeated storage of the same evidence checks the existing bytes before reuse.

[External registration and JSON persistence](reports/2027-01-01-fusion.md) passed on the generated IFE plant. The July and current runners produced identical output files with and without explicit writers. Both runners print 11 numerical checks. The original three Phase 4 tests remain unavailable.

The [framework walkthrough](../packages/teax-simkit/README.md) covers direct pipeline records and links to both demos. Direct pipeline runs save Python and dependency versions alongside the output manifest. The in-memory router returns the same fields without creating files. The study evidence schema stays unchanged. The battery example now reads the configured JSON load, unwraps module outputs and checks the full manual notebook in tests. The input-directory override and supplied battery defaults have regression tests.

[Fixed-interval runs](../docs/fixed-step.md) accept aligned numeric series and named scalar calculations. Preserve state between blocks with the returned next_state. The Python runner is independent of the MATLAB bridge and multi-rate scheduling ticket.

[Feasibility decisions](../docs/evaluation-and-study.md#retain-feasibility-decisions-without-an-objective) are available to CLI studies through the existing disposition policy. All 506 tests passed, including the two disposition filters and refusals for incompatible objective options.

A generated package now remains importable after temporary evaluation directories disappear. The loader verifies each load and rechecks identical copies and refuses a different revision under an existing name. This fixes dc3 delayed imports after a refused case. See [evaluation](../docs/evaluation-and-study.md).

[Seeded uniform and Latin hypercube sampling](../docs/evaluation-and-study.md#paired-uniform-sampling-in-python) ships in the Python strategy API with paired replay and scalar summaries. [Sampled study files](../docs/evaluation-and-study.md#seeded-sampling-in-a-study-yaml-file) now support the same configuration through CLI creation and resume. [Opt-in summary files](../docs/evaluation-and-study.md#save-output-distributions-on-completion) report all-case and satisfied-case distributions separately. The full suite passed 502 tests including interrupted sample replay, grid compatibility, summary recovery and rejection of changed evidence.

PRs #2–5 delivered primitive persistence, execution and crash-safe studies, constraint semantics and numeric evidence v3. Both evaluators [identify the failed generated module](completed/20261230_gap-close-f1-normalization/audit.md) and preserve the arithmetic exception as its cause. The [routing ticket](../thoughts/tickets/revamp-exit-point-output-routing.md) is closed. The repository suite passed all 454 tests after the archive moves.

## Historical verification

### 2026-09-05: Numeric study evidence

Bare numeric ExitPoint outputs now reach evidence beside wrapped numbers. Evidence schema v3 binds the expanded `numbers.Real` membership, including Python bool as 0.0/1.0 and NumPy real scalars; a v2 store requires a fresh lineage for v3 execution. Both evaluator backends and a reopened study query assert exact mixed-output values. Parent-agent review corrections preserve Boolean behavior and document existing result/exit keys. Full repository validation after corrections: 454 passed. Real stellarator heating acceptance preserved all four numeric outputs and the wrapped LCOE control through storage/reopen/export. Requirements and validation command: `.project/completed/20260905_numeric-study-evidence/requirements.md`. Migration: `docs/evaluation-and-study.md#numeric-publication-and-evidence-v3`.

### 2026-07-13: CONSTRAINT-EXEC Items 0, 10–12 (epic closed, archived)
- Integration spike, model evaluator + typed entry API, crash-safe study store/runner, and the
  study policy/query/CLI surface — all certified and archived to
  `.project/completed/20260713_{constraint-study-integration-spike,model-evaluator,study-store-runner,study-policy-cli}/`.
- Post-run in the owner session: **CE-F3 fixed** (`0d606a4` — `entry_models` derived from the
  pipeline spec replaces the hardcoded `ToyPlantParams`, plus a fixture-name source-scan guard)
  and the 4 pre-existing `test_no_battery_deps` hardcoded-path failures fixed (`1b63272`).
  Suite fully green: **262 passed**.
- Canonical epic close-out + independent findings audit: sysml-codegen
  `.project/completed/20260713_epic_constraint_execution*.md`. Follow-on recorded at close: **CE-F2**
  (multi-channel `CandidateBridge`), registered in sysml-codegen BACKLOG.
