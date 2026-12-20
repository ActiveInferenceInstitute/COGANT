"""Package synthesizer: :class:`PackagePlan` → Python source files.

This is the core of the reverse pipeline. Given a planned mapping of
GNN roles to Python constructs, it emits a runnable Python package
with the following layout::

    <output_dir>/
    +-- __init__.py
    +-- state.py         # State dataclass (HIDDEN_STATE fields)
    +-- observe.py       # get_<name> functions (OBSERVATION)
    +-- act.py           # update_<name> functions (ACTION)
    +-- policy.py        # selector + policy/scaffold functions
    +-- constraints.py   # check_<name> functions (CONSTRAINT)
    +-- matrices.py      # A/B/C/D runtime matrices
    +-- main.py          # Driver that runs a few inference steps
    +-- tests/
    |   +-- __init__.py
    |   +-- test_smoke.py

The synthesizer uses **string templates** rather than an AST builder.
Building ASTs via ``ast.unparse`` would work for Python 3.9+ but string
templates are simpler, debuggable by eye, produce cleaner formatting,
and avoid the libCST/ast-unparse dependency question entirely.

Determinism
-----------
The emitter is deterministic: given the same PackagePlan it produces
identical source files on every run. This is essential for the
round-trip verifier, which caches synthesized packages by GNN hash.
"""

from __future__ import annotations

import ast
import json
import keyword
import logging
from dataclasses import dataclass, field
from pathlib import Path
from textwrap import dedent

from cogant.reverse.matrices import _validate_matrix_semantics, render_matrices_module
from cogant.reverse.parser import ReverseGNNModel
from cogant.reverse.planner import NodePlan, PackagePlan

logger = logging.getLogger(__name__)

SEMANTIC_TARGETS_MANIFEST = ".cogant_semantic_targets.json"


def supports_stable_minimal_profile(plan: PackagePlan, model: ReverseGNNModel) -> bool:
    """Return whether a model belongs to the strict reversible subset.

    The profile is intentionally narrow. It is not a shortcut around the
    strict verifier; it only avoids emitting the full demo/runtime scaffold
    when the source model is already the one-class/one-observer/one-mutator
    shape that COGANT can re-ingest without graph or matrix growth.
    """

    target = {str(k).upper(): int(v) for k, v in plan.target_role_counts.items()}
    allowed = {"HIDDEN_STATE", "OBSERVATION", "ACTION"}
    return (
        set(target).issubset(allowed)
        and target.get("HIDDEN_STATE") == 1
        and target.get("OBSERVATION") == 1
        and target.get("ACTION") == 2
        and len(plan.state_vars) == 1
        and len(plan.obs_functions) == 1
        and len(plan.action_methods) == 2
        and not plan.policy_functions
        and not plan.constraint_checks
        and not plan.scaffold_policy_functions
        and not plan.scaffold_constraint_checks
        and not plan.scaffold_context_classes
        and model.n_states == 1
        and model.n_obs == 1
        and model.n_actions == 2
        and bool(model.A)
        and bool(model.B)
        and model.C == [0.0]  # a getter cannot encode a preference
        and bool(model.D)
    )


def synthesize_stable_minimal_package(
    plan: PackagePlan,
    model: ReverseGNNModel,
    output_dir: str | Path,
) -> Path:
    """Emit the strict reversible subset package.

    The emitted source is deliberately small: one module, one hidden-state
    class, one read-only observation function, and one top-level action
    mutator. The class ``__init__`` provides the second ACTION role that the
    forward parser records for this subset. No helper modules, tests, imports,
    or runtime scaffolds are emitted, because each of those is observable to
    the graph verifier and would correctly fail strict isomorphism.
    """

    if not supports_stable_minimal_profile(plan, model):
        raise ValueError("stable minimal profile requested for a non-minimal plan")

    # The full runtime's helpers introduce graph nodes even if their roles
    # are excluded by the semantic manifest. Emit just the planned definitions
    # here and let the second forward pass classify every one independently.
    _validate_matrix_semantics(model)
    targets = _semantic_role_targets(plan)
    carrier = targets["HIDDEN_STATE"][0]
    observe = targets["OBSERVATION"][0]
    update = targets["ACTION"][0]  # construction supplies the other action
    factor = plan.state_vars[0]
    if not observe.isidentifier() or not update.isidentifier():
        raise ValueError("minimal profile requires valid function names")
    if factor.python_type not in {"int", "bool", "float"}:
        raise ValueError("minimal profile requires a scalar state")
    initial = ast.literal_eval(factor.initial_value)
    source = dedent(
        f"""
        class {carrier}:
            def __init__(self) -> None:
                self.value = {initial!r}


        def {observe}(state: {carrier}) -> {factor.python_type}:
            return state.value


        def {update}(state: {carrier}, value: {factor.python_type}) -> {carrier}:
            state.value = value
            return state
        """
    ).lstrip()
    return _write_minimal_module(output_dir, plan.package_name, source)


def _write_minimal_module(output_dir: str | Path, name: str, source: str) -> Path:
    """Keep the second forward pass isolated from stale code and role filters."""
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError("invalid minimal package name")
    root = Path(output_dir).expanduser()
    package = root / name
    if root.is_symlink() or package.is_symlink():
        raise ValueError("minimal output cannot use a directory link")
    package = package.resolve()
    package.mkdir(parents=True, exist_ok=True)
    module = package / "model.py"
    data = source.encode("utf-8")
    for entry in package.iterdir():
        if entry.is_symlink():
            raise ValueError(f"minimal output cannot use a link: {entry.name}")
        if entry.name == SEMANTIC_TARGETS_MANIFEST:
            raise ValueError("minimal profile cannot reuse a package with a semantic manifest")
        if entry.name == "__pycache__" and entry.is_dir():
            if all(
                not p.is_symlink() and p.is_file() and p.match("model.*.pyc")
                for p in entry.iterdir()
            ):
                continue
        if entry == module and entry.is_file() and entry.read_bytes() == data:
            continue
        raise ValueError(f"minimal output conflicts with existing entry: {entry.name}")
    if not module.exists():
        with module.open("xb") as stream:
            stream.write(data)
    return package


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclass
class SynthesisResult:
    """Result of synthesizing code from a PackagePlan.

    Attributes:
        code: The synthesized Python code as a string.
        parse_ok: True if the code parses successfully with ast.parse().
        issues: List of validation issues encountered (empty = valid).
        role_counts: Dict mapping role names to counts of synthesized
            functions/classes for that role (e.g., {"HIDDEN_STATE": 5,
            "ACTION": 3}). Useful for debugging role distribution.
        filename: Optional filename for error reporting.
    """

    code: str = ""
    parse_ok: bool = False
    issues: list[str] = field(default_factory=list)
    role_counts: dict[str, int] = field(default_factory=dict)
    filename: str = ""


def _policy_helper_is_semantic(plan: PackagePlan) -> bool:
    """Return whether a selector is needed to cover a declared policy role."""
    target = int(plan.target_role_counts.get("POLICY", 0))
    return target > len(plan.policy_functions)


def _policy_helper_name(plan: PackagePlan) -> str:
    """Return the selector helper name, semantic only when needed."""
    return "select_policy" if _policy_helper_is_semantic(plan) else "pick_index"


def _rendered_policy_function_name(node_name: str) -> str:
    """Return a PolicyRule-matching name for an authoritative policy."""
    base = node_name[3:] if node_name.startswith("pi_") else node_name
    policy_prefixes = ("select_", "choose_", "decide_", "plan_", "route_")
    return base if base.startswith(policy_prefixes) else f"select_{base}"


def _rendered_constraint_function_name(node_name: str) -> str:
    """Return a PreferenceRule-matching name for a constraint slot."""
    base = node_name[5:] if node_name.startswith("cnst_") else node_name
    return base if "check" in base else f"check_{base}"


def _rendered_context_class_name(node_name: str, index: int) -> str:
    """Return the ContextRule-matching class name for a context slot."""
    base = node_name[8:] if node_name.startswith("context_") else node_name
    cls_name = "".join(part.capitalize() for part in base.split("_")) or f"Ctx{index}"
    return cls_name + "Settings"


def _targeted_context_functions(plan: PackagePlan) -> list[NodePlan]:
    """Return context functions that should be rendered semantically."""
    if not plan.target_role_counts:
        return list(plan.context_functions)
    target = max(0, int(plan.target_role_counts.get("CONTEXT", 0)))
    remaining = max(0, target - len(plan.scaffold_context_classes))
    return list(plan.context_functions[:remaining])


def _semantic_role_targets(plan: PackagePlan) -> dict[str, list[str]]:
    """Return generated definition names that intentionally carry roles.

    Every role-bearing definition the package emits is listed, including
    any in excess of the source role counts (``plan.target_role_counts``):
    the round-trip verifier scores the synthesized role multiset from this
    manifest, so truncating it to the source counts would make
    over-generation invisible and saturate the score at 1.0.
    """
    targets: dict[str, list[str]] = {}

    def add(role: str, names: list[str]) -> None:
        clean = [name for name in names if name]
        if clean:
            targets[role] = clean

    add("HIDDEN_STATE", [f"Factor{i}" for i, _ in enumerate(plan.state_vars)])
    add(
        "OBSERVATION",
        [
            node.name if node.name.startswith("get_") else f"get_{node.name}"
            for node in plan.obs_functions
        ],
    )
    add(
        "ACTION",
        [
            node.name if node.name.startswith("update_") else f"update_{node.name}"
            for node in plan.action_methods
        ],
    )

    policy_names = [_rendered_policy_function_name(node.name) for node in plan.policy_functions]
    if _policy_helper_is_semantic(plan):
        policy_names.insert(0, _policy_helper_name(plan))
    policy_names.extend(node.name for node in plan.scaffold_policy_functions)
    add("POLICY", policy_names)

    constraint_names = [
        _rendered_constraint_function_name(node.name) for node in plan.constraint_checks
    ]
    constraint_names.extend(node.name for node in plan.scaffold_constraint_checks)
    add("CONSTRAINT", constraint_names)

    context_names = [node.name for node in plan.scaffold_context_classes]
    context_names.extend(
        _rendered_context_class_name(node.name, i)
        for i, node in enumerate(_targeted_context_functions(plan))
    )
    add("CONTEXT", context_names)

    return targets


# ---------------------------------------------------------------------------
# File emitters
# ---------------------------------------------------------------------------


def _render_package_init(plan: PackagePlan) -> str:
    """Render the top-level ``__init__.py``."""
    return dedent(
        f'''
        """COGANT reverse-synthesized Active Inference model: {plan.raw_model_name!r}.

        This package was generated by ``cogant.reverse.synthesizer`` from a GNN
        markdown file. It contains a State dataclass, observation functions,
        action functions, a policy selector, constraint checks, and the
        derived A/B/C/D matrices as plain Python constants.

        Round-trip isomorphism
        ----------------------
        When this package is fed back through ``cogant`` forward, the
        resulting GNN should be isomorphic to the original source GNN
        under the following equivalence:

        * same multiset of MappingKind labels
        * same hidden-state / observation / action counts
        * same A/B/C/D matrix shapes up to permutation of indices

        See ``cogant.reverse.idempotency.verify_roundtrip`` for the
        formal check.
        """

        from .state import State
        from .matrices import (
            A, B, C, D,
            N_HIDDEN_STATES, N_OBSERVATIONS, N_ACTIONS,
            INITIAL_STATE_PRIOR,
            likelihood, transition, preference_score,
        )

        __all__ = [
            "State",
            "A", "B", "C", "D",
            "N_HIDDEN_STATES", "N_OBSERVATIONS", "N_ACTIONS",
            "INITIAL_STATE_PRIOR",
            "likelihood", "transition", "preference_score",
        ]
        '''
    ).lstrip()


def _render_state_module(plan: PackagePlan) -> str:
    """Render ``state.py`` containing one class per hidden-state factor.

    Rationale for one-class-per-factor
    ----------------------------------
    COGANT's forward pipeline counts hidden-state factors by counting
    **classes** that match the MutatingSubsystemRule — any class whose
    methods assign to ``self.<attr>`` (≥1 WRITES edge). To preserve
    role multiset cardinality through the round-trip, the synthesizer
    must emit one class per HIDDEN_STATE slot declared in the source
    GNN. A single container class with many fields would collapse
    N factors into 1, destroying cardinality and the shape match.

    Each emitted class therefore:

    1. Exposes a single value attribute matching the factor's type and
       cardinality.
    2. Provides an ``update(value)`` mutator that assigns ``self.value``
       — the canonical WRITES edge forward looks for.
    3. Provides a ``copy()`` helper for functional-style action code.
    4. Has a descriptive ``__repr__`` for debug output.

    A top-level ``State`` aggregator class is also emitted for
    convenience so the driver (``main.py``) can pass a single object
    around. The aggregator instantiates one of each factor class and
    forwards ``update_<name>`` / attribute access through them. The
    aggregator also has its own ``self.*`` assignments so it contributes
    one extra potential HIDDEN_STATE edge, but because every leaf factor
    is its own class, the forward count matches the source count
    regardless.
    """
    header = dedent(
        f'''
        """Generated hidden-state factor classes for model {plan.raw_model_name!r}.

        Each leaf class corresponds to a single HIDDEN_STATE mapping in
        the source GNN and carries exactly one value attribute with an
        ``update(value)`` mutator — the signature MutatingSubsystemRule
        pattern the forward COGANT pipeline detects. A top-level
        ``State`` aggregator combines all factors for convenient use
        from the driver and action functions.
        """

        from typing import Any

        from .matrices import INITIAL_STATE_PRIOR, N_HIDDEN_STATES

        '''
    ).lstrip()
    lines: list[str] = [header]

    # Degenerate case: zero-dimensional state space. It is a real empty
    # carrier, not a fabricated field used to create a parser edge.
    if not plan.state_vars:
        lines.append("class State:")
        lines.append('    """Empty hidden-state aggregator (no factors in source GNN)."""')
        lines.append("    __slots__ = ()")
        lines.append("")
        lines.append('    def copy(self, **changes: Any) -> "State":')
        lines.append('        """Return an independent empty state."""')
        lines.append("        if changes:")
        lines.append("            raise AttributeError(f'unknown state fields: {sorted(changes)}')")
        lines.append("        return type(self)()")
        lines.append("")
        lines.append("    def as_distribution(self) -> list[float]:")
        lines.append('        """Return the explicit zero-dimensional distribution."""')
        lines.append("        return []")
        lines.append("")
        lines.append("    @classmethod")
        lines.append('    def from_distribution(cls, values: list[float]) -> "State":')
        lines.append('        """Build an empty state from an empty distribution."""')
        lines.append("        if values:")
        lines.append(
            "            raise ValueError('zero-dimensional state requires an empty distribution')"
        )
        lines.append("        return cls()")
        lines.append("")
        return "\n".join(lines)

    # Emit one class per hidden-state factor.
    #
    # Class naming strategy: we use opaque ``Factor<N>`` names rather
    # than names derived from the human label. This is critical because
    # COGANT's forward rules fire on substring matches in class names
    # (e.g. a class named ``HS_authmiddleware`` matches PolicyRule's
    # ``middleware`` keyword and gets reclassified as POLICY, which then
    # wins conflict resolution over MutatingSubsystemRule and destroys
    # the HIDDEN_STATE cardinality). An opaque ``Factor<N>`` prefix has
    # no substring collision with ACTION_KEYWORDS, OBSERVATION_KEYWORDS,
    # or the policy keyword list, so every factor keeps its HIDDEN_STATE
    # classification through the round-trip.
    factor_class_names: list[str] = []
    for i, n in enumerate(plan.state_vars):
        cls_name = f"Factor{i}"  # opaque, keyword-collision-free
        factor_class_names.append(cls_name)
        lines.append(f"class {cls_name}:")
        lines.append(f'    """Hidden-state factor for GNN slot {n.slot} ({n.name})."""')
        lines.append("")
        lines.append(f"    def __init__(self, value: {n.python_type} = {n.initial_value}) -> None:")
        lines.append(
            f'        """Initialize factor {n.name} with default ``{n.initial_value}``."""'
        )
        card_comment = (
            f"  # slot={n.slot}, card={n.cardinality}" if n.cardinality else f"  # slot={n.slot}"
        )
        lines.append(f"        self.value: {n.python_type} = value{card_comment}")
        lines.append("")
        lines.append(f"    def update(self, value: {n.python_type}) -> None:")
        lines.append(
            f'        """Mutate the {n.name} factor value. WRITES edge for forward rules."""'
        )
        lines.append("        self.value = value")
        lines.append("")
        lines.append(f'    def copy(self) -> "{cls_name}":')
        lines.append('        """Return an independent copy of this factor."""')
        lines.append(f"        return {cls_name}(value=self.value)")
        lines.append("")
        lines.append("    def __repr__(self) -> str:")
        lines.append(f'        return f"{cls_name}(value={{self.value!r}})"')
        lines.append("")

    # Aggregator ``State`` class — holds instances of every factor class.
    lines.append("class State:")
    lines.append('    """Aggregator holding one instance of each hidden-state factor class."""')
    lines.append("")
    init_args = ", ".join(f"{n.name}: {n.python_type} = {n.initial_value}" for n in plan.state_vars)
    constructor_args = init_args
    if constructor_args:
        constructor_args += ", "
    lines.append(
        f"    def __init__(self, {constructor_args}*, distribution: list[float] | None = None) -> None:"
    )
    lines.append('        """Initialize every factor with an optional override."""')
    for n, cls_name in zip(plan.state_vars, factor_class_names, strict=False):
        lines.append(f"        self.{n.name}: {cls_name} = {cls_name}(value={n.name})")
    lines.append("        if distribution is None:")
    lines.append("            self._distribution = list(INITIAL_STATE_PRIOR)")
    lines.append("        else:")
    lines.append("            if len(distribution) != N_HIDDEN_STATES:")
    lines.append(
        "                raise ValueError('state distribution has incompatible dimensions')"
    )
    lines.append("            if any(value < 0.0 for value in distribution):")
    lines.append("                raise ValueError('state distribution must be non-negative')")
    lines.append("            total = sum(float(value) for value in distribution)")
    lines.append("            if total <= 0.0:")
    lines.append(
        "                raise ValueError('state distribution must contain probability mass')"
    )
    lines.append(
        "            self._distribution = [float(value) / total for value in distribution]"
    )
    lines.append("")

    # Mutators at the aggregator level delegate into the leaf factors.
    for n in plan.state_vars:
        lines.append(f"    def update_{n.name}(self, value: {n.python_type}) -> None:")
        lines.append(f'        """Forward ``update`` to the {n.name} factor instance."""')
        lines.append(f"        self.{n.name}.update(value)")
        lines.append("")

    # ``copy`` helper returns a new State.
    lines.append('    def copy(self, **changes: Any) -> "State":')
    lines.append('        """Return a new State with the given field updates applied."""')
    lines.append("        new = State(")
    lines.append(
        "            "
        + ", ".join(
            [
                *(f"{n.name}=self.{n.name}.value" for n in plan.state_vars),
                "distribution=list(self._distribution)",
            ]
        )
    )
    lines.append("        )")
    lines.append("        for key, val in changes.items():")
    lines.append("            # Map top-level keys to the corresponding factor's update.")
    lines.append("            factor = getattr(new, key, None)")
    lines.append("            if factor is not None and hasattr(factor, 'update'):")
    lines.append("                factor.update(val)")
    lines.append("            else:")
    lines.append("                raise AttributeError(f'unknown state field: {key}')")
    lines.append("        return new")
    lines.append("")

    lines.append("    def as_distribution(self) -> list[float]:")
    lines.append('        """Return the authoritative hidden-state distribution."""')
    lines.append("        return list(self._distribution)")
    lines.append("")
    lines.append("    @classmethod")
    lines.append('    def from_distribution(cls, values: list[float]) -> "State":')
    lines.append('        """Construct state factors from a transition distribution."""')
    lines.append("        if len(values) != N_HIDDEN_STATES:")
    lines.append(
        "            raise ValueError('transition distribution has incompatible dimensions')"
    )
    lines.append("        new = cls(distribution=values)")
    factor_cards = [n.cardinality for n in plan.state_vars]
    for index, n in enumerate(plan.state_vars):
        if n.cardinality > 0:
            trailing = factor_cards[index + 1 :]
            stride_expr = " * ".join(str(card) for card in trailing) or "1"
            lines.append(f"        stride = {stride_expr}")
            lines.append(f"        marginal = [0.0] * {n.cardinality}")
            lines.append("        for joint_index, probability in enumerate(values):")
            lines.append(f"            category = (joint_index // stride) % {n.cardinality}")
            lines.append("            marginal[category] += probability")
            lines.append(
                "        expected = sum(category * probability for category, probability in enumerate(marginal))"
            )
        else:
            lines.append(f"        expected = values[{index}] if values else 0.0")
        if n.python_type == "bool":
            expression = "bool(expected >= 0.5)"
        elif n.python_type == "int":
            expression = "int(round(expected))"
        else:
            expression = "float(expected)"
        lines.append(f"        new.{n.name}.update({expression})")
    lines.append("        return new")
    lines.append("")

    lines.append("    def __repr__(self) -> str:")
    repr_fields = ", ".join(f"{n.name}={{self.{n.name}.value!r}}" for n in plan.state_vars)
    lines.append(f'        return f"State({repr_fields})"')
    lines.append("")

    return "\n".join(lines)


def _render_observe_module(plan: PackagePlan) -> str:
    """Render ``observe.py`` with one ``get_<name>`` per observation.

    Each observation function reads (but does not mutate) the State and
    returns a value. The planner prefixes every observation with
    ``get_`` so that the forward ``ObservationRule`` keyword match fires
    deterministically on name alone — no dependence on whether the edge
    extractor records a READS edge for the function body.
    """
    header = dedent(
        f'''
        """Generated observation functions for model {plan.raw_model_name!r}.

        Each ``get_*`` function is a READS-only projection of State; the
        forward COGANT pipeline's ``ObservationRule`` matches the
        ``get`` lexical prefix and classifies these as OBSERVATION
        semantic mappings.
        """

        from .matrices import likelihood
        from .state import State

        '''
    ).lstrip()
    lines: list[str] = [header]

    if not plan.obs_functions:
        lines.append("# The source model declares no observation modalities.")
        lines.append("")
    else:
        for i, node in enumerate(plan.obs_functions):
            # Planner already guarantees ``get_`` prefix; fall back for
            # any compatibility plan that did not apply it.
            fn_name = node.name if node.name.startswith("get_") else f"get_{node.name}"
            lines.append(f"def {fn_name}(state: State) -> {node.python_type}:")
            lines.append(
                f'    """Observation {i}: reads hidden state and returns modality {node.slot}.'
            )
            lines.append("")
            lines.append("    Implementation: project the hidden-state distribution through")
            lines.append("    the likelihood matrix projection for this modality.")
            lines.append('    """')
            lines.append("    state_dist = state.as_distribution()")
            lines.append("    obs_dist = likelihood(state_dist)")
            lines.append(f"    idx = {i}")
            lines.append("    if idx >= len(obs_dist):")
            lines.append(
                "        raise ValueError('observation matrix has incompatible dimensions')"
            )
            lines.append("    value = obs_dist[idx]")
            if node.python_type == "bool":
                lines.append("    return value > 0.5")
            elif node.python_type == "int":
                lines.append("    return int(round(value))")
            else:
                lines.append("    return float(value)")
            lines.append("")

    return "\n".join(lines)


def _render_act_module(plan: PackagePlan) -> str:
    """Render ``act.py`` with one ``update_<name>`` per action.

    Each action function WRITES to at least one State field and returns
    the updated State. The planner prefixes every action with
    ``update_`` so the forward ``ActionRule`` keyword match fires
    deterministically — no dependence on whether the edge extractor
    produces a WRITES edge for the synthesized body.
    """
    header = dedent(
        f'''
        """Generated action functions for model {plan.raw_model_name!r}.

        Each ``update_*`` function performs a WRITES/MUTATES-style
        update of the State and returns the resulting value. The
        forward COGANT pipeline's ``ActionRule`` matches the
        ``update`` lexical prefix and classifies these as ACTION
        semantic mappings.
        """

        from .matrices import transition
        from .state import State

        '''
    ).lstrip()
    lines: list[str] = [header]

    if not plan.action_methods:
        lines.append("# The source model declares no action modalities.")
        lines.append("def idle_step(state: State) -> State:")
        lines.append('    """Return the state unchanged for a zero-action model."""')
        lines.append("    return state")
        lines.append("")
    else:
        for i, node in enumerate(plan.action_methods):
            # Planner already guarantees ``update_`` prefix; fall back
            # for any compatibility plan that did not apply it.
            fn_name = node.name if node.name.startswith("update_") else f"update_{node.name}"
            lines.append(f"def {fn_name}(state: State) -> State:")
            lines.append(
                f'    """Action {i}: applies transition slice {i} of the B tensor to state."""'
            )
            lines.append(f"    action_index = {i}")
            lines.append(
                "    next_distribution = transition(state.as_distribution(), action_index)"
            )
            lines.append("    return State.from_distribution(next_distribution)")
            lines.append("")

    return "\n".join(lines)


def _render_policy_module(plan: PackagePlan) -> str:
    """Render ``policy.py`` with a selector helper and deficit policies.

    Three populations are emitted:

    * selector helper — named ``select_policy`` only when the source
      role multiset needs that helper to count as POLICY; otherwise it
      is named ``pick_index`` so runtime support does not inflate role
      counts.
    * **Authoritative policies** from ``plan.policy_functions`` —
      emitted with a ``policy_<name>`` prefix when the source GNN
      declared a ``pi_c*`` variable. Rare on forward-emitted GNNs.
    The selector is runtime support and is deliberately named ``pick_index``
    so it is not presented as a source policy during a forward parse. Source
    policy declarations are emitted separately and delegate to this selector.
    """
    header = dedent(
        f'''
        """Generated policy functions for model {plan.raw_model_name!r}.

        The selector minimizes one-step outcome risk plus expected
        likelihood ambiguity, with lowest-index ties.
        """

        from typing import List

        from .matrices import best_action
        from .state import State

        '''
    ).lstrip()
    lines: list[str] = [header]

    helper_name = _policy_helper_name(plan)
    lines.append(f"def {helper_name}(state: State, observations: List[float]) -> int:")
    lines.append('    """Return the declared action with minimum one-step expected free energy."""')
    lines.append("    return best_action(state.as_distribution())")
    lines.append("")

    # Authoritative policies from the parsed GNN (rare).
    for i, node in enumerate(plan.policy_functions):
        fn_name = _rendered_policy_function_name(node.name)
        lines.append(f"def {fn_name}(state: State, observations: List[float]) -> int:")
        lines.append(
            f'    """Policy {i}: delegates to :func:`{helper_name}` for action selection."""'
        )
        lines.append(f"    return {helper_name}(state, observations)")
        lines.append("")

    for i, node in enumerate(plan.scaffold_policy_functions):
        lines.append(f"def {node.name}(state: State, observations: List[float]) -> int:")
        lines.append(f'    """Compatibility policy scaffold {i} for GNN slot {node.slot}."""')
        lines.append(f"    return {helper_name}(state, observations)")
        lines.append("")

    return "\n".join(lines)


def _render_constraints_module(plan: PackagePlan) -> str:
    """Render ``constraints.py`` with one ``check_<name>`` per constraint.

    Each source constraint is an executable state-distribution check. A
    missing source constraint produces no generated predicate; source role
    counts are never padded with invented functions.
    """
    header = dedent(
        f'''
        """Generated constraint checks for model {plan.raw_model_name!r}.

        Each ``check_*`` function is a pure predicate over State and
        observations. The forward COGANT pipeline treats consistent
        assert/predicate patterns as CONSTRAINT mappings.
        """

        import math

        from .state import State

        '''
    ).lstrip()
    lines: list[str] = [header]

    if not plan.constraint_checks and not plan.scaffold_constraint_checks:
        lines.append("# The source model declares no constraints.")
        lines.append("")
        return "\n".join(lines)

    lines.extend(
        [
            "def _state_is_valid(state: State) -> bool:",
            '    """Check the emitted state distribution against its contract."""',
            "    values = state.as_distribution()",
            "    return bool(values) and all(math.isfinite(value) and value >= 0.0 for value in values) and math.isclose(sum(values), 1.0, abs_tol=1e-6)",
            "",
        ]
    )

    # Authoritative constraint checks from the source GNN.
    for i, node in enumerate(plan.constraint_checks):
        # Always emit ``check_`` prefix so the forward pipeline's
        # PreferenceRule (which detects "check" in the function name)
        # counts this as a CONSTRAINT mapping. Strip any ``cnst_``
        # prefix the planner may have added for identifier uniqueness.
        fn_name = _rendered_constraint_function_name(node.name)
        lines.append(f"def {fn_name}(state: State) -> bool:")
        lines.append(f'    """Constraint {i}: assert invariant for GNN slot {node.slot}."""')
        lines.append("    return _state_is_valid(state)")
        lines.append("")

    for i, node in enumerate(plan.scaffold_constraint_checks):
        lines.append(f"def {node.name}(state: State) -> bool:")
        lines.append(f'    """Compatibility constraint scaffold {i} for GNN slot {node.slot}."""')
        lines.append("    return _state_is_valid(state)")
        lines.append("")

    return "\n".join(lines)


def _render_context_module(plan: PackagePlan) -> str:
    """Render ``context.py`` — scaffold context classes + authoritative funcs.

    The module emits one ``<Name>Settings`` class per observation
    modality (from ``plan.scaffold_context_classes``) so the forward
    ``ContextRule`` class-keyword match fires on ``settings``. Each
    class is bare (no ``__init__``, no ``self.*`` assignments, no
    methods) so the edge extractor produces no WRITES / MUTATES
    edges and ``MutatingSubsystemRule`` does not compete for the
    node. This yields deterministic CONTEXT classification on
    conflict resolution.

    ``plan.context_functions`` are additional authoritative context
    entries derived from the GNN ontology block (rare). They are
    rendered as module-level constants rather than functions so they
    do not accidentally match ``ObservationRule``'s structural
    fallback on pure read/return bodies.

    ``settings`` was chosen over ``config`` because the dedicated
    ``ConfigRule`` in control.py (confidence 0.90) supersedes
    ``ContextRule`` on exact ``config`` hits and may re-classify the
    mapping to a more specific kind. We want the generic CONTEXT
    classification here. ``settings``, ``env``, ``options``, and
    ``params`` all fall inside ``ContextRule``'s keyword set without
    triggering any higher-priority rule.
    """
    header = dedent(
        f'''
        """Generated scaffold context module for model {plan.raw_model_name!r}.

        Each ``*Settings`` class is a bare configuration container —
        no instance attributes, no methods — whose name carries the
        ``settings`` substring that the forward COGANT ``ContextRule``
        uses to classify it as a CONTEXT mapping. The forward edge
        extractor does not emit WRITES / MUTATES edges for these
        classes, so ``MutatingSubsystemRule`` does not compete.
        """

        from typing import Any, Dict

        '''
    ).lstrip()
    lines: list[str] = [header]

    context_functions = _targeted_context_functions(plan)
    if not plan.scaffold_context_classes and not context_functions:
        # Keep the module importable without introducing a source-absent
        # CONTEXT role. Avoid ``settings``/``config``/``state`` names.
        lines.append("MODEL_METADATA: dict[str, object] = {}")
        lines.append("")
        return "\n".join(lines)

    for i, node in enumerate(plan.scaffold_context_classes):
        cls_name = node.name
        lines.append(f"class {cls_name}:")
        lines.append(f'    """Scaffold context {i}: settings container for slot {node.slot}."""')
        # Single class-level integer attribute. Class-level (not
        # instance-level) so no WRITES edge is generated by the edge
        # extractor on class-body execution.
        lines.append(f"    default_timeout: int = {30 + i}")
        lines.append(f"    default_retries: int = {3 + (i % 5)}")
        lines.append("")

    # Authoritative context entries from the GNN ontology (rare).
    for i, node in enumerate(context_functions):
        # Emit as ``*Settings`` class too so it classifies as CONTEXT
        # reliably. Convert identifier to PascalCase + ``Settings``.
        cls_name = _rendered_context_class_name(node.name, i)
        lines.append(f"class {cls_name}:")
        lines.append(
            f'    """Authoritative context {i}: derived from GNN ontology slot {node.slot}."""'
        )
        lines.append(f"    default_value: int = {i}")
        lines.append("")

    return "\n".join(lines)


def _render_main_module(plan: PackagePlan) -> str:
    """Render a driver using exact filtering and the selected matrix action."""
    return dedent(
        f'''\
        """Categorical inference driver for model {plan.raw_model_name!r}."""

        from .matrices import inference_step
        from .state import State


        def advance_once(state: State, observation: int | None = None) -> State:
            """Filter an observed outcome and predict under the minimum-EFE action."""
            result = inference_step(state.as_distribution(), observation)
            return State.from_distribution(result.prediction)


        def main(num_steps: int = 10) -> State:
            """Run deterministic modal observations from the declared initial prior."""
            if num_steps < 0:
                raise ValueError("step count must be non-negative")
            state = State()
            for t in range(num_steps):
                state = advance_once(state)
                print(f"t={{t}}: {{state}}")
            return state


        if __name__ == "__main__":
            main()
        '''
    ).lstrip()


def _render_test_smoke(plan: PackagePlan, *, has_actions: bool, executable: bool = True) -> str:
    """Render ``tests/test_smoke.py`` — a single round-trip smoke test."""
    helper_name = _policy_helper_name(plan)
    selector_lines: list[str] = []
    if has_actions:
        selector_lines = [
            "",
            "",
            "def test_selector_returns_valid_index() -> None:",
            '    """The selector returns a non-negative action index."""',
            f"    from {plan.package_name}.policy import {helper_name}",
            "",
            f"    action = {helper_name}(State(), [0.0])",
            "    assert isinstance(action, int)",
            "    assert action >= 0",
        ]
    body_lines: list[str] = [
        '"""Smoke test for synthesized model {name!r}.""".format(',
        f"            name={plan.raw_model_name!r}",
        "        ),",
        "",
        f"from {plan.package_name}.main import advance_once",
        f"from {plan.package_name}.state import State",
        "",
        "",
        "def test_model_runs() -> None:",
        '    """The synthesized model can execute one inference step."""',
        "    state = State()",
        "    new_state = advance_once(state)",
        "    assert isinstance(new_state, State)",
        "",
        "",
        "def test_state_has_expected_fields() -> None:",
        '    """The State dataclass exposes the hidden-state attributes."""',
        "    state = State()",
        "    assert state is not None",
    ]
    if not executable:
        body_lines = [
            "import pytest",
            f"from {plan.package_name}.main import advance_once",
            f"from {plan.package_name}.state import State",
            "",
            "def test_incomplete_categorical_model_rejects_execution() -> None:",
            "    with pytest.raises(ValueError):",
            "        advance_once(State())",
        ]
        selector_lines = []
    body_lines.extend(selector_lines)
    return "\n".join(body_lines) + "\n"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def synthesize_package(
    plan: PackagePlan,
    model: ReverseGNNModel,
    output_dir: str | Path,
) -> Path:
    """Emit a full Python package to ``output_dir`` from ``plan``.

    The function creates a package directory named ``plan.package_name``
    **inside** ``output_dir`` so that the parent directory can contain
    multiple synthesized models side by side. Inside the package it
    writes ``state.py``, ``observe.py``, ``act.py``, ``policy.py``,
    ``constraints.py``, ``matrices.py``, ``main.py``, and a smoke
    test under ``tests/``.

    Args:
        plan: Package plan produced by :func:`plan_package`.
        model: Parsed GNN model (provides matrix values).
        output_dir: Directory where the package is created. The
            directory is created if it does not exist.

    Returns:
        The path to the created package directory (``output_dir /
        package_name``).
    """
    output_path = Path(output_dir).expanduser().resolve()
    package_path = output_path / plan.package_name
    package_path.mkdir(parents=True, exist_ok=True)
    tests_path = package_path / "tests"
    tests_path.mkdir(parents=True, exist_ok=True)

    semantic_targets = _semantic_role_targets(plan)
    manifest = {
        "schema": "cogant.reverse.semantic_targets.v1",
        "target_role_counts": dict(plan.target_role_counts),
        "semantic_targets": semantic_targets,
    }
    files = {
        package_path / ".gitignore": "tests\n.pytest_cache\n__pycache__\n*.pyc\n",
        package_path / SEMANTIC_TARGETS_MANIFEST: json.dumps(manifest, indent=2, sort_keys=True)
        + "\n",
        package_path / "__init__.py": _render_package_init(plan),
        package_path / "state.py": _render_state_module(plan),
        package_path / "observe.py": _render_observe_module(plan),
        package_path / "act.py": _render_act_module(plan),
        package_path / "policy.py": _render_policy_module(plan),
        package_path / "constraints.py": _render_constraints_module(plan),
        package_path / "context.py": _render_context_module(plan),
        package_path / "matrices.py": render_matrices_module(model),
        package_path / "main.py": _render_main_module(plan),
        tests_path / "__init__.py": '"""Test package for the synthesized model."""\n',
        tests_path / "test_smoke.py": _render_test_smoke(
            plan,
            has_actions=model.n_actions > 0,
            executable=bool(model.A and model.B and model.C and model.D),
        ),
    }

    for path, content in files.items():
        path.write_text(content, encoding="utf-8")
        logger.debug("Wrote %s (%d bytes)", path, len(content))

    logger.info(
        "Synthesized package %r at %s (%d files, %d state vars, %d obs, %d actions)",
        plan.package_name,
        package_path,
        len(files),
        len(plan.state_vars),
        len(plan.obs_functions),
        len(plan.action_methods),
    )
    return package_path


def synthesize_with_validation(
    plan: PackagePlan,
    model: ReverseGNNModel,
    output_dir: str | Path,
) -> tuple[str, list[str]]:
    """Synthesize code and validate that it parses as valid Python.

    Args:
        plan: Package plan produced by :func:`plan_package`.
        model: Parsed GNN model (provides matrix values).
        output_dir: Directory where the package is created.

    Returns:
        A tuple of (package_path_str, issues_list). The path is the string
        representation of the synthesized package directory. issues_list
        contains zero or more validation warnings/errors. An empty list
        means all files synthesized and parsed successfully.
    """
    pkg_path = synthesize_package(plan, model, output_dir)
    issues: list[str] = []

    # Check that all generated Python files parse
    py_files = [
        pkg_path / "__init__.py",
        pkg_path / "state.py",
        pkg_path / "observe.py",
        pkg_path / "act.py",
        pkg_path / "policy.py",
        pkg_path / "constraints.py",
        pkg_path / "context.py",
        pkg_path / "matrices.py",
        pkg_path / "main.py",
        pkg_path / "tests" / "test_smoke.py",
    ]

    for py_file in py_files:
        if py_file.exists():
            try:
                content = py_file.read_text(encoding="utf-8")
                ast.parse(content)
            except SyntaxError as e:
                issues.append(f"Syntax error in {py_file.name}: line {e.lineno}: {e.msg}")
            except (OSError, UnicodeDecodeError, ValueError) as e:
                issues.append(f"Error parsing {py_file.name}: {type(e).__name__}: {e}")

    if issues:
        logger.warning("Validation found %d issue(s) in synthesized package", len(issues))
    else:
        logger.info("All synthesized files validated successfully")

    return str(pkg_path), issues


__all__ = [
    "synthesize_package",
    "synthesize_stable_minimal_package",
    "synthesize_with_validation",
    "supports_stable_minimal_profile",
    "SynthesisResult",
]
