# Threats to validity {#sec:08-05-threats-to-validity}

This section consolidates, in one place, the validity threats that are stated in
scoped form across @sec:01-introduction, @sec:04-examples-and-failure-modes,
@sec:08-04-world-models-boundaries-and-compatibility ("When the extraction story
weakens"), the Limitations paragraph of @sec:10-conclusion, and
@sec:S01-appendix-roundtrip-epsilon. It is deliberately adversarial: each
subsection states the strongest objection a hostile reviewer would raise and the
precise artifact that bounds it. Nothing here changes a reported number; it
fixes the *interpretation* of what those numbers do and do not establish.

## Construct validity: what role-preservation measures

The roundtrip score measures **encode/decode self-consistency**. Both
passes apply the same role rules. A translator that simply repeated the
input role counts could score perfectly. A useful control therefore has to
change something the count score cannot detect. The invariant ledger
(@sec:00-abstract) reports `role_confusion`, `role_edit_distance` and
`graph_edit_distance` alongside the status. These diagnostics help
locate differences even when a single aggregate score hides them.

Consider two distinct methods with different callers. Redirect a call from
one method to the other, retaining the edge kind and the number of edges.
The role counts could remain unchanged. A strict comparison must still find a
node bijection preserving all the directed typed links under the same
renaming. The topology tests in `tests/unit/test_roundtrip_topology.py`
exercise this distinction. Even a valid bijection says nothing about the
arithmetic inside the methods.

The repository verifier reconstructs Python declarations from structural
information that the forward pass emitted. A fresh pass over the projection
gets the generated Python, without original mappings, matrix targets or
a semantic-target filter. This is independent **extraction** using a shared
algorithm. It cannot serve as an external oracle for the intended Active
Inference roles. An error in the original extraction can recur on the
projection, and a faithful projection can preserve a misleading method
name. Independent labels and behavioural tests are needed to evaluate
those cases.

## Degeneracy and the vacuity floor

When a rule does not fire, matrix construction uses identity tensors
and a uniform prior (the $(0.9, 0.1)$ mass split of
@sec:02-01-program-graph-and-formal-foundations). A model dominated by such
degraded-output defaults is *structurally* valid yet *semantically* near-empty, and a
structure-only validator score of 100/100 does not by itself exclude this case
(@sec:08-04-world-models-boundaries-and-compatibility already warns against
"over-interpreting matrix defaults or high validator scores as end-to-end
correctness"). The verifier requires a nonempty role multiset
and comparable matrix data for strict success. A role present on one side
alone contributes zero to the mean. A stateless action-only input may
lack any comparable numerical entries. In that case the matrix check
cannot pass, even if the directed graphs correspond exactly. For a new
corpus, report the prevalence of defaults and the role distribution
alongside the validator score.

## Lexical construct validity of forward role assignment

The roundtrip `s_role` caveat above concerns the *reverse* direction. The
*forward* role assignment carries its own construct-validity limit that the
rule-evidence trace makes inspectable but does not eliminate. Semantic-family
roles (OBSERVATION / ACTION / POLICY / PREFERENCE / CONTEXT) are assigned by
tokenising an identifier on underscore and camel-case boundaries and matching
the resulting whole tokens against per-role keyword vocabularies
(`OBSERVATION_KEYWORDS`, `ACTION_KEYWORDS`, and the policy/preference/context
sets). Role assignment is therefore a **lexical heuristic anchored to whole
tokens**, not a behavioural analysis, and it is fallible in two opposite
directions:

- **False positives (mis-naming).** A method whose name contains a registered
  keyword token but whose behaviour differs --- a `get_*` accessor that in fact
  mutates state --- is mis-roled by name. The structural rules partially counter
  this: COGANT suppresses an OBSERVATION mapping for a function that has WRITES
  or MUTATES edges (the mutation fact outranks the lexical hint), and HIDDEN\_STATE
  is driven by edges rather than names. Where no such structural signal exists,
  the OBSERVATION/ACTION/POLICY split rests on the name.
- **False negatives (non-canonical morphology).** Because matching is anchored to
  whole tokens rather than raw substrings, an inflected or affixed form of a
  keyword is *not* matched: `reroute` and `routes` do not match POLICY keyword
  `route`, `download` does not match ACTION keyword `load`, and `environment`
  does not match CONTEXT keyword `env`, so a legitimately role-bearing method can
  be left unmapped and silently drop out of the generative model. (Whole-token
  agentive nouns that are *themselves* registered keywords --- `dispatcher`,
  `router`, `coordinator` in the POLICY vocabulary --- are unaffected and match
  directly.) This is a deliberate precision-over-recall choice --- raw-substring
  matching produced false positives such as `set_target` matching the keyword
  `get` (the substring inside `target`) and `reset`/`dataset` matching `set` ---
  and the recall loss is partially recovered by prefix-form keywords (the
  OBSERVATION vocabulary registers `get_`, `read_`, and `sensor_` alongside the
  bare forms) and by the structural edge rules.
  The trade-off is pinned by a regression test
  (`tests/unit/test_semantic_role_token_anchoring.py`) so any future move to
  morphological normalisation is a deliberate change rather than silent drift.

Two behaviourally distinct methods that share a keyword token collapse to the
same `MappingKind`. This is precisely why the manuscript reports per-mapping
provenance and the reviewer-facing rule-evidence trace rather than a single
role-assignment accuracy figure: a human reviewer is expected to confirm or
reject each role, and the keyword vocabularies were tuned on the shipped
fixtures (see below).

## External validity: corpus and tuning

The canonical roundtrip result is measured on **{{TOTAL_TARGETS}}** targets
weighted toward curated fixtures (stated in the @sec:10-conclusion Limitations
paragraph). The developers saw these fixtures while designing
the {{TRANSLATION_RULES}} rules and keyword sets. The reported scores have no
held-out split or confidence interval. The reductions `flask_app`,
`requests_lib` and `json_stdlib` exercise the Python front end. The
`13_js_observer` demonstration is a separate cross-language example.
Neither experiment estimates accuracy on unseen repositories. Readers
should validate exports on their own corpora before using the downstream
model metrics (@sec:10-conclusion).

This is also a benchmark-design limitation, not just a corpus-size limitation.
SIGPLAN empirical-evaluation guidance warns that empirical evidence should match
the claim and that benchmark choice can bias the conclusion [@sigplanEmpiricalGuidelines2026].
The ACM SIGSOFT empirical standards similarly treat conclusion validity,
construct validity, internal validity, reliability, objectivity, and
reproducibility as separate review dimensions [@sigsoftEmpiricalStandards2026].
COGANT's current evidence is therefore strongest for artifact generation,
traceability, and in-sample regression behavior. It is weaker for broad
comparative performance claims, accuracy on unseen ecosystems, and claims that
would require an independently selected benchmark suite or external replication.

The software-repository setting adds its own validity risks. Empirical
software-data guidance treats repository mining as an end-to-end measurement
problem: sampling frame, cleaning, deduplication, feature extraction, and
statistical interpretation all affect the conclusion [@bird2015softwareData].
For downstream machine-learning-on-code consumers, code duplication is a
particularly concrete leakage channel: Allamanis showed that duplicate code in
large scraped corpora can materially inflate reported model performance
relative to deduplicated evaluation [@allamanis2019adverse]. COGANT can record
stable identifiers, graph hashes, source paths, provenance rows, and run
manifests that make deduplication and leakage audits easier to perform, but it
does not solve benchmark leakage by itself. Any claim about learned downstream
model accuracy still needs an independently specified split, duplicate policy,
and held-out evaluation protocol outside the COGANT export step.

## Static-fragment scope

The program graph is built from a static front end. Dynamic and reflective
Python — `exec`/`eval`, metaclass- or decorator-synthesised members,
`__getattr__` proxies, monkey-patching, conditionally constructed import graphs,
and effects realised only at runtime — is not represented unless optional
runtime evidence is supplied. Role-preservation and the Markov-blanket
$O(V+E)$ bound are therefore properties **of the statically-recovered subgraph**,
which may silently undercount the program's true behaviour
(@sec:08-04-world-models-boundaries-and-compatibility, "When the extraction
story weakens"). This bounds, but does not invalidate, the determinism and
complexity claims, which hold by construction over whatever graph is built.

## Abstraction soundness (Galois)

@sec:S03-appendix-galois-sketch presents a conjecture about a restricted
comparison of graphs and models. In an ordinary Galois connection, the
composition $\gamma \circ \alpha$ is an inflationary closure. Agreement
on its fixed points alone would tell us little about other inputs.
Even if a specific projection preserves
every measured invariant, other source programs can share its graph.
The observed match therefore establishes neither a global inverse nor
the lens laws for arbitrary input.

## Why a deterministic rule engine rather than an LLM mapper

The contemporary default for "code → X" is often to prompt a large language model, as reflected in recent LLM-for-code and LLM-for-software-engineering surveys [@zheng2023surveyCodeLLMs; @fan2023llmSESurvey]; a reviewer will reasonably ask why {{TRANSLATION_RULES}} hand-authored rules are preferable. The deliberate trade is **reproducibility and provenance over coverage**: a deterministic monotone fixpoint yields canonicalized, repeatable outputs under fixed inputs and a pinned environment, with a 4-tier provenance trail in which every role is traceable to a rule firing. A stochastic mapper may cover more unruled idioms, but it forfeits the run-to-run reproducibility and per-decision auditability properties that make the artifact usable as *scientific record* rather than a one-off suggestion. This is a positioning choice, not an empirical claim of superiority: a head-to-head comparison against an LLM-based mapper (accuracy on the un-ruled long tail vs. reproducibility and auditability) is explicit future work, and is not asserted here.

## Visualization validity

The figure set is generated and provenance-bearing, but that is not the same as proving that the visual workbench improves human judgment. The current evidence answers a **functional** question: the PNG exists, is nonblank, has a sidecar, records displayed counts, links to a source artifact, and is cited from the manuscript. It does not answer a **human-grounded** question: whether researchers using the dashboard more accurately find a failed mapping, explain a matrix degraded-output default, or decide whether a roundtrip should be trusted. Visualization research treats domain task, abstraction, encoding, algorithm, and user validation as separable layers [@munzner2009nested; @sedlmair2012design; @brehmer2013typology]. COGANT currently claims the first four layers only for the registered static figures and dashboard artifacts; a design-study or user-task evaluation remains future work before stronger interpretability claims should be made.

## Current native roundtrip ledger

The shipped `cogant/evaluation/dataset/roundtrip_results.jsonl` ledger is a
**current native** ledger of **{{TOTAL_TARGETS}}** rows regenerated by
`tools/regenerate_roundtrip_ledger.py`, which runs `verify_repo_roundtrip`
(forward → reverse → forward) on every locally-available fixture (zoo,
control-positive, real-world reductions) and records each target's
`roundtrip_status`, native `role_preservation_score` (the per-role mean of
$\min/\max$ multiset similarity), per-role multiset counts, graph size, and
file/LOC. Because every row carries an explicit `roundtrip_status`,
`tools/regenerate_metrics.py:_status()` routes it through the native path,
and `tools/check_metrics_fresh.py` re-derives the
count distribution from the same rows as an anti-laundering gate. METRICS.yaml
reports `role_preservation_score_source: {{ROLE_PRESERVATION_SCORE_SOURCE}}`
with native mean/median **{{MEAN_ROLE_PRESERVATION_SCORE}}** /
**{{MEDIAN_ROLE_PRESERVATION_SCORE}}**, **{{ROLE_PRESERVED_COUNT}}**
role-preserved, **{{STRICT_ISOMORPHISM_COUNT}}** strictly structurally
isomorphic, and **{{DRIFT_COUNT}}** drift targets.

The structural profile makes the role score especially sensitive to
the evidence carried forward. A simple module may expose enough detail in
the existing Markdown tables. For more complex graphs the additional
`cogant-structure-v1` record can retain relative paths, names, async flags
and typed relationships. The verifier selects a mode before scoring. It
does not try alternative profiles until a check passes. Read
`synthesis_mode` when assessing what information each target used.

The runtime-only comparison in @sec:S01-appendix-roundtrip-epsilon tests a
different artifact on the same inputs. Matrix functions and policy helpers
can add nodes. Generated names can trigger the same lexical rules as the
original names. The structural projection deliberately retains declaration
names, so it too shares lexical cues with the first pass. Neither approach
tests whether a human reviewer would assign those roles.

The per-target `scaffolding_fraction` measures the net change in total
hidden-state, observation and action counts relative to the synthesized
total. Changes in different roles can cancel. The statistic cannot tell
whether the same declarations acquired those roles, whether a name
triggered an incorrect match, or whether the same code would execute.
The strict checks add per-symbol roles, directed topology and derived model
evidence [@sanfeliu1983distance; @grohe2024similarity]. The role score
alone still measures symmetric multiset overlap [@wu2018weightedMinhash].

## Semantics-preserving robustness suite

A reviewer's natural threat is that COGANT's role assignment is brittle to
edits that change a program's surface form without changing its behaviour —
the exact failure a keyword-driven rule could exhibit. The
`cogant/evaluation/robustness/` harness measures this directly: for each
semantics-preserving source transform it runs the forward pipeline on a base
fixture and on a transformed copy, then scores role drift with the **same
semantic oracle** the roundtrip evaluator uses
(`cogant.reverse.metrics.compare_role_distributions`). A transform is *robust*
only when **both** the role multiset is preserved (similarity $\geq$ 0.99)
**and** the transformed fixture still imports — the harness subprocess-imports
every transformed module, so a transform that parses but breaks at definition
time (a renamed parameter that orphans a keyword call site, a reordered
`@property`/`@x.setter` pair) is scored BROKEN, not robust. This makes the
transforms genuine behaviour-preserving edits rather than merely
role-multiset-stable ones: `rename_locals` renames only function-local
variables (never parameters, which are visible at keyword call sites), and
`reorder_methods` leaves decorator-coupled method groups in place. The assertions are pinned by
`tests/integration/test_semantic_preservation.py` (which also asserts
importability and a `@property` reordering case), and a negative control
(`drop_half_definitions`) that genuinely removes behaviour must be *detected* by
the oracle, so the suite cannot pass vacuously.

| Transform | Class | Role similarity | Verdict |
|---|---|---:|---|
| `reformat` (AST round-trip / formatting) | semantics-preserving | 1.0000 | ROBUST |
| `insert_comments` (comment + whitespace) | semantics-preserving | 1.0000 | ROBUST |
| `insert_dead_code` (`if False:` blocks) | semantics-preserving | 1.0000 | ROBUST |
| `rename_locals` (local-variable renaming) | semantics-preserving | 1.0000 | ROBUST |
| `reorder_methods` (definition reordering) | semantics-preserving | 1.0000 | ROBUST |
| `swap_if_branches` (equivalent branch rewrite) | semantics-preserving | 1.0000 | ROBUST |
| `outline_first_function` (outlining refactor) | sensitivity probe | 1.0000 | PRESERVED |
| `drop_half_definitions` | **negative control** | < 0.99 | DETECTED |

: Role-preservation and importability under source transforms (`evaluation/robustness/`, exact role-multiset equality + subprocess-import equivalence pinned by `test_semantic_preservation.py`). {#tbl:robustness-transforms}

On the shipped control-positive fixtures, all six semantics-preserving
transforms leave the extracted role multiset **exactly** unchanged: COGANT's
role assignment is robust to formatting, comments, dead code, parameter
renaming, definition reordering, and equivalent branch rewrites, because the
structural translation rules (containment, mutation, read/write edges) carry
the role signal even when keyword cues are perturbed, and the keyword rules
fall back to that structure. The negative control is detected, confirming the
oracle measures real role drift. Two boundaries remain explicit: the suite runs
on in-sample fixtures (it demonstrates *invariance to edits*, not out-of-sample
generalization), and `outline_first_function` is reported as a sensitivity
probe rather than a robustness claim because outlining can, on other code,
introduce a function node that shifts the multiset. Extending the corpus with
held-out repositories and adding cross-language (JS/TS) transform variants
remains future work.

## Summary

The repeatability and provenance gates apply to fixed inputs. Fixpoint
determinism and the $O(V+E)$ Markov-blanket bound concern the recovered
graph. They leave the validity of the assigned roles open. The strict subset
(**{{STRICT_ISOMORPHISM_COUNT}}** of **{{TOTAL_TARGETS}}**) documents
which reconstructed representations preserved the tested invariants. The
fixture selection, available structural evidence and shared extraction
rules limit how far these observations extend to arbitrary Python.
