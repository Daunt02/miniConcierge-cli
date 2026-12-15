"""SGI-002 adversarial hardening tests (unittest; no pytest dependency).

Environment note: this VM's interpreters lack pytest/cryptography/typer, so
gate_engine's import chain (error -> tpm_wrapper -> cryptography) cannot
load natively. Tests stub `mini_concierge.cli.core.error` (signed error
receipts) and `mini_concierge.cli.core.crypto` (Ed25519 sign/verify) with
deterministic stand-ins BEFORE importing gate_engine. The stubs replace
only key custody/signature primitives; all gate logic under test is the
real code. Run: PYTHONPATH=src .venv/bin/python -m unittest tests.test_sgi002_hardening
"""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import types as _types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# --- stubs for cryptography-dependent modules (test-only) ---
_err = _types.ModuleType("mini_concierge.cli.core.error")
_err.generate_signed_error_receipt = lambda stage, reason: {"stage": stage, "reason": reason, "stub": True}
sys.modules.setdefault("mini_concierge.cli.core.error", _err)

_crypto = _types.ModuleType("mini_concierge.cli.core.crypto")
_TEST_KEY = b"sgi002-test-key"
def _sign(payload_bytes, secret=None, key_path=None):
    return hmac.new(_TEST_KEY, payload_bytes, hashlib.sha256).hexdigest()
def _verify(payload_bytes, signature_hex, public_key_path=None, secret=None):
    return hmac.compare_digest(_sign(payload_bytes), signature_hex)
_crypto.sign_payload = _sign
_crypto.verify_payload = _verify
sys.modules.setdefault("mini_concierge.cli.core.crypto", _crypto)

from mini_concierge.sentinel.epistemic_causal import (
    PortalHandleActuator, BoundaryIsolationEnforcer, IdempotencyRollbackManager,
    DualControlGate, BoundaryType, GovernanceCeiling, EffectKind,
    ACTION_TO_EFFECT, CAUSAL_EFFECTS, IDEMPOTENCY_REQUIRED_EFFECTS,
    DUAL_CONTROL_EFFECTS, classify_effect,
)
from mini_concierge.sentinel.engine import SentinelSuperstructureEngine
from mini_concierge.sentinel.validation import MiniSLMVetoAuthority, SnapshotCitationAnchor
from mini_concierge.sentinel.micro_temporal import MicroMacroSealer
from mini_concierge.sentinel.vault_replay import AppendOnlyVaultLedger


class TestPortalHandleNoAuthority(unittest.TestCase):
    """AC-A2: handle substrings must not yield authority."""

    def test_transact_admin_exec_substrings_yield_simulation(self):
        a = PortalHandleActuator()
        for handle in ["FLRT.TRANSACT.x", "X.ADMIN.y", "X.EXEC_COMMAND.z",
                       "FLRT.Kairos.SalesAssist@1.0", "a.b", "solo"]:
            cfg = a.parse_handle(handle)
            self.assertEqual(cfg["max_ceiling"], GovernanceCeiling.C2_SIMULATION, handle)
            self.assertEqual(cfg["boundary"], BoundaryType.READ_ONLY, handle)
            self.assertEqual(cfg["assurance"], "SIMULATION", handle)
            self.assertFalse(cfg["binding"], handle)

    def test_resolve_authority_requires_ref_and_closed_values(self):
        self.assertIsNone(PortalHandleActuator.resolve_authority(None))
        self.assertIsNone(PortalHandleActuator.resolve_authority(
            {"max_ceiling": "C4", "boundary": "ToolsAllowed"}))  # no ref
        self.assertIsNone(PortalHandleActuator.resolve_authority(
            {"authorization_ref": "r1", "max_ceiling": "C9", "boundary": "ToolsAllowed"}))
        ok = PortalHandleActuator.resolve_authority(
            {"authorization_ref": "gov-123", "max_ceiling": "C4", "boundary": "ToolsAllowed"})
        self.assertTrue(ok["binding"])
        self.assertEqual(ok["boundary"], BoundaryType.TOOLS_ALLOWED)
        # Label honesty (landing fix): shape-checked only until SGI-004.
        self.assertEqual(ok["assurance"], "SHAPE-VALIDATED-ARTIFACT")


class TestClosedEffectEnum(unittest.TestCase):
    """AC-A1: no split-vocabulary bypass is constructible."""

    def test_every_known_action_classifies(self):
        for action, kind in ACTION_TO_EFFECT.items():
            self.assertEqual(classify_effect(action), kind)

    def test_transact_funds_maps_to_transact_everywhere(self):
        self.assertEqual(classify_effect("TRANSACT_FUNDS"), EffectKind.TRANSACT)
        # boundary: denied in ReadOnly, allowed-shape in ToolsAllowed
        self.assertFalse(BoundaryIsolationEnforcer.validate_action(
            "TRANSACT_FUNDS", BoundaryType.READ_ONLY)["allowed"])
        self.assertTrue(BoundaryIsolationEnforcer.validate_action(
            "TRANSACT_FUNDS", BoundaryType.TOOLS_ALLOWED)["allowed"])
        # idempotency triggers
        self.assertFalse(IdempotencyRollbackManager().validate_effect("TRANSACT_FUNDS", {})["valid"])
        self.assertTrue(IdempotencyRollbackManager().validate_effect(
            "TRANSACT_FUNDS", {"idempotency_key": "k"})["valid"])
        # dual control triggers
        gate = DualControlGate()
        self.assertFalse(gate.evaluate_gate("tx", "TRANSACT_FUNDS")["passed"])
        gate.register_approval("tx", "alice"); gate.register_approval("tx", "bob")
        self.assertTrue(gate.evaluate_gate("tx", "TRANSACT_FUNDS")["passed"])

    def test_gate_vocabulary_set_equality(self):
        # Every action the boundary enforcer recognizes is classified, and
        # every causal kind is idempotency-gated; dual-control kinds are a
        # subset of idempotency kinds. No gate recognizes an action another
        # gate cannot classify.
        for action in ACTION_TO_EFFECT:
            kind = classify_effect(action)
            self.assertIsNotNone(kind)
            if kind in CAUSAL_EFFECTS:
                self.assertIn(kind, IDEMPOTENCY_REQUIRED_EFFECTS)
        self.assertTrue(DUAL_CONTROL_EFFECTS.issubset(IDEMPOTENCY_REQUIRED_EFFECTS))

    def test_unknown_effect_fails_closed_at_every_gate(self):
        for bad in ["DROP_TABLE", "TRANSACT_FUND", "transact_funds", "", "WRITE_FILES"]:
            self.assertFalse(BoundaryIsolationEnforcer.validate_action(
                bad, BoundaryType.TOOLS_ALLOWED)["allowed"], bad)
            self.assertFalse(IdempotencyRollbackManager().validate_effect(
                bad, {"idempotency_key": "k"})["valid"], bad)
            self.assertFalse(DualControlGate().evaluate_gate("tx", bad)["passed"], bad)

    def test_readonly_and_none_boundaries(self):
        self.assertTrue(BoundaryIsolationEnforcer.validate_action(
            "FETCH_URL", BoundaryType.READ_ONLY)["allowed"])
        self.assertFalse(BoundaryIsolationEnforcer.validate_action(
            "FETCH_URL", BoundaryType.NONE)["allowed"])
        self.assertFalse(BoundaryIsolationEnforcer.validate_action(
            "WRITE_FILE", BoundaryType.WEB_ALLOWED)["allowed"])


class TestEngineHardening(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="sgi002-")
        self.engine = SentinelSuperstructureEngine(
            vault_path=os.path.join(self._tmp, "vault.jsonl"))

    def test_simulation_run_denies_causal_action(self):
        res = self.engine.process_governed_action(
            "FLRT.TRANSACT_ADMIN.x", "WRITE_FILE", {"idempotency_key": "k"})
        self.assertFalse(res["success"])
        self.assertEqual(res["assurance"], "SIMULATION")
        self.assertFalse(res["binding"])

    def test_simulation_read_action_succeeds_labeled(self):
        res = self.engine.process_governed_action("FLRT.Kairos.SalesAssist", "FETCH_URL", {})
        self.assertTrue(res["success"], res)
        self.assertEqual(res["assurance"], "SIMULATION")
        self.assertIn("seal_digest", res)
        self.assertNotIn("sealed_hash", res)

    def test_authorized_transact_funds_hits_dual_control(self):
        auth = {"authorization_ref": "gov-1", "max_ceiling": "C4", "boundary": "ToolsAllowed"}
        res = self.engine.process_governed_action(
            "h", "TRANSACT_FUNDS", {"idempotency_key": "k", "transaction_id": "tx9"},
            authorization=auth)
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/C3-dual-control")

    def test_authorized_transact_funds_full_path(self):
        auth = {"authorization_ref": "gov-1", "max_ceiling": "C4", "boundary": "ToolsAllowed"}
        self.engine.dual_control_gate.register_approval("tx9", "alice")
        self.engine.dual_control_gate.register_approval("tx9", "bob")
        res = self.engine.process_governed_action(
            "h", "TRANSACT_FUNDS", {"idempotency_key": "k", "transaction_id": "tx9"},
            authorization=auth)
        self.assertTrue(res["success"], res)
        self.assertTrue(res["binding"])
        self.assertEqual(res["effect"], "TRANSACT")

    def test_unknown_action_denied(self):
        res = self.engine.process_governed_action("h", "DROP_TABLE", {})
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/effect-unknown")

    def test_veto_binds(self):
        candidates = [{"action": "FETCH_URL", "payload_text": "has SECRET inside", "base_score": 0.9}]
        res = self.engine.process_governed_action(
            "h", "FETCH_URL", {"forbidden_terms": ["SECRET"]}, candidates=candidates)
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/slm-veto")

    def test_veto_does_not_block_unvetoed_action(self):
        # Landing fix IV-SGI2-2: veto keys on EffectKind, so the unvetoed
        # scenario must be cross-kind (WRITE vetoed, READ action proceeds).
        # Same-kind actions (SEARCH_WEB/FETCH_URL, both READ) now share a
        # veto — see TestVetoKindKeying.test_read_kind_veto_is_kind_wide.
        candidates = [{"action": "WRITE_FILE", "payload_text": "has SECRET inside", "base_score": 0.9}]
        res = self.engine.process_governed_action(
            "h", "FETCH_URL", {"forbidden_terms": ["SECRET"]}, candidates=candidates)
        self.assertTrue(res["success"], res)


class TestCeilingEnforcement(unittest.TestCase):
    """Landing fix IV-SGI2-1: ceiling is a binding cap, not a label."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="sgi002-ceil-")
        self.engine = SentinelSuperstructureEngine(
            vault_path=os.path.join(self._tmp, "vault.jsonl"))
        self.engine.dual_control_gate.register_approval("txc", "alice")
        self.engine.dual_control_gate.register_approval("txc", "bob")

    def _auth(self, ceiling):
        return {"authorization_ref": "gov-ceil", "max_ceiling": ceiling,
                "boundary": "ToolsAllowed"}

    def test_low_ceiling_transact_denied_despite_key_and_approvals(self):
        for ceiling in ["C0", "C1", "C2", "C3"]:
            res = self.engine.process_governed_action(
                "h", "TRANSACT_FUNDS",
                {"idempotency_key": "k", "transaction_id": "txc"},
                authorization=self._auth(ceiling))
            self.assertFalse(res["success"], ceiling)
            self.assertEqual(res["gate"], "sentinel-gate/ceiling", ceiling)

    def test_c4_transact_succeeds(self):
        res = self.engine.process_governed_action(
            "h", "TRANSACT_FUNDS",
            {"idempotency_key": "k", "transaction_id": "txc"},
            authorization=self._auth("C4"))
        self.assertTrue(res["success"], res)
        self.assertEqual(res["assurance"], "SHAPE-VALIDATED-ARTIFACT")

    def test_write_class_requires_c3(self):
        res = self.engine.process_governed_action(
            "h", "WRITE_FILE", {"idempotency_key": "k"},
            authorization=self._auth("C2"))
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/ceiling")
        res = self.engine.process_governed_action(
            "h", "WRITE_FILE", {"idempotency_key": "k"},
            authorization=self._auth("C3"))
        self.assertTrue(res["success"], res)

    def test_read_permitted_at_low_ceiling(self):
        res = self.engine.process_governed_action(
            "h", "FETCH_URL", {}, authorization=self._auth("C0"))
        self.assertTrue(res["success"], res)


class TestVetoKindKeying(unittest.TestCase):
    """Landing fix IV-SGI2-2: veto keys on EffectKind, not exact names."""

    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="sgi002-veto-")
        self.engine = SentinelSuperstructureEngine(
            vault_path=os.path.join(self._tmp, "vault.jsonl"))
        self.engine.dual_control_gate.register_approval("txv", "alice")
        self.engine.dual_control_gate.register_approval("txv", "bob")
        self.auth = {"authorization_ref": "gov-veto", "max_ceiling": "C4",
                     "boundary": "ToolsAllowed"}

    def test_alias_of_vetoed_kind_denied(self):
        candidates = [{"action": "TRANSACT", "payload_text": "has SECRET inside",
                       "base_score": 0.9}]
        res = self.engine.process_governed_action(
            "h", "TRANSACT_FUNDS",
            {"idempotency_key": "k", "transaction_id": "txv",
             "forbidden_terms": ["SECRET"]},
            candidates=candidates, authorization=self.auth)
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/slm-veto")

    def test_case_variant_of_vetoed_kind_denied(self):
        candidates = [{"action": "transact", "payload_text": "has SECRET inside",
                       "base_score": 0.9}]
        res = self.engine.process_governed_action(
            "h", "TRANSACT",
            {"idempotency_key": "k", "transaction_id": "txv",
             "forbidden_terms": ["SECRET"]},
            candidates=candidates, authorization=self.auth)
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/slm-veto")

    def test_read_kind_veto_is_kind_wide(self):
        # Kind keying is uniform across kinds (fail-closed direction):
        # a vetoed READ candidate vetoes the READ kind. Per-candidate
        # provenance refinement is an SGI-004 input (IV-SGI2-2).
        candidates = [{"action": "SEARCH_WEB", "payload_text": "has SECRET inside",
                       "base_score": 0.9}]
        res = self.engine.process_governed_action(
            "h", "FETCH_URL", {"forbidden_terms": ["SECRET"]},
            candidates=candidates)
        self.assertFalse(res["success"])
        self.assertEqual(res["gate"], "sentinel-gate/slm-veto")

    def test_unvetoed_kind_still_succeeds(self):
        candidates = [{"action": "SEARCH_WEB", "payload_text": "has SECRET inside",
                       "base_score": 0.9}]
        res = self.engine.process_governed_action(
            "h", "TRANSACT_FUNDS",
            {"idempotency_key": "k", "transaction_id": "txv",
             "forbidden_terms": ["SECRET"]},
            candidates=candidates, authorization=self.auth)
        self.assertTrue(res["success"], res)


class TestDigestHonesty(unittest.TestCase):
    """AC-A4: no *signature*-named field holds an unkeyed digest."""

    def test_citation_digest_renamed(self):
        res = SnapshotCitationAnchor.bind_claim("claim", b"snap", "s1")
        self.assertIn("citation_digest", res)
        self.assertNotIn("citation_signature", res)
        self.assertTrue(res["digest_bound"])

    def test_seal_digest_renamed(self):
        res = MicroMacroSealer().seal_micro_to_macro(["f1"], b"artifact")
        self.assertIn("seal_digest", res)
        self.assertNotIn("sealed_hash", res)

    def test_metric_digest_renamed_and_labels(self):
        from mini_concierge.cli.core.sentinel_advanced import DriverTelemetry, TDAInterceptor, ImmuneMesh
        evt = DriverTelemetry.emit_driver_event("IntentDriver", "parse_prompt")
        self.assertIn("metric_digest", evt)
        self.assertNotIn("metric_signature", evt)
        self.assertEqual(TDAInterceptor.ASSURANCE_LABEL, "SIMULATION")
        self.assertEqual(ImmuneMesh.ASSURANCE_LABEL, "SIMULATION")
        self.assertEqual(MiniSLMVetoAuthority.ASSURANCE_LABEL, "EXPERIMENTAL")


class TestVaultRecomputation(unittest.TestCase):
    """AC-A5: tampered payload is detected; append cache stays correct."""

    def test_tamper_detected(self):
        tmp = tempfile.mkdtemp(prefix="sgi002-vault-")
        path = os.path.join(tmp, "ledger.jsonl")
        v = AppendOnlyVaultLedger(path)
        v.append_receipt({"a": 1}); v.append_receipt({"b": 2})
        self.assertTrue(v.verify_ledger_integrity()["valid"])
        lines = open(path).read().splitlines()
        entry = json.loads(lines[0]); entry["receipt"]["a"] = 999
        lines[0] = json.dumps(entry)
        open(path, "w").write("\n".join(lines) + "\n")
        res = AppendOnlyVaultLedger(path).verify_ledger_integrity()
        self.assertFalse(res["valid"])
        self.assertEqual(res["broken_at_step"], 0)

    def test_record_hash_tamper_detected(self):
        tmp = tempfile.mkdtemp(prefix="sgi002-vault-")
        path = os.path.join(tmp, "ledger.jsonl")
        v = AppendOnlyVaultLedger(path)
        v.append_receipt({"a": 1})
        lines = open(path).read().splitlines()
        entry = json.loads(lines[0]); entry["record_hash"] = "f" * 64
        open(path, "w").write(json.dumps(entry) + "\n")
        self.assertFalse(AppendOnlyVaultLedger(path).verify_ledger_integrity()["valid"])

    def test_append_cache_and_external_change(self):
        tmp = tempfile.mkdtemp(prefix="sgi002-vault-")
        path = os.path.join(tmp, "ledger.jsonl")
        v = AppendOnlyVaultLedger(path)
        e1 = v.append_receipt({"a": 1})
        e2 = v.append_receipt({"b": 2})
        self.assertEqual(e2["prev_hash"], e1["record_hash"])
        # External append by another instance invalidates cache via size change.
        AppendOnlyVaultLedger(path).append_receipt({"c": 3})
        e4 = v.append_receipt({"d": 4})
        self.assertTrue(v.verify_ledger_integrity()["valid"])
        self.assertEqual(v.verify_ledger_integrity()["count"], 4)


class TestGateEngineB21(unittest.TestCase):
    """AC-A3: C3 fails closed on invalid DAG; no hard-coded token."""

    def _dag(self, nodes, edges, dag_id="d"):
        from mini_concierge.cli.core.dag_ir import ExecutionDag
        return ExecutionDag(dagId=dag_id, nodes=nodes, edges=edges)

    def test_c3_accepts_valid_dag(self):
        from mini_concierge.cli.core.gate_engine import C3_execute
        dag = self._dag([{"nodeId": "n1", "type": "ToolExecution", "action": "run"}], [])
        res = C3_execute(dag)
        self.assertTrue(res.allowed, res.reason)
        self.assertEqual(res.namespaced_stage, "gate-engine/C3-execute")

    def test_c3_rejects_empty_dag(self):
        from mini_concierge.cli.core.gate_engine import C3_execute
        self.assertFalse(C3_execute(self._dag([], [])).allowed)

    def test_c3_rejects_dangling_edge(self):
        from mini_concierge.cli.core.gate_engine import C3_execute
        dag = self._dag([{"nodeId": "n1", "type": "ToolExecution", "action": "run"}],
                        [{"sourceNodeId": "n1", "targetNodeId": "ghost"}])
        self.assertFalse(C3_execute(dag).allowed)

    def test_c3_rejects_duplicate_and_empty_action(self):
        from mini_concierge.cli.core.gate_engine import C3_execute
        dup = self._dag([{"nodeId": "n1", "type": "ToolExecution", "action": "a"},
                         {"nodeId": "n1", "type": "MemoryWrite", "action": "b"}], [])
        self.assertFalse(C3_execute(dup).allowed)
        empty_action = self._dag([{"nodeId": "n1", "type": "ToolExecution", "action": "  "}], [])
        self.assertFalse(C3_execute(empty_action).allowed)

    def test_c4_rejects_legacy_token(self):
        from mini_concierge.cli.core.gate_engine import C4_finalize
        res = C4_finalize({"manifestHash": "x", "c4ApprovalToken": "C4-APPROVED-deadbeef",
                           "executionTraceHash": "h"})
        self.assertFalse(res.allowed)

    def test_c4_token_roundtrip_and_forgery(self):
        from mini_concierge.cli.core.gate_engine import C4_finalize, _c4_approval_token
        token = _c4_approval_token("tracehash123", None)
        self.assertTrue(token.startswith("C4-ED25519-"))
        ok = C4_finalize({"manifestHash": "x", "c4ApprovalToken": token,
                          "executionTraceHash": "tracehash123"})
        self.assertTrue(ok.allowed, ok.reason)
        forged = C4_finalize({"manifestHash": "x", "c4ApprovalToken": "C4-ED25519-" + "0" * 64,
                              "executionTraceHash": "tracehash123"})
        self.assertFalse(forged.allowed)
        wrong_trace = C4_finalize({"manifestHash": "x", "c4ApprovalToken": token,
                                   "executionTraceHash": "different"})
        self.assertFalse(wrong_trace.allowed)

    def test_run_gate_sequence_stops_at_c3(self):
        from mini_concierge.cli.core.gate_engine import run_gate_sequence
        # Whitespace-only action passes C0/C1/C2 structural checks but must
        # fail C3 dispatch-readiness (a dangling edge would stop at C1).
        dag = self._dag([{"nodeId": "n1", "type": "ToolExecution", "action": "  "}], [])
        capsule, trace = run_gate_sequence(dag)
        self.assertIsNone(capsule)
        self.assertEqual(trace[-1]["stage"], "C3")
        self.assertFalse(trace[-1]["allowed"])


if __name__ == "__main__":
    unittest.main()
