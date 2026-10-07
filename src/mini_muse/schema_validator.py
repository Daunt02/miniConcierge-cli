"""Decision-schema conformance validator for miniMuse.SpeedMode (SPEEDMODE-S2).

Enforces the S1 decision-schema contract
(MINIMUSE-SPEEDMODE-DECISION-SCHEMA-CONTRACT.md, section 1 decision schema
format and section 6 conformance invariants) at declaration time.

The validator is control-plane only: it judges schema conformance and nothing
else. It never authorizes anything, never executes anything, and never mints
scope. Fail-closed: any rule failure -> the schema is REJECTED (not
presentable). A schema that cannot be proven conformant is not presentable.

Input shape (plain dicts/lists), either::

    {"decisions": [decision, ...]}

or a bare list of decision mappings::

    [decision, ...]

where each decision follows the S1 contract section 1.1::

    {
        "decision_id": "target-device",   # required, non-empty, unique
        "prompt": "Target?",              # the question, as authored
        "options": [                      # required, 2-5 entries
            {"option_id": "A", "label": "iPhone 14"},
            ...
        ],
        "default_option": "A",            # optional; null/absent = none
        "depends_on": ["other-id"],       # optional; must resolve + be acyclic
        "clarification_required": False,  # optional; boolean when present
        "authorization_action": False,    # optional; boolean when present
    }

Conventions: a flag key present with value None is treated as absent (unset).
An empty decisions list is vacuously conformant -- there is no rule requiring
a minimum decision count.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

#: Rule evaluation order. ``rules_passed`` / ``rules_failed`` on the report
#: follow this order.
RULE_ORDER: Tuple[str, ...] = (
    "schema-shape",
    "stable-ids",
    "option-count",
    "option-id-unique",
    "default-in-options",
    "depends-on-resolves",
    "depends-on-acyclic",
    "flags-boolean",
)

_FLAG_FIELDS: Tuple[str, ...] = ("clarification_required", "authorization_action")


@dataclass(frozen=True)
class RuleFailure:
    """One failed conformance rule."""

    rule: str
    decision_id: Optional[str]
    detail: str


@dataclass(frozen=True)
class ConformanceReport:
    """Result of validating one decision schema. Immutable."""

    failures: Tuple[RuleFailure, ...] = ()
    decisions_checked: int = 0

    @property
    def conformant(self) -> bool:
        """True only when zero rules failed. Fail-closed by construction."""
        return not self.failures

    @property
    def verdict(self) -> str:
        """PRESENTABLE iff conformant, otherwise REJECTED. Never anything else."""
        return "PRESENTABLE" if self.conformant else "REJECTED"

    @property
    def rules_failed(self) -> Tuple[str, ...]:
        seen: List[str] = []
        for failure in self.failures:
            if failure.rule not in seen:
                seen.append(failure.rule)
        return tuple(r for r in RULE_ORDER if r in seen)

    @property
    def rules_passed(self) -> Tuple[str, ...]:
        failed = set(self.rules_failed)
        return tuple(r for r in RULE_ORDER if r not in failed)


def _is_non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _find_cycles(adjacency: Mapping[str, Tuple[str, ...]]) -> List[Tuple[str, ...]]:
    """Return one node-cycle per strongly-connected loop found (DFS)."""
    cycles: List[Tuple[str, ...]] = []
    color: Dict[str, int] = {}  # 0=unvisited, 1=in-stack, 2=done
    stack: List[str] = []

    def visit(node: str) -> None:
        color[node] = 1
        stack.append(node)
        for target in adjacency.get(node, ()):
            state = color.get(target, 0)
            if state == 1:
                loop = tuple(stack[stack.index(target):] + [target])
                if loop not in cycles:
                    cycles.append(loop)
            elif state == 0:
                visit(target)
        stack.pop()
        color[node] = 2

    for node in adjacency:
        if color.get(node, 0) == 0:
            visit(node)
    return cycles


def validate_schema(schema: Any) -> ConformanceReport:
    """Validate a miniMission decision schema against the S1 contract.

    Never raises on malformed input: anything that cannot be proven
    conformant is reported REJECTED with specific reasons (fail-closed).
    """
    failures: List[RuleFailure] = []

    if isinstance(schema, Mapping):
        raw = schema.get("decisions")
    elif isinstance(schema, Sequence) and not isinstance(schema, (str, bytes)):
        raw = schema
    else:
        raw = None

    if (
        raw is None
        or isinstance(raw, (str, bytes))
        or not isinstance(raw, Sequence)
    ):
        failures.append(
            RuleFailure(
                "schema-shape",
                None,
                "schema must be a mapping with a 'decisions' list or a "
                "list of decision mappings",
            )
        )
        return ConformanceReport(failures=tuple(failures), decisions_checked=0)

    decisions: List[Any] = list(raw)

    # --- stable-ids: decisions are mappings with non-empty unique ids --------
    indexed: List[Tuple[int, Mapping[str, Any]]] = []
    id_occurrences: Dict[str, List[int]] = {}
    for index, decision in enumerate(decisions):
        if not isinstance(decision, Mapping):
            failures.append(
                RuleFailure(
                    "stable-ids",
                    None,
                    "decision at index %d is not a mapping" % index,
                )
            )
            continue
        indexed.append((index, decision))
        decision_id = decision.get("decision_id")
        if _is_non_empty_str(decision_id):
            id_occurrences.setdefault(decision_id, []).append(index)
        else:
            failures.append(
                RuleFailure(
                    "stable-ids",
                    None,
                    "decision at index %d has no non-empty string "
                    "decision_id" % index,
                )
            )
    for decision_id, occurrences in id_occurrences.items():
        if len(occurrences) > 1:
            failures.append(
                RuleFailure(
                    "stable-ids",
                    decision_id,
                    "decision_id %r declared %d times; decision_ids must be "
                    "unique within the mission" % (decision_id, len(occurrences)),
                )
            )
    declared_ids = set(id_occurrences)

    # --- per-decision rules ---------------------------------------------------
    edges: Dict[str, List[str]] = {}
    for _index, decision in indexed:
        raw_id = decision.get("decision_id")
        decision_id: Optional[str] = raw_id if _is_non_empty_str(raw_id) else None

        # option-count: options must be a list of 2-5 entries
        options = decision.get("options")
        option_list: List[Any] = []
        options_are_list = isinstance(options, Sequence) and not isinstance(
            options, (str, bytes)
        )
        if not options_are_list:
            failures.append(
                RuleFailure(
                    "option-count",
                    decision_id,
                    "options must be a list of 2-5 option mappings",
                )
            )
        else:
            option_list = list(options)
            if not 2 <= len(option_list) <= 5:
                failures.append(
                    RuleFailure(
                        "option-count",
                        decision_id,
                        "decision has %d options; the contract requires 2-5"
                        % len(option_list),
                    )
                )

        # stable-ids + option-id-unique: options are mappings with non-empty
        # unique option_ids
        seen_option_ids: Dict[str, int] = {}
        for opt_index, option in enumerate(option_list):
            if not isinstance(option, Mapping):
                failures.append(
                    RuleFailure(
                        "stable-ids",
                        decision_id,
                        "option at index %d is not a mapping" % opt_index,
                    )
                )
                continue
            option_id = option.get("option_id")
            if not _is_non_empty_str(option_id):
                failures.append(
                    RuleFailure(
                        "stable-ids",
                        decision_id,
                        "option at index %d has no non-empty string "
                        "option_id" % opt_index,
                    )
                )
                continue
            seen_option_ids[option_id] = seen_option_ids.get(option_id, 0) + 1
        for option_id, count in seen_option_ids.items():
            if count > 1:
                failures.append(
                    RuleFailure(
                        "option-id-unique",
                        decision_id,
                        "option_id %r declared %d times within the decision; "
                        "option_ids must be unique per decision"
                        % (option_id, count),
                    )
                )

        # default-in-options: default, when present, names a declared option
        if "default_option" in decision and decision["default_option"] is not None:
            default = decision["default_option"]
            if not isinstance(default, str) or default not in seen_option_ids:
                failures.append(
                    RuleFailure(
                        "default-in-options",
                        decision_id,
                        "default_option %r is not one of the declared "
                        "option_ids %s" % (default, sorted(seen_option_ids)),
                    )
                )

        # depends-on-resolves: refs are non-empty strings resolving to declared ids
        depends_on = decision.get("depends_on", [])
        if depends_on is None:
            depends_on = []
        targets: List[str] = []
        if not isinstance(depends_on, Sequence) or isinstance(
            depends_on, (str, bytes)
        ):
            failures.append(
                RuleFailure(
                    "depends-on-resolves",
                    decision_id,
                    "depends_on must be a list of decision_id strings",
                )
            )
        else:
            for dep in depends_on:
                if not _is_non_empty_str(dep):
                    failures.append(
                        RuleFailure(
                            "depends-on-resolves",
                            decision_id,
                            "depends_on entry %r is not a non-empty "
                            "decision_id string" % (dep,),
                        )
                    )
                elif dep not in declared_ids:
                    failures.append(
                        RuleFailure(
                            "depends-on-resolves",
                            decision_id,
                            "depends_on %r does not resolve to a declared "
                            "decision_id" % (dep,),
                        )
                    )
                else:
                    targets.append(dep)
        if decision_id is not None:
            edges[decision_id] = targets

        # flags-boolean: flags, when present and not None, are exactly bool
        for flag in _FLAG_FIELDS:
            if flag in decision and decision[flag] is not None:
                if type(decision[flag]) is not bool:
                    failures.append(
                        RuleFailure(
                            "flags-boolean",
                            decision_id,
                            "%s must be a boolean when present, got %s"
                            % (flag, type(decision[flag]).__name__),
                        )
                    )

    # --- depends-on-acyclic: resolvable edges must form a DAG ----------------
    adjacency = {node: tuple(targets) for node, targets in edges.items()}
    for cycle in _find_cycles(adjacency):
        failures.append(
            RuleFailure(
                "depends-on-acyclic",
                cycle[0],
                "depends_on cycle detected: %s; depends_on must form a DAG"
                % " -> ".join(cycle),
            )
        )

    return ConformanceReport(
        failures=tuple(failures), decisions_checked=len(indexed)
    )
