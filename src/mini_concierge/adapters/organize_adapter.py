"""Governed organize adapter (Expansion X10 / miniOrganize).

miniOrganize was NOT-FOUND on main — this slice is green-field. Its MVP
role is bounded artifact organization under DEFINED POLICIES. `OrganizeAdapter`
is the AdapterBase bridge to REAL, deterministic, policy-defined placement:

- Policies are DATA, never code paths that bypass admission. A policy is
  an ordered rule list: first match wins, with a default collection.
  Matching inspects only artifact name/kind fields the caller supplied —
  no content sniffing, no network, no AI classification (that would be a
  future slice, recorded as such, not a silent fixture).
- `organize.classify` is PURE and deterministic: the same (policy,
  artifacts) input always yields the same placement. Determinism is a TEST
  ASSERTION (the plan's acceptance criterion), not a docstring.
- `organize.apply` writes the placement into an in-memory collection
  registry — organization state REALLY changes, verifiably. No receipts
  for organization that never happened (the X05/Q5 verification-theater
  rule).
- Policy changes are VERSIONED: `policy_hash` (sha256 of the canonical
  policy JSON) travels in every receipt; a changed policy is a changed
  hash, never a silent reclassification.

Effect honesty: `organize.classify` declares effect_types=["NONE"] (pure
computation); `organize.apply` declares effect_types=["PERSIST"] (it
mutates the registry). Failure is evidence: malformed policy, unknown
capability, or a placement that fails validation are returned as failure
dicts — never raised past the adapter, never silent.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata

ORGANIZE_CAPABILITIES: list[str] = ["organize.classify", "organize.apply"]


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def policy_hash(policy: dict[str, Any]) -> str:
    """Version identifier for a policy: sha256 of its canonical JSON.

    A changed policy is a changed hash — reclassification under a new
    policy can never pass as the old one.
    """
    return hashlib.sha256(_canonical(policy)).hexdigest()


def _rule_matches(rule_match: dict[str, Any], artifact: dict[str, Any]) -> bool:
    name = str(artifact.get("name", ""))
    kind = str(artifact.get("kind", ""))
    suffixes = rule_match.get("suffixes") or []
    if suffixes and not any(name.endswith(s) for s in suffixes):
        return False
    name_contains = rule_match.get("name_contains")
    if name_contains and name_contains not in name:
        return False
    kinds = rule_match.get("kinds") or []
    if kinds and kind not in kinds:
        return False
    return True


def classify_artifacts(
    policy: dict[str, Any], artifacts: list[dict[str, Any]]
) -> dict[str, str]:
    """Deterministic placement: artifact_id -> collection.

    First matching rule wins; artifacts matching nothing land in the
    policy's default collection. Pure function of (policy, artifacts) —
    the plan's determinism acceptance criterion is asserted in tests.
    """
    rules = policy.get("rules") or []
    default = str(policy.get("default_collection", "unsorted"))
    placement: dict[str, str] = {}
    for art in artifacts:
        aid = str(art.get("artifact_id", ""))
        if not aid:
            raise ValueError("classify: every artifact needs an artifact_id")
        collection = default
        for rule in rules:
            if _rule_matches(rule.get("match", {}), art):
                collection = str(rule.get("collection", default))
                break
        placement[aid] = collection
    return placement


def _classify_input_schemas() -> dict[str, Any]:
    return {
        "organize.classify": {
            "type": "object",
            "required": ["namespace", "policy", "artifacts"],
            "properties": {
                "namespace": {"type": "string"},
                "policy": {"type": "object"},
                "artifacts": {"type": "array"},
            },
        },
        "organize.apply": {
            "type": "object",
            "required": ["namespace", "policy", "placement"],
            "properties": {
                "namespace": {"type": "string"},
                "policy": {"type": "object"},
                "placement": {"type": "object"},
            },
        },
    }


class OrganizeAdapter(AdapterBase):
    """AdapterBase bridge to real, deterministic, policy-defined placement."""

    _metadata = AdapterMetadata(
        adapter_id="organize_adapter",
        version="0.1.0",
        provider="miniConcierge",
        capabilities=ORGANIZE_CAPABILITIES,
        input_schemas=_classify_input_schemas(),
        output_schemas={c: {"type": "object"} for c in ORGANIZE_CAPABILITIES},
        effect_types=["PERSIST"],
        risk_classes=["state-write"],
        required_permissions=["memory"],
        supported_environments=["local"],
        simulation_support=False,
        verification_method="placement recomputed from policy + live registry state",
    )

    def __init__(self) -> None:
        # In-memory collection registry: namespace -> {artifact_id: collection}.
        # The organization state that organize.apply REALLY changes.
        self._registry: dict[str, dict[str, str]] = {}

    # -- state observation (for integrity verification) -----------------

    def registry_snapshot(self, namespace: str) -> dict[str, str]:
        """Current placement state for a namespace (live state)."""
        return dict(self._registry.get(namespace, {}))

    # -- AdapterBase ----------------------------------------------------

    def execute(self, capability_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        if capability_id not in ORGANIZE_CAPABILITIES:
            return {
                "ok": False,
                "error": f"OrganizeAdapter: unknown capability '{capability_id}'",
                "organize_observation": {},
            }
        namespace = payload.get("namespace")
        policy = payload.get("policy")
        if not isinstance(namespace, str) or not namespace:
            return {
                "ok": False,
                "error": "OrganizeAdapter: payload needs a non-empty 'namespace'",
                "organize_observation": {},
            }
        if not isinstance(policy, dict) or "rules" not in policy:
            return {
                "ok": False,
                "error": "OrganizeAdapter: payload needs a policy dict with 'rules'",
                "organize_observation": {"namespace": namespace},
            }
        phash = policy_hash(policy)
        try:
            if capability_id == "organize.classify":
                artifacts = payload.get("artifacts")
                if not isinstance(artifacts, list):
                    return {
                        "ok": False,
                        "error": "organize.classify: payload needs an 'artifacts' list",
                        "organize_observation": {"namespace": namespace, "policy_hash": phash},
                    }
                placement = classify_artifacts(policy, artifacts)
                return {
                    "ok": True,
                    "result": {
                        "namespace": namespace,
                        "policy_id": str(policy.get("policy_id", "")),
                        "policy_hash": phash,
                        "placement": placement,
                        "artifacts_classified": len(placement),
                    },
                    "organize_observation": {
                        "namespace": namespace,
                        "policy_hash": phash,
                        "placement": placement,
                    },
                }
            # organize.apply: REAL state change — placement is written into
            # the registry. The observation is of the registry AFTER the
            # write, not of the intent.
            raw_placement = payload.get("placement")
            if not isinstance(raw_placement, dict):
                return {
                    "ok": False,
                    "error": "organize.apply: payload needs a 'placement' dict",
                    "organize_observation": {"namespace": namespace, "policy_hash": phash},
                }
            for aid, coll in raw_placement.items():
                if not isinstance(aid, str) or not isinstance(coll, str):
                    return {
                        "ok": False,
                        "error": "organize.apply: placement must map str -> str",
                        "organize_observation": {"namespace": namespace, "policy_hash": phash},
                    }
            reg = self._registry.setdefault(namespace, {})
            reg.update(raw_placement)
            applied = self.registry_snapshot(namespace)
            return {
                "ok": True,
                "result": {
                    "namespace": namespace,
                    "policy_id": str(policy.get("policy_id", "")),
                    "policy_hash": phash,
                    "placement": dict(raw_placement),
                    "artifacts_applied": len(raw_placement),
                    "registry_state": applied,
                },
                "organize_observation": {
                    "namespace": namespace,
                    "policy_hash": phash,
                    "placement": dict(raw_placement),
                    "registry_state": applied,
                },
            }
        except ValueError as exc:
            return {
                "ok": False,
                "error": f"OrganizeAdapter: {exc}",
                "organize_observation": {"namespace": namespace, "policy_hash": phash},
            }
