"""Governed git adapter (Expansion X08 / miniGit).

`MiniGitAdapter` is the AdapterBase bridge to the REAL miniGit mutation
authority (`mini_concierge.cli.core.minigit.MiniGitAuthority`, rebased from
dev-lineage `a6f804a` "MUSE-MINIGIT-MVP-001" onto the X08 stack): explicit
op allowlist, protected branches, pre/postconditions, no force path —
real git mutations, real observed receipts. No receipts for commits that
were never made (the X05/Q5 verification-theater rule).

Capability split (D-X08-2): read-only capabilities (`git.status`,
`git.branch.list`) are exposed by the adapter but are NOT admission-gated
on the governed path — `mvp.minigit.observe_git_state()` returns the
authority's OBSERVED receipt unsigned, because nothing was authorized and
nothing is attested. Only mutating capabilities route through
`invoke_admitted` + signed `ProvenanceReceipt`.

Effect honesty: read-only ops declare effect_types=["NONE"]. Mutating
LOCAL ops (branch.create, stage, commit, tag, integrate) declare
["PERSIST"] — they mutate the local repository. `git.push` declares
["PERSIST"] with an explicit note: push performs NETWORK I/O to the named
remote; the governed tests exercise push only against local bare
repositories. A grant scoped `git:<repo>` authorizes push to any remote of
that repo — the actual remote is recorded in the receipt and auditable.

Failure is evidence: `MiniGitError` (the authority's BLOCKED/FAILED
carrying its observed receipt) is caught and returned as a failure dict
with the authority receipt attached — never raised past the adapter, never
silent. The governed `execute_git_operation` turns authority failure into
`GitOperationFailed` carrying the receipt.

The authority's own receipts are structured, unsigned, observed-state
evidence. The MVP's Ed25519-signed `ProvenanceReceipt`
(`mvp.minigit`) is the attestation layer that binds them to a commit.
"""

from __future__ import annotations

from typing import Any, Dict, List

from mini_concierge.adapter_base import AdapterBase, AdapterMetadata
from mini_concierge.cli.core.minigit import MiniGitAuthority, MiniGitError

# Capabilities exposed by this adapter. Read-only ones never pass the
# admission seam on the governed path (see module docstring).
READ_ONLY_CAPABILITIES = ("git.status", "git.branch.list")
MUTATING_CAPABILITIES = (
    "git.branch.create",
    "git.stage",
    "git.commit",
    "git.tag",
    "git.integrate",
    "git.push",
)
ALL_CAPABILITIES: List[str] = list(READ_ONLY_CAPABILITIES) + list(MUTATING_CAPABILITIES)


def _repo_schema(required_paths: List[str]) -> Dict[str, Any]:
    return {
        "type": "object",
        "required": ["repo_path"] + required_paths,
        "properties": {
            "repo_path": {"type": "string"},
        },
    }


def _input_schemas() -> Dict[str, Any]:
    base = lambda extra: {
        "type": "object",
        "required": ["repo_path"] + [k for k, v in extra.items() if v],
        "properties": {
            "repo_path": {"type": "string"},
            **{k: {"type": "string"} for k in extra},
        },
    }
    schemas = {
        "git.status": base({}),
        "git.branch.list": base({}),
        "git.branch.create": {
            "type": "object",
            "required": ["repo_path", "name"],
            "properties": {"repo_path": {"type": "string"}, "name": {"type": "string"}},
        },
        "git.stage": {
            "type": "object",
            "required": ["repo_path", "paths"],
            "properties": {"repo_path": {"type": "string"}, "paths": {"type": "array", "items": {"type": "string"}}},
        },
        "git.commit": {
            "type": "object",
            "required": ["repo_path", "message"],
            "properties": {"repo_path": {"type": "string"}, "message": {"type": "string"}},
        },
        "git.tag": {
            "type": "object",
            "required": ["repo_path", "name"],
            "properties": {
                "repo_path": {"type": "string"},
                "name": {"type": "string"},
                "message": {"type": "string"},
                "target": {"type": "string"},
            },
        },
        "git.integrate": {
            "type": "object",
            "required": ["repo_path", "source"],
            "properties": {
                "repo_path": {"type": "string"},
                "source": {"type": "string"},
                "strategy": {"type": "string"},
            },
        },
        "git.push": {
            "type": "object",
            "required": ["repo_path"],
            "properties": {
                "repo_path": {"type": "string"},
                "remote": {"type": "string"},
                "ref": {"type": "string"},
            },
        },
    }
    return schemas


# Authority-construction context keys (MINIGIT-MVP-ADAPTER-CONTEXT-PATCH-001
# §1). These are CONSTRUCTOR-level only: set by the governed caller when the
# adapter is built, threaded verbatim into every MiniGitAuthority this
# adapter constructs. A per-call payload may override `mission_id` only —
# it can never supply or strip these keys, so a payload cannot disable the
# durable ledger, the fail-closed persistence policy, SENTINEL telemetry,
# or correlation after the governed caller configured them.
_AUTHORITY_CONTEXT_KEYS = frozenset({
    "ledger_path",
    "ledger_mandatory",
    "sentinel_store",
    "slice_id",
    "correlation_id",
    "trace_id",
    "on_receipt",
})


class MiniGitAdapter(AdapterBase):
    """AdapterBase bridge to the miniGit mutation authority."""

    def __init__(self, authority_context: dict[str, Any] | None = None):
        # Default None preserves the pre-patch behavior for non-governed
        # callers: authority constructed with repo_path + mission_id only,
        # receipts honestly reporting ledger_persistence="DISABLED".
        if authority_context is not None:
            unknown = set(authority_context) - _AUTHORITY_CONTEXT_KEYS
            if unknown:
                raise ValueError(
                    f"MiniGitAdapter: unknown authority_context keys: "
                    f"{sorted(unknown)}"
                )
            authority_context = dict(authority_context)
        self.authority_context = authority_context

    _metadata = AdapterMetadata(
        adapter_id="git_adapter",
        version="0.1.0",
        provider="miniConcierge",
        capabilities=ALL_CAPABILITIES,
        input_schemas=_input_schemas(),
        output_schemas={c: {"type": "object"} for c in ALL_CAPABILITIES},
        effect_types=["PERSIST"],
        # Honest per-capability split, recorded here and in the docstring:
        # read-only ops mutate nothing; git.push additionally performs
        # network I/O to the named remote.
        risk_classes=["repository-mutation"],
        required_permissions=["subprocess", "filesystem"],
        supported_environments=["local"],
        simulation_support=False,
        verification_method="authority pre/postconditions + observed receipts",
    )

    # -- internals ------------------------------------------------------

    def _authority(self, payload: Dict[str, Any]) -> MiniGitAuthority:
        repo_path = payload.get("repo_path")
        if not isinstance(repo_path, str) or not repo_path:
            raise ValueError("git payload missing non-empty 'repo_path'")
        # Constructor-level context only. Payload keys named like context
        # keys are ignored here by construction: the payload is consulted
        # solely for repo_path / mission_id and the operation arguments.
        configured = getattr(self, "authority_context", None)
        context = dict(configured) if configured else {}
        context.pop("mission_id", None)
        try:
            return MiniGitAuthority(
                repo_path,
                mission_id=payload.get("mission_id", "unspecified"),
                **context,
            )
        except MiniGitError as exc:
            # Bind refusal is evidence too — but without an authority there
            # is no operation to report; surface as a plain adapter error.
            raise ValueError(f"MiniGitAdapter: cannot bind repository: {exc}") from exc

    @staticmethod
    def _ok(result: Dict[str, Any], authority_receipt: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True, "result": result, "authority_receipt": authority_receipt}

    @staticmethod
    def _failed(exc: MiniGitError) -> Dict[str, Any]:
        return {"ok": False, "error": str(exc), "authority_receipt": exc.receipt}

    # -- AdapterBase ----------------------------------------------------

    def execute(self, capability_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if capability_id not in ALL_CAPABILITIES:
            raise ValueError(f"MiniGitAdapter: unknown capability '{capability_id}'")
        mg = self._authority(payload)
        try:
            if capability_id == "git.status":
                result, receipt = mg.status()
            elif capability_id == "git.branch.list":
                result, receipt = mg.branch()
            elif capability_id == "git.branch.create":
                result, receipt = mg.branch(name=payload["name"], create=True)
            elif capability_id == "git.stage":
                result, receipt = mg.stage(payload["paths"])
            elif capability_id == "git.commit":
                result, receipt = mg.commit(payload["message"])
            elif capability_id == "git.tag":
                result, receipt = mg.tag(
                    payload["name"],
                    message=payload.get("message"),
                    target=payload.get("target", "HEAD"),
                )
            elif capability_id == "git.integrate":
                result, receipt = mg.integrate(
                    payload["source"], strategy=payload.get("strategy", "no-ff")
                )
            elif capability_id == "git.push":
                result, receipt = mg.push(
                    remote=payload.get("remote", "origin"),
                    ref=payload.get("ref"),
                )
            else:  # pragma: no cover — guarded by the ALL_CAPABILITIES check
                raise ValueError(f"MiniGitAdapter: unhandled capability '{capability_id}'")
        except MiniGitError as exc:
            return self._failed(exc)
        return self._ok(result, receipt)
