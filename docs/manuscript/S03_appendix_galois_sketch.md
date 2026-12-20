# Appendix C — Galois-Style Comparison Sketch {#sec:S03-appendix-galois-sketch}

This appendix gives the formal statement and argument sketch for the ε-approximate
Galois-style comparison between typed Python program graphs and **GNN** bundles in the **Generalized Notation Notation** sense (Active Inference Institute structured notation; not graph neural networks). The informal version appears in @sec:08-03-lenses-and-synthesis. The statement is deliberately scoped to the preorder quotients measured by the evaluator; it is not a claim that the unrestricted implementation forms a proven categorical adjunction.

### Categories {#sec:S03-categories}

Let **Prog** be the comparison category whose objects are typed Python program graphs
`G = (V, E, λ_V, λ_E, τ)` in the sense of @sec:02-01-program-graph ({{NODE_KIND_COUNT}} node kinds, {{EDGE_KIND_COUNT}}
edge kinds in the shipped schema; the Python front end emits a subset) and whose morphisms are graph homomorphisms that preserve node
and edge labels. Let **GNN** be the analogous comparison category whose objects are current upstream GNN release artifacts
(the Markdown sections `StateSpaceBlock`, `Connections`,
`InitialParameterization`, `Equations`, `ActInfOntologyAnnotation`, plus the
A/B/C/D matrices) and whose morphisms are role-preserving bundle embeddings.

For repository roundtrips the comparison must also specify which structural
evidence travels with the bundle. Existing COGANT Markdown tables can identify
some simple modules. The optional `cogant-structure-v1` record preserves typed
links and declaration identities when the display tables are insufficient.
This extension belongs to the COGANT representation. Conclusions about that
representation do not automatically apply to the upstream GNN sections alone.

Write `G ≤_Prog G'` when the nodes and edges of `G` form a subset of those
of `G'` and the shared labels agree. Write `M ≤_GNN M'` when each section
of `M` is included in the corresponding section of `M'` and matrix dimensions
and provenance match on shared entries. These orders let us state the
conjecture below. Monotonicity of the full implementation remains open.

### Forward and reverse maps {#sec:S03-forward-reverse-functors}

For a fixed comparison profile, use the following maps.

> **F : Prog → GNN** extracts the static graph, proposes roles and compiles
> the model. In the repository experiment the resulting Markdown also
> contains the structural evidence described above. The forward export
> includes `gnn_package/model.gnn.md` and derived A/B/C/D matrices.
>
> **R : GNN → Prog** synthesizes Python and extracts its graph afresh.
> The structural profile analyses the projected declarations. The
> runtime-only comparison analyses the runtime package produced by
> `parse_gnn → plan_package → synthesize_package`.

The two choices of `R` can produce different graphs from the same model.
Conflict resolution can also replace a mapping when evidence changes.
A score on one composition measures that composition only.

### Role multiset map {#sec:S03-role-multiset-functor}

Define the role-multiset map **ρ : Prog → Mset(Roles)** that sends a
program graph `G` to the multiset of Active Inference roles assigned to its
nodes by the translate engine, where
`Roles = {HIDDEN_STATE, OBSERVATION, ACTION, POLICY, PREFERENCE, CONSTRAINT, CONTEXT}`.
Extend `ρ` to **GNN → Mset(Roles)** by counting the declarations in each
role-tagged section of a GNN bundle (`StateSpaceBlock` → HIDDEN\_STATE,
observation modalities → OBSERVATION, control states → ACTION, etc.).
The measured comparison uses the roles that the forward extractor assigns
on each pass. Counting Markdown rows is insufficient because compilation
can expand a mapping or merge channels. The PREFERENCE role is included in `Roles`
because the GNN `Preferences/Constraints` section can record explicit preferences while the
shipped source-code rule set usually emits validator/test evidence as CONSTRAINT mappings;
@def:translation-rule lists the mapping-kind alphabet that contains all Active Inference
roles.
The role multiset is a deliberately low-dimensional quotient of the program
graph. It is not a replacement for label-preserving graph kernels such as the
Weisfeiler-Lehman family [@shervashidze2011weisfeiler]; instead, it is the
invariant that the current reverse synthesizer is designed to preserve.
The implemented score averages `min(a,b)/max(a,b)` across role counts, making it
closer to a macro-averaged per-role min/max multiset similarity than to recall
[@wu2018weightedMinhash].
The wider space of graph-similarity and graph-distance measures this role quotient sits
beneath --- the different ways of quantifying how similar or distant two graphs are --- is
surveyed by Grohe [@grohe2024similarity], with graph edit distance as a
canonical distance family for attributed relational graphs
[@sanfeliu1983distance]; the distinction COGANT relies on between *exact*
graph isomorphism and the weaker, role-level similarity that the `STRUCTURALLY_ISOMORPHIC` /
`ROLE_PRESERVED` status vocabulary encodes lives within that space.
The program graph may omit distinctions that matter at runtime. An exact
match after extraction therefore leaves behaviour outside the measured
claim. @sec:08-05-threats-to-validity describes this boundary.

### Adjunction (approximate) {#sec:S03-approximate-adjunction}

#### Conjecture: Approximate Galois-style comparison {#conj:approximate-galois}

> **Status.** This remains a **conjecture** on a restricted role quotient.
> The implementation measures a necessary consistency check on sampled
> roundtrips. It does not evaluate both inequalities on arbitrary pairs.

The proposed comparison relates `F(G) ≤_GNN M` and `G ≤_Prog R(M)` up
to a discrepancy in measured role counts. In the experiment `M = F(G)`,
so only the roundtrip of that specific model is observed. One can summarize
the empirical shortfall on a fixed set of nonempty role comparisons by

> `ε_worst = max_G (1 − multiset_sim(ρ(G), ρ(R(F(G)))))`.

The maximum depends on the corpus, profile, rule set and revision. A low
value alone cannot verify an adjunction. For example, adding a runtime
helper can change graph topology without adding a role. Conversely,
preserving a typed edge can be insufficient to preserve a role if the rule
also tests a name. The algorithm checks those dimensions independently.

### Role-preservation bound {#sec:S03-role-preservation-theorem}

#### Empirical invariant: Bounded role-preservation gap {#inv:bounded-role-preservation-gap}

> **Scope.** The count bound is a consequence of the score definition on
> the measured multiset pair. It makes no prediction about an unseen program.

For each role present in either multiset, write $a_r$ and $b_r$ for the
respective counts. With $k$ roles in this union and $k>0$, the exact
shortfall is

$$
1-s_{\mathrm{role}} = \frac{1}{k}\sum_r
\frac{|a_r-b_r|}{\max(a_r,b_r)}.
$$

Each summand is between zero and one. The shortfall vanishes precisely
when all counts match. Under the special assumption that the generator
only adds $\mathrm{scaffold}_r$ instances, this term reduces to
$\mathrm{scaffold}_r/(a_r+\mathrm{scaffold}_r)$. In general the generator
can lose roles too. There is no assumption of an error that vanishes
with program size.

A different comparison uses the Jensen–Shannon distance between normalized
role distributions [@lin1991divergence]. Doubling every role count leaves
that distribution unchanged and lowers every per-role ratio. This shows
why a bound on normalized distributions cannot substitute for the actual
count comparison. The [per-target ledger](../../cogant/evaluation/dataset/roundtrip_results.jsonl)
reports the latter.

### Role-preservation threshold and strict invariant tier {#sec:S03-role-preservation-threshold}

#### Proposition: Role-preservation threshold {#prop:role-preservation-threshold}

For a completed comparison with a nonempty role union, meeting
`s_role >= {{THRESHOLD_ROLE_PRESERVED}}` is equivalent to the mean
fractional shortfall above being at most `1 − {{THRESHOLD_ROLE_PRESERVED}}`.

**Proof.** Subtract both sides of the score threshold from one and apply
the preceding identity. The condition bounds the mean. Individual roles
can still fall below the threshold. ∎

The native ledger records **{{STRICT_ISOMORPHISM_COUNT}}** strict matches
among **{{TOTAL_TARGETS}}** targets. The [status table](../../cogant/evaluation/dataset/roundtrip_results.jsonl)
also records failure diagnostics. A strict repository match requires exact
nonempty role counts, agreement by symbol and the graph and model checks in
@sec:S01-appendix-roundtrip-epsilon. A match on these invariants does
not establish an exact lens.

**Interpreting scaffolding.** The `scaffolding_fraction` field in
`METRICS.yaml` is the difference between synthesized and original totals
for hidden states, observations and actions, divided by the synthesized
total when positive. With zero synthesized total it reports zero. That
signed statistic can hide compensating changes and does not estimate how
many individual roles came from scaffolding. Read the role deltas and
`synthesis_mode` before interpreting it (@sec:08-05-threats-to-validity).
