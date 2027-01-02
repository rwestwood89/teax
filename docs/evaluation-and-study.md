# Evaluation and Study Layers

Two layers sit on top of the core pipeline framework to turn a sealed, generated
package (produced by sysml-codegen and holding a lowered constraint model) into
constraint verdicts, and then into a searched grid of those verdicts:

- **Evaluation** (`simkit/evaluation/`) loads one sealed package and runs one
  case through it, producing an immutable evidence record.
- **Study** (`simkit/study/`) drives many cases through an evaluator — proposing
  candidates, assessing their evidence, and persisting the results crash-safely.

Neither layer imports a generated model class or introspects a generated report
beyond a few duck-typed attributes (`report.headline`, `report.results`,
`constraint_result.constraint_id`, `.status`). That isolation is deliberate: this
code has to work against whatever a future generated package looks like, not just
today's fixture.

## Evaluation layer

### Loading a sealed package

`package_load.ProvisionalPackageLoader` loads a sysml-codegen-generated package
tree under its declared import name. Loading has two independent jobs:

1. **Seal verification** — delegates to the canonical protocol from
   sysml-codegen's Item 9, `contracts.verify.verify_package`. Every generated
   package carries its own copy of that stdlib-only module at
   `contracts/verify.py`; the loader imports *that* copy (by file path, not by
   package name) rather than depending on sysml-codegen being installed. A
   teax environment can therefore verify a package it loaded with nothing but
   the package itself. Verification checks the package's declared name, the
   content hash of every covered file, and (if given a `runtime_version`) the
   recorded `runtime_contract_version` — a hash mismatch, a missing file, an
   unhashed extra file, or a declared-name mismatch is always fatal; a
   runtime-version mismatch is advisory unless the loader is constructed with
   `strict=True` (the default). A failed verification raises
   `SealVerificationError` naming every diagnostic kind (`TAMPER`, `MISSING`,
   `EXTRA`, `NAME_MISMATCH`, `RUNTIME_MISMATCH`).
2. **Import mechanism** — the loader binds the declared name directly to the verified directory. Delayed imports keep working when a temporary study folder disappears, provided the generated package itself remains available. The caller can still supply `link_root` for compatibility. It is unused. A second load in the same process requires the same executable fingerprint. An identical copy can reuse loaded classes if the original directory is still present and passes a second verification. Use a fresh interpreter to compare different builds that share a name.

Keep the generated package directory for the whole Python process when you plan to reuse its name. For example, build once before checking training and validation samples. A second identical build in another directory cannot restore a deleted first package. Already loaded classes may still import code from the first path. If verification of that path fails, the loader identifies the original directory, preserves the seal diagnostic and refuses the second load. Start a fresh process to load the new copy.

### Running a case

`evaluator.PreparedEvaluator` and `evaluator.FileBackedEvaluator` both load a
package once via a `PackageLoader`, build the module graph once, and then run
individual cases against that fixed graph:

- `PreparedEvaluator` is the fast, in-memory path: entry values are supplied as
  already-typed Pydantic models, outputs are captured in memory, and every
  `evaluate()` call gets a fresh execution context (no channel bleed between
  cases). Callers obtain the entry types from the `entry_models` property
  (`evaluator.py`, CE-F3): an entry-channel-name → typed-model-class map derived
  from the pipeline spec at prepare time — never a hardcoded generated class
  name. Build the `evaluate()` inputs by instantiating the model each channel
  maps to.
- `FileBackedEvaluator` is the audit backend: entry values come from a JSON
  file, outputs persist to disk, and every case leaves an on-disk trail. It
  never writes into the sealed, seal-checked package tree itself — it copies
  the package's `pipelines/pipeline.yaml` into a scratch work directory it owns.

A parity test asserts both backends agree, which is what licenses using the
fast path day-to-day and falling back to the audit path only when a file trail
is wanted.

Both evaluators route a run's outcome through `failure.EvaluationPhase`, a
four-phase taxonomy (`entry_validation`, `preparation`, `module_execution`,
`output_write`). A phase failure raises `EvaluationFailed`; an `indeterminate`
constraint verdict is never one of these phases — it is evidence, not failure,
because a well-formed candidate that a model can't finitely evaluate is still a
valid result to record and search over.

### Evidence

`evidence.ModelEvidence` is the immutable output of one evaluation: `responses`
(constraint ID → `satisfied | violated | indeterminate`, plus the reserved key
`"headline"` for the aggregate verdict), `outputs` (selected numeric
outputs), `provenance` (the evaluator's own identity stamp — executable
fingerprint, schema versions, input digest), and the generated `report` itself,
held opaque. `projection.project()` builds a `ModelEvidence` from a raw pipeline
result and report by reading only those few duck-typed attributes.

### Numeric publication and evidence v3

Every ExitPoint-selected `numbers.Real` value, bare or carried in a one-level numeric `.root` wrapper, becomes a Python float in `ModelEvidence.outputs` under its existing result/exit key. This includes Python int/float/bool and NumPy real scalars such as float32 and int64. Python Booleans become `0.0`/`1.0`, preserving prior wrapped-Boolean behavior. NumPy bool is not a `numbers.Real` and remains excluded, as do complex values, strings, containers, and structured constraint objects. Multi-output fields already extracted by the executor follow the same rule as single-output wrappers. Projection does not recursively flatten objects. NaN and positive/negative infinity remain evidence values; the study codec stores them with its existing nonfinite tags and restores them on query. Constraint reports keep their separate structured evidence path.

This publication contract is evidence schema `v3`. Version `v2` omitted bare numbers and admitted wrapped Booleans as numbers. The store binds `evidence_schema_version`, so resuming a v2 study with the v3 evaluator raises `IncompatibleStore` even if the generated package and model fingerprints are unchanged. Keep the old store as historical evidence and run into a fresh store/lineage. Old stores remain readable; querying them cannot recover values that were never persisted. Record the runtime/evidence transition on new exports. No package regeneration or arithmetic change is required for this repair.

#### The headline is a coverage claim, not just a pass/fail

*Updated 2026-08-14 (CONSTRAINT-SEMANTICS Item 7) to document what Item 3 landed.*

The thing to understand before reading any of the states: **`satisfied` is a claim about
coverage, not merely the absence of a failure.** It asserts that every applicable asserted
gate in the model was assessed *and* passed. A run where some gates never ran does not
reach it — it reads `partial_coverage` instead, deliberately, so an unassessed gate can
never be mistaken for a passing one.

Two vocabularies exist and are bridged by a normalization seam: the **generated report's**
tokens (written by sysml-codegen) and TEAx's **canonical runtime** tokens (what
`ModelEvidence.responses["headline"]` carries). `evidence.CANONICAL_HEADLINE`
(`packages/teax-simkit/simkit/evaluation/evidence.py:66-74`) is that map, and it is total in
both directions — an unmapped token **fails closed by name** rather than falling through to
a satisfied or unconstrained reading.

| Report token | Canonical runtime token | Meaning |
|---|---|---|
| `violation` | `violated` | at least one applicable asserted gate was assessed and failed |
| `indeterminate` | `indeterminate` | no violation, and at least one assessed gate produced Kleene unknown |
| `full_satisfaction` | `satisfied` | **every** applicable asserted gate was assessed and passed |
| `partial_coverage` | `partial_coverage` | an applicable asserted gate exists and went unassessed |
| `not_assessed` | `not_assessed` | the model has constraint usages but no applicable asserted gate at all |
| *(no report generated)* | *(no `"headline"` key)* | **unconstrained** — the model authors no constraint usage. Assessment returns `disposition: "unconstrained"` before any objective is read |

That is the sixth state: unconstrained is true by construction, carried by the *absence* of
a report rather than by a token in one.

⚠️ **`all_satisfied` is retired, not renamed-in-place.** It was replaced by
`full_satisfaction` because state 3's meaning strengthened — the old token meant "nothing
that arrived failed, whatever fraction arrived." A package built before Item 3 emits the
retired token and is **refused by name** at load
(`packages/teax-simkit/simkit/evaluation/package_load.py:40`), rather than being read as the
stronger claim it does not support.

#### The coverage block

The generated report carries a `coverage` account beside the headline: how much of the model
was a gate, and how much of that actually ran. `study/policy.py::_coverage_of` copies that
account plus the `catalog_fingerprint` into the assessment record — a **copy**, never a write
back into evidence. The point is practical: a `teax-study inspect` query can answer "how
covered was this candidate" straight off the case row without opening the evidence artifact.
For a constraint-free package there is no report, so the block is empty.

## Study layer

A study is a declarative search over an evaluator: `study/definition.py`'s
`StudyDefinition` binds together a candidate-proposing `strategy`
(`study/strategy.py`'s `GridStrategy` — a row-major Cartesian product over an
ordered `[name, domain]` list, never a dict, because the order is part of the
strategy's own identity — or `PreparedListStrategy`; optionally capped by
`study/bounded_strategy.py`'s `BoundedStrategy`, which folds its
`max_candidates` bound into the config fingerprint so a bounded study is a
distinct lineage from the unbounded one), a `validate_proposal` function, an
assessment `policy` (`study/policy.py`), and the compatibility
fingerprints — executable fingerprint, model-contract fingerprint,
study-definition fingerprint, schema versions, strategy identity/config — that
pin one study to one lineage. `study/compatibility.py`'s `Compatibility` is
bound once when a store is created; opening the same store later with a
different value raises `IncompatibleStore` rather than silently mixing datasets
from two different model or study definitions.

`study/runner.py`'s `StudyRunner` drives the fixed order for every candidate:
validate/canonicalize the proposal, bridge it into a typed entry model
(`study/bridge.py`), evaluate, assess, stage durably, atomically commit, advance
the strategy's feedback. Each of the evaluator's four failure phases routes
differently: `entry_validation` is a bridge defect and is raised loudly, never
recorded as a case; `preparation` is a startup fault and is re-raised (it can't
happen per-case once a `PreparedEvaluator` has already built its graph);
`module_execution` (today) or `output_write` (a future persisting backend) is
terminal and lands as an `execution_failed` case. A policy that raises
`AssessmentFailed` lands as an `assessment_failed` case instead — evidence was
produced, but this study's policy couldn't interpret it. A case that completes
both evaluation and assessment lands as `completed`, carrying the policy's
`disposition` (`reject | penalize | keep-for-boundary | feed-strategy`).

#### Policy defaults: what each headline does to the search

*Added 2026-08-14 (CONSTRAINT-SEMANTICS Item 7), documenting what Item 3 landed. Authority:
`study/policy.py:145-157` and `study/config.py:41-53`.*

| Canonical headline | Default disposition |
|---|---|
| `violated` | `reject` |
| `indeterminate` | `keep-for-boundary` |
| `partial_coverage` | `keep-for-boundary` ← **the conservative default** |
| `not_assessed` | `keep-for-boundary` |
| `satisfied` | takes the **objective path**: each objective's raw value is read against its configured `penalty_threshold`, yielding `penalize` or `feed-strategy` |
| *(no headline key)* | `unconstrained` |

**Why `partial_coverage` defaults out of the steering loop.** "Every gate that ran passed"
is not the same claim as "this candidate is feasible." A search that conflates the two is
steering on gates nobody checked. So a partially-covered candidate is kept as **boundary
evidence** — recorded, queryable, available at the edge of the feasible region — while not
being fed back to the strategy as a good direction.

**The opt-in, and what it costs.** A study that wants partially-covered candidates in the
steering loop says so in writing — one line in the policy block:

```yaml
policy:
  name: my-policy
  partial_coverage: feed-strategy   # default: keep-for-boundary
```

Three properties make this safe to reason about:

- **It takes the identical path**, not a third bespoke one. Opting in puts
  `partial_coverage` through exactly the same objective-value path `satisfied` takes, so the
  resulting disposition is always explainable by the configuration.
- **It stays visible.** The assessment record still carries `headline: "partial_coverage"`,
  so every affected case row shows the opt-in was in play. You never lose the distinction.
- **It starts a new lineage.** The whole policy block is digested into
  `StudyConfig.semantic_fingerprint()`, so flipping this field forks a new study rather than
  silently changing a running study's meaning. `extra="forbid"` fails closed on a typo, and
  the field is read by attribute rather than by `getattr` fallback — a renamed field raises
  rather than silently reverting to the default.

#### What reaches the durable record

Per completed case, the store keeps: the `disposition`, the `headline` it came from, the
copied `coverage` account, the `catalog_fingerprint`, the candidate's inputs, and the
evidence artifact (the report tree, whole). The first four are on the case row, which is why
a coverage question is answerable by query alone. The `tracking_key` correlates a constraint
**by name** across model versions — never by identity, since a `constraint_id` is scoped to
one executable fingerprint.

`study/store.py`'s `StudyStore` is a crash-safe SQLite store (`WAL` +
`synchronous=FULL`, asserted on every open): content-addressed staging, a
fenced lease so only one runner drives a study at a time, and GC of orphaned
staged artifacts. It survives a killed process; it does not claim power-loss
safety. `study/crash.py`'s `CrashController` is test-only fault injection at
named store seams, always a no-op in production.

### Inspect saved evidence

`teax-study inspect` opens an existing database through `StudyReader` in SQLite
read-only mode. It can see committed rows while another process has the
database open. SQLite may use shared memory files for a database in WAL
mode. Inspection leaves the journal mode unchanged. In Python, close the
reader when finished.

```python
from contextlib import closing
from simkit.study.store import StudyReader
from simkit.study.query import StudyQuery

with closing(StudyReader(store_path)) as reader:
    cases = StudyQuery(reader, package_dir).cases(state="completed")
```

`StudyQuery.cases()` checks each distinct evidence file once per call,
before filtering. The bytes must match the digest in the database.
The executable fingerprint in the saved evidence must agree with the
store's compatibility row. The summary applies the same checks.
An execution failure has no model evidence. An assessment failure retains
the original model outputs. A missing or inconsistent artifact stops
inspection before any result lines are printed.

Each case includes its own executable fingerprint and joins constraint
verdicts to the concrete entries in the package's embedded catalog by
constraint ID. A digest check assumes the database is trusted. It cannot
establish that a modified database and replacement evidence are genuine.

### Tracking keys correlate by name, never by identity

A constraint's `constraint_id` (what `StudyQuery` joins on, and what
`ModelEvidence.responses` is keyed by) is scoped to one executable fingerprint —
it is not a stable identifier across model versions. Comparing a constraint's
results across two different sealed packages (two lineages, two fingerprints)
is a separate, optional, author-controlled concern: a `tracking_key` names a
logical constraint so its results can be correlated across versions. A name
correlates a comparison a caller wants to make — it does not equate the two
verdicts as if they were the same constraint. A named constraint whose
predicate changed between versions remains the same tracking subject, but its
evidence spans different executable fingerprints, and nothing in this layer
performs that cross-fingerprint join automatically. Any tool that wants it has
to do the correlation itself, by name, and show the fingerprint boundary it
crossed.

## Console entry point

`teax-study` (`study/cli.py`) exposes `create | run | resume | inspect` over a
declarative YAML study config (`study/config.py`). The config is the
persistent, re-readable study definition: `create` binds a fresh store to it;
`run`/`resume` rebuild the same definition and drive `StudyRunner`, relying on
the store's compatibility check to refuse a changed config rather than mixing
datasets. `inspect` opens an existing store read-only and prints one JSON line
per case via `StudyQuery`, filterable by parameter, output, constraint, state,
or disposition.

### Paired uniform sampling in Python

Pass a `simkit.study.sampling.SamplingStrategy` to `StudyDefinition`.
Reuse the same configuration across designs to pair their outcomes.

```python
from simkit.study.sampling import SamplingStrategy, summarize

strategy = SamplingStrategy([("price", 0.6, 1.3), ("efficiency", 0.8, 0.9)],
                            samples=200, seed=42, method="latin")
rows = list(strategy.propose("design_a"))
```

Use `random` for independent uniform draws or `latin` for one jittered draw
per equal-width stratum in each dimension, independently shuffled. Both
sample half-open intervals. Each axis receives a separate PCG64 stream
spawned in declared order. Study ID changes proposal IDs only. Reuse the
same ordered ranges, NumPy version, sample count, method and seed to compare
the same draws. All five enter the compatibility fingerprint. Pass a full
numeric outcome series and aligned Boolean verdicts to
`summarize(values, passed)`. Failed cases contribute to the distribution.
The caller persists the returned scalar summary alongside its evidence.
Hourly arrays stay outside scalar evidence.

### Compare two designs on the same draws

Use `compare_cases` on unfiltered results from two `StudyQuery` objects.
For example, suppose each run fixes one plant width and samples the same
budgets.

```python
from simkit.study.paired import compare_cases

report = compare_cases(
    narrow.cases(), wide.cases(),
    output="toy_plant__demo_plant__cost_calc__cost",
    design_inputs=["toy_plant__demo_plant__plant_width"],
)
print(report["passes"], report["matched"]["right_minus_left"])
```

The two runs must share one executable fingerprint. Each design input must
have one value throughout its run. All remaining inputs form the draw key,
using exact JSON values with sorted object keys. Study IDs and case order
can differ. The comparison refuses nonfinite inputs, repeated keys, different
key sets and an output absent from both runs. Check that both studies have
finished and that all proposals became cases before interpreting the result.
Cases alone cannot reveal an omission common to both runs.

A pass here means a completed case with a satisfied headline or a completed
unconstrained assessment. Both execution and assessment failures count in
the pass table. Every available finite scalar, including evidence retained
after an assessment failure, counts in its own distribution.

For an external series or explicit replicates, supply a stable key covering
the common inputs and replicate identity yourself. Use the same units and
meaning on both sides. A missing price can be independent of a pass decision.

```python
from simkit.study.paired import Outcome, compare

a = [Outcome("dry", True, 9), Outcome("wet", False, None)]
b = [Outcome("wet", True, 18), Outcome("dry", True, 8)]
report = compare(a, b)
assert report["passes"]["right_only"] == 1
assert report["matched"]["right_minus_left"]["p50"] == -1
```

`left` and `right` summarize each side separately. Their medians here are
9 and 13.5. Only the dry draw has a price on both sides, and that price
fell by 1. `finite` counts availability separately from `passes`.
`matched` describes all pairs with two finite values. `matched_passing`
also requires two passes. Both include the distributions on each side of
that subset, the distribution of right minus left and exact counts where
the right value was lower, equal or higher. The finite count under each
statistic excludes missing values and nonfinite values, including differences
that overflow. Change direction still uses the original endpoints.

### Bound passes when a sampled input changes partners

Suppose four draws can tolerate a unit price of 2, 1, no price and 4.
The observed prices are 3, 2, 4 and 1. If the pairing of prices and draws
is uncertain, keep the same values and use every observed price exactly once.

```python
from simkit.study.assignment import assignment_bounds

prices = [3, 2, 4, 1]
limits = [2, 1, None, 4]
bounds = assignment_bounds(limits, prices)
assert (bounds.low.count, bounds.high.count) == (1, 3)
for assignment in (bounds.low, bounds.high):
    paired = [prices[j] for j in assignment.indices]
    assert sorted(paired) == sorted(prices)
    assert sum(cap is not None and price <= cap
               for price, cap in zip(paired, limits, strict=True)) == assignment.count
```

Each witness gives the original input index for each draw. Equal values have
distinct indices. An absent limit always fails. Inputs and limits must be
finite Python integers or floats, with `None` allowed only in the limits.

If a calculation can test sorted values directly, use
`threshold_bounds([2, 1, 0, 4])`. The arguments count how many of the
cheapest values each draw accepts. The witnesses then contain positions
in the sorted list. Combine several requirements on a single input by
taking the smallest accepted count on each draw before finding bounds.

Use this calculation when every draw has equal weight and lower values are
always at least as favorable. Every limit must stay fixed when the values
move. For example, a fuel settlement after delivery can change cash expense
while the physical delivery stays fixed. If changing the price also changes
fuel availability, recompute dispatch before assuming an ordering. The bounds
give attainable counts on this sample. They assign no probability to any
pairing and do not estimate a confidence interval.

## Seeded sampling in a study YAML file

Use a single `sampling` block in place of `grid`. Keep the package, study ID,
policy and fixed fields as usual. Use the exact input field names of the
selected package. For a model that takes price and efficiency, a plan
with 200 paired candidates looks like this.

```yaml
sampling:
  method: latin
  samples: 200
  seed: 42
  variables:
    - [price, 0.6, 1.3]
    - [efficiency, 0.8, 0.9]
```

The ordered triples give the input name, inclusive lower bound and
exclusive upper bound. The default method is `random`. Supply a positive
integer count and a nonnegative integer seed. Keep every sampled field
out of `fixed`. The CLI uses the same sampling strategy as the Python
example above. `create`, `run` and `resume` work as for a grid study.

To compare two designs, keep the sample configuration and NumPy version
identical, change only the fixed design values and study ID, and write
to distinct stores. Pair results by proposal index. A study budget below
the sample count evaluates only a prefix. That prefix need not cover
every Latin hypercube stratum. Resume reconstructs the original streams.
Changing a seed, method, range, count, variable order or NumPy version
requires a separate store. Existing grid studies keep their original
fingerprints.

## Save output distributions on completion

Add a top-level list of numeric output channel names to the study YAML.
For example, the sealed toy plant used in the CLI tests publishes the
following channel.

```yaml
summary_outputs:
  - toy_plant__demo_plant__cost_calc__cost
```

After `run` or `resume` finishes, a store named `cases.db` gets a sibling
file named `cases.db.summary.json`. A fresh write replaces the file only
after the entire report has been serialized. Resume rebuilds a missing
file from committed evidence. Leave the list empty or omit it for the
previous behavior and study fingerprint. Choose the output list before
creating the store. Changing it changes the study definition.

The file records the study and executable identities, a digest over
case IDs, states and evidence digests in commit order, the case count,
and counts by state and headline. Rejected proposals never became cases
and have their own count. An execution failure has no evidence. An
unconstrained run has evidence with no constraint report. Indeterminate,
partially covered and unassessed cases retain their reported headlines.
The violation share is the count of explicit violated headlines divided
by **all committed cases**. It is null when there are no reports. Its
complement includes unknowns and is unsuitable as a feasibility rate.

Each channel has two distributions with their own counts.

* `outputs` includes every published finite value, including a value
  from a failed assessment or a case that violates a constraint.
* `completed_satisfied_outputs` restricts the population to completed
  cases whose constraint headline is satisfied. This is useful when a
  price has no meaning after a delivery failure. Domain-specific numeric
  markers for an unavailable price still count in the first distribution.

Both report finite count, missing count, nonfinite count, arithmetic mean
and linearly interpolated 10th, 50th and 90th percentiles. An empty
finite set has null statistics. The CLI verifies each referenced
artifact's content digest and executable identity before publishing.

## Retain feasibility decisions without an objective

Use the built-in disposition policy when the study asks which cases
meet their constraints and has no optimization objective.

```yaml
policy:
  name: disposition/v1
```

The policy maps satisfied to feasible and violated to infeasible. It
retains indeterminate, partial_coverage and not_assessed as separate
dispositions. Cases without constraints are unconstrained. To retrieve
failed constraints use `teax-study inspect` with the same config and
store plus `--disposition infeasible`. Execution and assessment failures
are separate case states. The policy rejects objectives, response roles
and the option to feed partial coverage to the search strategy.

## Compare histories inside each draw

Use [compare_histories](../packages/teax-simkit/simkit/study/histories.py) when every sampled draw must pass several operating histories. A single failure loses the draw. Keep the physical decision separate from the value you compare, for example annual fuel use. Supply the full lists of expected draws and histories so a missing case on both sides is detected.

```python
from simkit.study.histories import DrawPair, compare_histories
from simkit.study.paired import Outcome

pair = DrawPair(
    "sample-1",
    left=[Outcome("sun", True, 1), Outcome("cloud", True, 10)],
    right=[Outcome("cloud", False, 9), Outcome("sun", True, 8)],
)
result = compare_histories(
    [pair], expected_draws=["sample-1"], histories=["cloud", "sun"]
)
assert result["passes"]["left_only"] == 1
row = result["records"][0]
assert row["minimum"]["history"] == "cloud"
assert row["minimum"]["delta"] == -1
assert row["maximum"]["delta"] == 7
assert result["complete"]["direction"]["crosses_zero"] == 1
assert result["complete_passing"]["maximum"]["count"] == 0
```

The right purchase uses one less unit on cloudy days and seven more on sunny days. Subtracting separate design maxima would give only the cloudy result. Each record keeps both extremes of the matched changes, the two values at each extreme and the first history in lexicographic order in a tie. Use zero-padded numbers to order numeric keys. History order and draw order in the input have no effect.

A missing value, nonfinite value or overflowing difference anywhere within a draw leaves both extremes unavailable. The draw still contributes to pass counts. The record lists the affected histories and the first applicable reason in that order. To represent a failed run without a value, use `Outcome(key, False, None)`. Omitted and duplicate rows fail validation. Supply a common definition of each draw and history across designs. The library checks the keys and cannot establish the physical meaning of a label.

The `complete` statistics use one low and one high per fully observed draw. The `complete_passing` statistics require both designs to pass every history as well. Each direction count describes the right value relative to the left across all histories. Lower and higher are strict. Never higher and never lower include a tie and at least one strict difference. Equal means all ties. Crossing zero means both signs occur. The per-history counts describe where the failures occurred. Adding those counts would count some draws repeatedly.

## Cover the same draws with one threshold

Use [common_threshold](../packages/teax-simkit/simkit/study/thresholds.py) when accepting a higher value always preserves an earlier success. Supply the first passing integer for every draw of every design, using one unit such as cents per MWh. Use `None` for a known failure at every value. Handle missing or unresolved runs before calling the function. An absent key is an error. Assign the same inputs to each draw key across designs.

```python
from simkit.study.thresholds import common_threshold

prices = {
    "A": {"clear": 10, "storm": 20, "cold": 30},
    "B": {"clear": 30, "storm": 20, "cold": 10},
}
draws = ["clear", "storm", "cold"]
result = common_threshold(prices, expected_draws=draws, required=2)
assert result["separate"]["A"]["threshold"] == 20
assert result["separate"]["B"]["threshold"] == 20
assert result["joint"]["threshold"] == 30
assert result["joint"]["below"] == ["storm"]
assert result["limiting"] == {"clear": ["B"], "cold": ["A"]}

# Change to B while keeping every draw that A covered at its original price.
kept = common_threshold(
    {"B": prices["B"]}, expected_draws=draws, required=2,
    retain=result["separate"]["A"]["covered"],
)
assert kept["joint"]["threshold"] == 30
```

For a common price, first take the maximum requirement within each draw. A failed design blocks that draw. Then take the requested rank among eligible draws and increase it if necessary to cover every retained draw. Each separate result also honors the retained set. All ties at the threshold appear in `boundary`. The full `covered` set includes those ties and all draws in `below`. The latter would still pass one integer lower. The `limiting` map identifies every design setting a joint boundary. If a target is unreachable, the threshold is `None`, all three lists are empty, and `eligible` still reports the number of possible successes. The `blocked` map lists every design preventing joint coverage for each affected draw.

Use this calculation for a fixed set of operating results priced under a monotone rule. If changing a fuel order also changes dispatch and later storage levels, test the operating outcomes before assuming a single threshold exists. A price selected on the sample still needs evaluation on independent draws to assess performance elsewhere.

## Compare two different prices on the same draws

Suppose a buyer needs two offers that each work on at least two of the same three draws. Each seller can choose its own price. Use `price_pairs` to list every pair for which lowering either price by one would lose the required coverage.

```python
from simkit.study.thresholds import price_pairs

a = {"clear": 10, "storm": 20, "cold": 30}
b = {"clear": 30, "storm": 20, "cold": 10}
result = price_pairs(a, b, expected_draws=a, required=2)
assert result["pairs"] == [
    {"left": 20, "right": 30, "covered": 2},
    {"left": 30, "right": 20, "covered": 2},
]

# Require both offers to work in cold weather.
kept = price_pairs(a, b, expected_draws=a, required=2, retain=["cold"])
assert kept["pairs"] == [{"left": 30, "right": 20, "covered": 2}]
```

At 20 each seller can serve two draws but only the storm draw overlaps. Raising either offer to 30 brings the overlap to two. Keeping the cold draw forces the first seller to raise its offer.

Use nonnegative integers in fixed units. Each draw must pass at every price at or above its stated threshold. Use `None` for a physical failure. The `blocked` map identifies the side or sides that cannot qualify a draw. An unreachable count or a blocked retained draw gives an empty list. The count includes all ties and can exceed the target. To recover the shared draws at a pair, select the keys with two finite thresholds at or below their respective prices. A price pair leaves each seller free to serve additional draws independently.

The result is ordered by increasing left price and strictly decreasing right price. A feasible pair must meet or exceed both prices of at least one listed pair. When both sides use the same units, the smallest maximum of the two prices gives the joint threshold from `common_threshold`.

## Confirm success rates on fresh draws

Use [confirmation](../packages/teax-simkit/simkit/study/confirmation.py) to check fixed claims after selecting a design on earlier data. Install the `confirmation` extra of `teax-simkit` for SciPy. Save the plan, the design settings and the sampling rules before generating the fresh observations. One observation is a whole independent draw. If a site must cover 72 outage and weather histories, mark the draw as passing only if it covers all 72.

```python
from simkit.study.confirmation import boundaries, confirm, plan

checks = plan(
    draws=[str(i) for i in range(100)],
    targets={"operating": (95, 100), "priced": (90, 100)},
    risk=(1, 20),
)
limits = boundaries(checks)
assert limits["operating"]["first_support"] == 100

# Replace these two illustrative lists with the observed trial outcomes.
outcomes = {
    "operating": {key: True for key in checks["draws"]},
    "priced": {key: int(key) < 90 for key in checks["draws"]},
}
report = confirm(checks, outcomes)
assert report["results"]["operating"]["decision"] == "supports"
assert report["results"]["priced"]["decision"] == "unresolved"
```

The targets are exact fractions. With two claims and 5% total risk, each tail gets 1.25%. The two-sided exact binomial interval [Clopper–Pearson] uses that tail probability for each claim. The union bound gives at least 95% simultaneous coverage even if two claims depend on the same observations. A lower endpoint at or above target supports the target. An upper endpoint strictly below target shows a shortfall. Otherwise the result is unresolved. A boundary of `None` means that no pass count permits that decision.

The function checks every expected key and accepts only Boolean outcomes. Record a known physical failure as `False`. Resolve missing or invalid evaluations before inference. The plan identifier covers draw keys, targets and risk. The input identifier also binds each outcome to its draw. Preserve the saved plan externally to detect any later replacement.

This method assumes independent, identically distributed observations within each claim and a fixed sample size. Tuning on the test draws, stopping on the first favorable result, or treating linked histories as independent breaks those assumptions. Use a new random sample for confirmation after a design search or Latin hypercube study.
