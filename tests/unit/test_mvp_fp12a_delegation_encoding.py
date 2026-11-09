"""FP12 amendment tests (MINISUITE-MVP-FP12-DELEGATION-AMENDMENT-001).

STOP-2 (ruled (B), 2026-10-22): the canonical lifecycle serializes the
delegation's node record with plain canonical JSON, so a handler result
carrying `bytes` (the forge adapter's) died at event serialization. The
delegation now applies a leaf-tag encoding to the result placed in the
node record — and only there. These tests pin the encoding contract:

  E1  identity: the encoder is the identity function on JSON-safe
      structures (byte-identical canonical records — FP12's sealed
      evidence stays true of the amended code).
  E2  bytes: bytes/bytearray leaves become one self-describing tagged
      string; decoding by the documented tag recovers the exact bytes;
      distinct bytes give distinct encodings (injective).
  E3  fail-closed: any other leaf type raises NodeResultEncodingError —
      never str()-coerced.
  E4  end-to-end: a bytes-carrying result seals SUCCESS through
      run_s1_lifecycle, and the sealed capsule's record carries the
      tagged encoding, recoverable to the exact original bytes; the
      artifact manifest's outputHash binds the encoded record.
  E5  fail-closed end-to-end: an unencodable result is contained by the
      lifecycle, sealed as a tombstone, and the delegation denies —
      no successful seal, error legible.
  E6  stability in-tree: a JSON-safe adapter's sealed node record is
      exactly the raw result (the cross-tree pre/post byte-identity
      proof is executed by probe; see the mission's
      IMPLEMENTATION-REPORT.md).
  E7  caller contract: invoke_admitted (via the governed forge path)
      still returns the RAW result — real forged bytes, unencoded.
  E8  inputs identity: a JSON-safe payload's compiled DAG inputs are
      exactly dict(payload) — no tags introduced, canonical bytes
      unchanged (inputs extension, ruled in 2026-10-23).
  E9  inputs fail-closed: an unencodable payload leaf raises
      NodeResultEncodingError at DAG compilation — the invocation is
      refused before any run exists, and the adapter never executes.
  E10 raw payload: the adapter receives the RAW payload object — bytes
      intact, the very object passed in — while the sealed DAG carries
      only the encoded copy, recoverable by the documented decode.
  E11 inputs end-to-end: a governed forge.verify invocation carrying
      artifact_bytes in its payload seals SUCCESS; the sealed DAG
      inputs decode back to the exact original payload, and the
      artifact manifest's inputHash binds the encoded inputs.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mini_concierge.adapter_registry import get_adapter
from mini_concierge.cli.core.crypto import generate_keypair
from mini_concierge.cli.core.event_log import EventLog
from mini_concierge.cli.core.lifecycle import canonical_json_bytes
from mini_concierge.mvp.admission import AdmissionDecision, admit
from mini_concierge.mvp.grants import GrantLedger, issue_grant
from mini_concierge.mvp.idempotency import IdempotencyStore
from mini_concierge.mvp.lifecycle_delegation import (
    NODE_RESULT_BYTES_TAG,
    LifecycleDelegationDenied,
    NodeResultEncodingError,
    decode_node_result,
    encode_node_result,
    compile_invocation_dag,
    execute_via_lifecycle,
)
from mini_concierge.mvp.miniforge import execute_forge_operation


# ---------------------------------------------------------------------------
# Encoder unit tests
# ---------------------------------------------------------------------------

def test_e1_encoder_identity_on_json_safe_structures():
    safe = {
        "ok": True, "n": 3, "f": 1.5, "s": "text", "z": None,
        "list": [1, "a", {"k": False}, [2.5, None]],
        "empty_dict": {}, "empty_list": [],
    }
    encoded = encode_node_result(safe)
    assert encoded == safe
    # Byte-identity of the canonical record, not just structural equality.
    assert canonical_json_bytes(encoded) == canonical_json_bytes(safe)
    # Round-trip is the identity too (decode sees nothing tagged).
    assert decode_node_result(encoded) == safe


def test_e2_bytes_tag_roundtrip_and_injectivity():
    samples = [b"", b"\x00", b"a,b\n1,2\n", bytes(range(256)), b"\xff\xfe" * 64]
    encodings = set()
    for raw in samples:
        encoded = encode_node_result(raw)
        assert isinstance(encoded, str)
        assert encoded.startswith(NODE_RESULT_BYTES_TAG)
        encodings.add(encoded)
        # Self-describing: strip the documented tag + base64-decode by
        # hand — no helper needed to recover the exact bytes.
        body = encoded[len(NODE_RESULT_BYTES_TAG):]
        assert base64.b64decode(body.encode("ascii"), validate=True) == raw
        # The reference inverse agrees.
        assert decode_node_result(encoded) == raw
    assert len(encodings) == len(samples)  # injective on bytes

    # Nested at dict/list depth, incl. bytearray (decodes as bytes).
    raw = {"blob": b"\x00\xff", "deep": {"items": [b"x", {"inner": bytearray(b"yz")}]}}
    decoded = decode_node_result(encode_node_result(raw))
    assert decoded == {"blob": b"\x00\xff", "deep": {"items": [b"x", {"inner": b"yz"}]}}
    json.dumps(encode_node_result(raw))  # the encoded form is plain JSON data


def test_e3_encoder_fails_closed_on_unencodable_leaves():
    class _Custom:
        pass

    for bad in (object(), {1, 2}, _Custom(), print):
        with pytest.raises(NodeResultEncodingError):
            encode_node_result({"leaf": bad})
        with pytest.raises(NodeResultEncodingError):
            encode_node_result([bad])
    # A non-JSON-native dict key fails closed too (never coerced).
    with pytest.raises(NodeResultEncodingError):
        encode_node_result({b"key": 1})


# ---------------------------------------------------------------------------
# Governed end-to-end tests through the canonical lifecycle
# ---------------------------------------------------------------------------

class _StubAdapter:
    """Returns a canned handler result; counts executions."""

    def __init__(self, result):
        self._result = result
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        return self._result


def _setup(tmp_path):
    priv, pub = generate_keypair()
    priv, pub = priv.decode(), pub.decode()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="test.noop", scope="M-1:s1",
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    admission = admit(
        grant.grant_id, grant.capability, grant.scope, ledger,
        grant_public_key_pem=pub, signer_key_pem=priv,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    return {"priv": priv, "pub": pub, "admission": admission}


def _via(s, adapter, tmp_path):
    return execute_via_lifecycle(
        adapter, "test.noop", {}, s["admission"],
        store_dir=tmp_path / "lifecycle",
        signer_key_pem=s["priv"], admission_public_key_pem=s["pub"],
    )


def _capsule_payloads(lifecycle_result):
    tubz = lifecycle_result["sealed"]["tubz_path"]
    with zipfile.ZipFile(tubz) as z:
        run = json.loads(z.read("payload/run.json"))
        events = json.loads(z.read("payload/events.json"))
        payloads = json.loads(z.read("payload/payloads.json"))
        artifacts = json.loads(z.read("payload/artifacts.json"))
    node_event = next(
        e for e in events
        if e["node_id"] == "mvp-node-1" and e["event_type"] == "node_completed"
    )
    return run, payloads[str(node_event["seq"])], artifacts


def test_e4_bytes_result_seals_success_and_is_recoverable(tmp_path):
    s = _setup(tmp_path)
    raw_result = {
        "artifact_id": "ds-1",
        "bytes": b"a,b\n1,2\n",
        "nested": {"chunks": [b"\x00\x01", {"blob": b"deep"}]},
        "output_hash": "abc123",
    }
    adapter = _StubAdapter(raw_result)
    result, lifecycle_result = _via(s, adapter, tmp_path)

    # The governed run executed and sealed with success — STOP-2's
    # TypeError is gone — and the caller received the RAW result.
    assert lifecycle_result["outcome"] == "success"
    assert lifecycle_result["executed"] is True
    assert lifecycle_result["sealed"]["receipt"]["verification_status"] == "passed"
    assert result is raw_result and result["bytes"] == b"a,b\n1,2\n"
    assert adapter.calls == 1

    # The sealed record carries the tagged encoding, recoverable by tag.
    run, payload, artifacts = _capsule_payloads(lifecycle_result)
    record_result = run["execution_log"][0]["result"]
    assert payload["result"] == record_result
    assert isinstance(record_result["bytes"], str)
    assert record_result["bytes"].startswith(NODE_RESULT_BYTES_TAG)
    assert decode_node_result(record_result) == raw_result
    # The artifact manifest's outputHash binds the ENCODED record's
    # canonical bytes — the seal and the encoding agree.
    assert artifacts[0]["outputHash"] == hashlib.sha256(
        canonical_json_bytes(record_result)
    ).hexdigest()


def test_e5_unencodable_result_fails_closed_as_tombstone(tmp_path):
    s = _setup(tmp_path)
    adapter = _StubAdapter({"bad": object()})
    with pytest.raises(LifecycleDelegationDenied) as exc:
        _via(s, adapter, tmp_path)
    result = exc.value.lifecycle_result
    assert result["outcome"] == "failed"
    assert result.get("sealed") is None or result["outcome"] != "success"
    # The failure is legible in the canonical record, naming the error.
    assert "NodeResultEncodingError" in result["execution_error"]
    assert "not representable" in result["execution_error"]
    tombstone = tmp_path / "lifecycle" / f"{result['run_id']}_REVERT.json"
    assert tombstone.is_file()


def test_e6_json_safe_sealed_record_is_exactly_the_raw_result(tmp_path):
    s = _setup(tmp_path)
    adapter = get_adapter("test_adapter")()
    result, lifecycle_result = _via(s, adapter, tmp_path)
    assert lifecycle_result["outcome"] == "success"
    run, payload, _ = _capsule_payloads(lifecycle_result)
    # Identity observed in the sealed record itself: the node record and
    # its event payload carry the handler result unmodified.
    assert run["execution_log"][0] == {
        "node_id": "mvp-node-1", "status": "COMPLETED", "result": result,
    }
    assert payload["result"] == result
    assert result["ok"] is True and result["capability"] == "test.noop"


# ---------------------------------------------------------------------------
# Caller contract through invoke_admitted (the governed forge path)
# ---------------------------------------------------------------------------

def test_e7_invoke_admitted_forge_returns_raw_bytes(tmp_path):
    from mini_concierge.adapters.forge_adapter import MiniForgeAdapter

    priv, pub = generate_keypair()
    priv, pub = priv.decode(), pub.decode()
    now = datetime.now(timezone.utc)
    grant = issue_grant(
        principal="runner", capability="forge.forge", scope="forge:ds-1",
        not_before=(now - timedelta(minutes=5)).isoformat(),
        not_after=(now + timedelta(hours=1)).isoformat(),
        issuer="op", private_key_pem=priv,
    )
    ledger = GrantLedger(tmp_path / "g.jsonl")
    ledger.add(grant)
    admission = admit(
        grant.grant_id, "forge.forge", "forge:ds-1", ledger,
        grant_public_key_pem=pub, signer_key_pem=priv, now=now,
    )
    assert admission.decision == AdmissionDecision.ALLOW
    payload = {
        "artifact_id": "ds-1",
        "forge_adapter_id": "forge.data.csv",
        "type": "Dataset",
        "format": "csv",
        "version": "1.0.0",
        "source": {"inlineData": {"columns": ["a", "b"], "rows": [{"a": 1, "b": 2}]}},
        "config": {},
        "mission_id": "M-1",
        "node_id": "s1",
    }
    result, receipt = execute_forge_operation(
        adapter=MiniForgeAdapter(),
        capability_id="forge.forge",
        payload=payload,
        admission=admission,
        grant_ledger=ledger,
        idempotency_store=IdempotencyStore(tmp_path / "idem.json"),
        event_log=EventLog(),
        now=now,
        grant_public_key_pem=pub,
        admission_public_key_pem=pub,
        signer_key_pem=priv,
    )
    # The caller-facing contract is untouched: real forged bytes, raw.
    assert isinstance(result["bytes"], bytes)
    assert result["bytes"] == b"a,b\n1,2\n"
    assert receipt["output_hash"] == result["output_hash"]


# ---------------------------------------------------------------------------
# Inputs extension (ruled in 2026-10-23): the same encoder applies to the
# payload copy placed into the compiled DAG node's inputs. The adapter
# still receives the raw payload via the executor closure; only the copy
# the canonical lifecycle hashes (inputHash) and seals is encoded.
# ---------------------------------------------------------------------------

def _walk_strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _walk_strings(key)
            yield from _walk_strings(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _walk_strings(item)


def test_e8_compiled_dag_inputs_identity_on_json_safe_payload(tmp_path):
    s = _setup(tmp_path)
    payload = {
        "artifact_id": "ds-1", "n": 3, "flag": True, "z": None,
        "nested": {"rows": [[1, 2], {"a": "b"}]},
    }
    snapshot = json.loads(json.dumps(payload))
    dag = compile_invocation_dag("test.noop", payload, s["admission"])
    inputs = dag.nodes[0].inputs
    # Identity: the inputs carry exactly dict(payload) — no tags, and the
    # canonical bytes (hence the inputHash they hash to) are unchanged.
    assert inputs["payload"] == dict(payload)
    assert canonical_json_bytes(inputs["payload"]) == canonical_json_bytes(dict(payload))
    assert not any(
        text.startswith(NODE_RESULT_BYTES_TAG) for text in _walk_strings(inputs)
    )
    # The caller's payload object was not mutated by compilation.
    assert payload == snapshot


def test_e9_unencodable_payload_fails_closed_before_any_run(tmp_path):
    s = _setup(tmp_path)
    # At compilation: the encoder refuses the payload copy outright.
    with pytest.raises(NodeResultEncodingError):
        compile_invocation_dag("test.noop", {"bad": object()}, s["admission"])
    # End to end: the refusal surfaces from the delegation, legibly, and
    # the adapter never executes — no run exists to execute in.
    adapter = _StubAdapter({"ok": True})
    with pytest.raises(NodeResultEncodingError) as exc:
        execute_via_lifecycle(
            adapter, "test.noop", {"bad": {1, 2}}, s["admission"],
            store_dir=tmp_path / "lifecycle",
            signer_key_pem=s["priv"], admission_public_key_pem=s["pub"],
        )
    assert "not representable" in str(exc.value)
    assert adapter.calls == 0


class _CapturingAdapter:
    """Records the exact payload object the executor hands it."""

    def __init__(self):
        self.seen = None
        self.calls = 0

    def execute(self, capability_id, payload):
        self.calls += 1
        self.seen = payload
        return {"ok": True, "echo_bytes": payload["artifact_bytes"]}


def test_e10_adapter_receives_raw_payload_dag_carries_encoded_copy(tmp_path):
    s = _setup(tmp_path)
    raw = b"\x00\xffraw-bytes"
    payload = {"artifact_id": "ds-1", "artifact_bytes": raw, "note": "verify"}
    adapter = _CapturingAdapter()
    result, lifecycle_result = execute_via_lifecycle(
        adapter, "test.noop", payload, s["admission"],
        store_dir=tmp_path / "lifecycle",
        signer_key_pem=s["priv"], admission_public_key_pem=s["pub"],
    )
    assert lifecycle_result["outcome"] == "success"
    # The adapter saw the RAW payload — the very object passed in.
    assert adapter.calls == 1
    assert adapter.seen is payload
    assert adapter.seen["artifact_bytes"] is raw
    # The caller still receives the raw result, bytes intact.
    assert result["echo_bytes"] is raw
    # But the sealed DAG carries only the encoded copy of the inputs,
    # recoverable to the exact original payload by the documented tag.
    run, _, artifacts = _capsule_payloads(lifecycle_result)
    inputs = run["dag"]["nodes"][0]["inputs"]
    assert isinstance(inputs["payload"]["artifact_bytes"], str)
    assert inputs["payload"]["artifact_bytes"].startswith(NODE_RESULT_BYTES_TAG)
    assert decode_node_result(inputs["payload"]) == payload
    # The manifest's inputHash binds the ENCODED inputs (the named
    # consequence of the inputs extension).
    assert artifacts[0]["inputHash"] == hashlib.sha256(
        canonical_json_bytes(inputs)
    ).hexdigest()


def test_e11_forge_verify_inputs_seal_and_recover(tmp_path):
    from mini_concierge.adapters.forge_adapter import MiniForgeAdapter

    priv, pub = generate_keypair()
    priv, pub = priv.decode(), pub.decode()
    now = datetime.now(timezone.utc)
    ledger = GrantLedger(tmp_path / "g.jsonl")

    def _admit(capability):
        grant = issue_grant(
            principal="runner", capability=capability, scope="forge:ds-1",
            not_before=(now - timedelta(minutes=5)).isoformat(),
            not_after=(now + timedelta(hours=1)).isoformat(),
            issuer="op", private_key_pem=priv,
        )
        ledger.add(grant)
        adm = admit(
            grant.grant_id, capability, "forge:ds-1", ledger,
            grant_public_key_pem=pub, signer_key_pem=priv, now=now,
        )
        assert adm.decision == AdmissionDecision.ALLOW
        return adm

    forge_payload = {
        "artifact_id": "ds-1",
        "forge_adapter_id": "forge.data.csv",
        "type": "Dataset",
        "format": "csv",
        "version": "1.0.0",
        "source": {"inlineData": {"columns": ["a", "b"], "rows": [{"a": 1, "b": 2}]}},
        "config": {},
        "mission_id": "M-1",
        "node_id": "s1",
    }
    result, _receipt = execute_forge_operation(
        adapter=MiniForgeAdapter(),
        capability_id="forge.forge",
        payload=forge_payload,
        admission=_admit("forge.forge"),
        grant_ledger=ledger,
        idempotency_store=IdempotencyStore(tmp_path / "idem.json"),
        event_log=EventLog(),
        now=now,
        grant_public_key_pem=pub,
        admission_public_key_pem=pub,
        signer_key_pem=priv,
    )
    forged = result["bytes"]
    assert forged == b"a,b\n1,2\n"

    # The STOP item's exact shape: forge.verify's payload carries the raw
    # forged bytes. Before the extension this died in canonical input
    # hashing; now the governed invocation seals SUCCESS.
    vpayload = dict(
        forge_payload,
        artifact_bytes=forged,
        expected_output_hash=result["output_hash"],
    )
    vresult, lifecycle_result = execute_via_lifecycle(
        MiniForgeAdapter(), "forge.verify", vpayload, _admit("forge.verify"),
        store_dir=tmp_path / "lifecycle-verify",
        signer_key_pem=priv, admission_public_key_pem=pub,
    )
    assert lifecycle_result["outcome"] == "success"
    assert lifecycle_result["sealed"]["receipt"]["verification_status"] == "passed"
    assert vresult["verification_status"] == "passed" and vresult["match"] is True

    # The sealed record's inputs carry the tagged encoding and decode
    # back to the EXACT original payload — artifact_bytes included.
    run, _, artifacts = _capsule_payloads(lifecycle_result)
    inputs = run["dag"]["nodes"][0]["inputs"]
    assert isinstance(inputs["payload"]["artifact_bytes"], str)
    assert inputs["payload"]["artifact_bytes"].startswith(NODE_RESULT_BYTES_TAG)
    assert decode_node_result(inputs["payload"]) == vpayload
    assert decode_node_result(inputs["payload"])["artifact_bytes"] == forged
    assert artifacts[0]["inputHash"] == hashlib.sha256(
        canonical_json_bytes(inputs)
    ).hexdigest()
