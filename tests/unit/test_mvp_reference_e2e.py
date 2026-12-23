"""Mission 02 integration test: the §6 reference mission end-to-end.

Runs the full backend path on the ruled test adapter and asserts the
mission closes with all four evidence checks passing and a signed receipt.
"""

import json

from mini_concierge.cli.core.crypto import generate_keypair, verify_payload
from mini_concierge.mvp.reference import run_reference_mission


def _keys():
    priv, pub = generate_keypair()
    return priv.decode(), pub.decode()


def test_reference_mission_end_to_end(tmp_path):
    priv, pub = _keys()
    report = run_reference_mission(
        tmp_path / "run",
        operator="op",
        private_key_pem=priv,
        public_key_pem=pub,
    )
    assert report["final_state"] == "CLOSED"
    assert all(v["ok"] for v in report["checks"].values())
    assert report["review_remaining_work"] == ["review and close"]

    # Durable receipt exists and is signed.
    receipt_path = tmp_path / "run" / f"{report['receipt_id']}.json"
    assert receipt_path.exists()
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["grant_id"] == report["grant_id"]
    assert receipt["admission_id"] == report["admission_id"]
    canonical = json.dumps(
        {k: v for k, v in receipt.items() if k != "signature"},
        sort_keys=True, separators=(",", ":"),
    ).encode()
    import os
    os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"] = pub
    try:
        assert verify_payload(canonical, receipt["signature"]) is True
    finally:
        del os.environ["MINICONCIERGE_PUBLIC_KEY_PEM"]

    # Durable state survived: mission store + queue + event log on disk.
    assert (tmp_path / "run" / "missions.jsonl").exists()
    assert (tmp_path / "run" / "queue" / "queue.json").exists()
    assert (tmp_path / "run" / "eventlog.json").exists()


def test_reference_mission_deterministic_shape(tmp_path):
    priv, pub = _keys()
    r1 = run_reference_mission(tmp_path / "run1", operator="op",
                               private_key_pem=priv, public_key_pem=pub)
    r2 = run_reference_mission(tmp_path / "run2", operator="op",
                               private_key_pem=priv, public_key_pem=pub)
    # IDs differ (fresh UUIDs) but the path shape is identical.
    assert r1["final_state"] == r2["final_state"] == "CLOSED"
    assert set(r1["checks"]) == set(r2["checks"])
    assert all(v["ok"] for v in r2["checks"].values())
