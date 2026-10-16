"""P1 IntakeV2 enforcement tests — MC-GAME-PRODUCTION-001-P1-INTAKEV2-001.

Deterministic: no time, no randomness, no network. Every assertion is a
pure function of the intake bytes + the frozen contract.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mini_concierge.intakev2 import (
    SCHEMA_ID,
    SCHEMA_VERSION,
    build_json_schema,
    canonical_hash,
    get_default_resolver,
    schema_hash,
    validate_intake_bytes,
    validate_intake_doc,
    validate_schema,
)
from mini_concierge.intakev2.schema import schema_json_text
from mini_concierge.cli.commands.intake_v2 import app as intake_v2_app

GOLDEN = Path("/home/hatch/workspace/intakes/tower-defense-ad-recreation/"
              "TOWERDEFENSE.ADRECREATION.intake-v2.json")
PINNED_HASH = "87ebf7745a6b62eda8a3c095894ffccbd9c4800fc487fc8bf5c565350535eedf"


def minimal_doc():
    """Smallest schema-valid, non-game intake document."""
    return {
        "protocol_version": "v2",
        "sigil": "TEST.MINI.V1",
        "command": "Do a small thing.",
        "intake_type": "task",
        "constraints": {
            "allow_web": False,
            "allow_tools": True,
            "max_nodes": 4,
            "max_checkpoints": 1,
            "deterministic_policy": "best_effort",
        },
        "environment": {"runtime": "local", "os": "linux",
                        "timezone": "America/Chicago"},
        "requested_deliverables": [
            {"id": "notes", "type": "md", "required": True}
        ],
        "payload": {"arena": "custom", "data": {}},
    }


def game_doc():
    d = minimal_doc()
    d["payload"]["data"] = {
        "game_scope": {"target_platform": "android",
                       "mechanics": ["tower shoots"]},
        "ip_policy": "All art must be original. Exact reproduction prohibited.",
    }
    return d


def schema_paths(doc):
    return [(e["path"], e["message"]) for e in validate_schema(doc)]


# ---------------------------------------------------------------------------
# Golden fixture
# ---------------------------------------------------------------------------

class TestGoldenFixture:
    def test_golden_validates_clean(self):
        report = validate_intake_bytes(GOLDEN.read_bytes(), source=str(GOLDEN))
        assert report["valid"] is True
        assert report["errors"] == []
        assert report["stages"] == {"parse": "passed", "schema": "passed",
                                    "semantic": "passed", "policy": "passed"}

    def test_golden_hash_reproduces_pin(self):
        doc = json.loads(GOLDEN.read_bytes().decode("utf-8"))
        assert canonical_hash(doc) == PINNED_HASH

    def test_golden_report_hash_matches_pin(self):
        report = validate_intake_bytes(GOLDEN.read_bytes())
        assert report["hash"]["digest"] == PINNED_HASH
        assert report["hash"]["algorithm"] == "sha256"

    def test_hash_deterministic_across_runs(self):
        raw = GOLDEN.read_bytes()
        h1 = validate_intake_bytes(raw)["hash"]["digest"]
        h2 = validate_intake_bytes(raw)["hash"]["digest"]
        # and across a parse/serialize round-trip of the parsed document
        doc = json.loads(raw.decode("utf-8"))
        h3 = canonical_hash(json.loads(json.dumps(doc)))
        assert h1 == h2 == h3 == PINNED_HASH

    def test_golden_game_info(self):
        report = validate_intake_bytes(GOLDEN.read_bytes())
        game = report["game"]
        assert game["is_game_intake"] is True
        assert game["rights_declared"] is True
        assert game["prohibits_reproduction"] is True
        assert game["determinism"] == "best_effort"
        assert game["target_platform"] == "android"


# ---------------------------------------------------------------------------
# Schema matrix — every rule family has a failing case
# ---------------------------------------------------------------------------

class TestSchemaMatrix:
    def test_minimal_doc_valid(self):
        assert validate_schema(minimal_doc()) == []

    def test_missing_required_field(self):
        d = minimal_doc()
        del d["sigil"]
        errs = schema_paths(d)
        assert ("$", "Missing required field: sigil") in errs

    def test_extra_top_level_property(self):
        d = minimal_doc()
        d["surprise"] = 1
        errs = schema_paths(d)
        assert ("$", "Additional properties are not allowed: surprise") in errs

    def test_extra_nested_property(self):
        d = minimal_doc()
        d["constraints"]["bogus"] = True
        errs = schema_paths(d)
        assert ("$.constraints", "Additional properties are not allowed: bogus") in errs

    def test_bad_enum(self):
        d = minimal_doc()
        d["intake_type"] = "teleport"
        errs = schema_paths(d)
        assert any(p == "$.intake_type" and "not in enum" in m for p, m in errs)

    def test_bad_sigil_pattern(self):
        d = minimal_doc()
        d["sigil"] = "lowercase bad!"
        errs = schema_paths(d)
        assert any(p == "$.sigil" and "pattern" in m for p, m in errs)

    def test_sigil_too_short(self):
        d = minimal_doc()
        d["sigil"] = "AB"
        errs = schema_paths(d)
        assert any(p == "$.sigil" and "minLength 3" in m for p, m in errs)

    def test_command_too_long(self):
        d = minimal_doc()
        d["command"] = "x" * 2001
        errs = schema_paths(d)
        assert any(p == "$.command" and "maxLength 2000" in m for p, m in errs)

    def test_max_nodes_out_of_range(self):
        d = minimal_doc()
        d["constraints"]["max_nodes"] = 257
        errs = schema_paths(d)
        assert any(p == "$.constraints.max_nodes" and "1..256" in m for p, m in errs)

    def test_bool_rejected_as_integer(self):
        d = minimal_doc()
        d["constraints"]["max_nodes"] = True
        errs = schema_paths(d)
        assert any(p == "$.constraints.max_nodes" and "Expected integer" in m
                   for p, m in errs)

    def test_string_rejected_as_boolean(self):
        d = minimal_doc()
        d["constraints"]["allow_web"] = "yes"
        errs = schema_paths(d)
        assert any(p == "$.constraints.allow_web" and "Expected boolean" in m
                   for p, m in errs)

    def test_deliverables_empty(self):
        d = minimal_doc()
        d["requested_deliverables"] = []
        errs = schema_paths(d)
        assert any(p == "$.requested_deliverables" and "1..32" in m for p, m in errs)

    def test_deliverable_bad_id(self):
        d = minimal_doc()
        d["requested_deliverables"][0]["id"] = "Bad ID!"
        errs = schema_paths(d)
        assert any(p == "$.requested_deliverables[0].id" and "pattern" in m
                   for p, m in errs)

    def test_deliverable_bad_type(self):
        d = minimal_doc()
        d["requested_deliverables"][0]["type"] = "exe"
        errs = schema_paths(d)
        assert any("not in enum" in m for p, m in errs
                   if p == "$.requested_deliverables[0].type")

    def test_attachment_bad_ref_type(self):
        d = minimal_doc()
        d["payload"]["attachments"] = [{"ref_type": "carrier_pigeon", "ref": "x"}]
        errs = schema_paths(d)
        assert any(p == "$.payload.attachments[0].ref_type" and "not in enum" in m
                   for p, m in errs)

    def test_attachments_over_limit(self):
        d = minimal_doc()
        d["payload"]["attachments"] = [{"ref_type": "url", "ref": "x"}] * 17
        errs = schema_paths(d)
        assert any(p == "$.payload.attachments" and "at most 16" in m
                   for p, m in errs)

    def test_meta_bad_datetime(self):
        d = minimal_doc()
        d["meta"] = {"created_utc": "not-a-date"}
        errs = schema_paths(d)
        assert any(p == "$.meta.created_utc" and "date-time" in m for p, m in errs)

    def test_meta_wrong_type_rejected(self):
        d = minimal_doc()
        d["meta"] = "just a string"
        errs = schema_paths(d)
        assert any(p == "$.meta" and "Expected object" in m for p, m in errs)

    def test_arena_bad_enum(self):
        d = minimal_doc()
        d["payload"]["arena"] = "metaverse"
        errs = schema_paths(d)
        assert any(p == "$.payload.arena" and "not in enum" in m for p, m in errs)

    def test_payload_data_must_be_object(self):
        d = minimal_doc()
        d["payload"]["data"] = [1, 2]
        errs = schema_paths(d)
        assert any(p == "$.payload.data" and "Expected object" in m
                   for p, m in errs)

    def test_root_non_object_rejected(self):
        errs = validate_schema([1, 2, 3])
        assert errs == [{"path": "$", "message": "Expected object, got list"}]

    def test_malformed_json(self):
        report = validate_intake_bytes(b"{not json", source="t")
        assert report["valid"] is False
        assert report["stages"]["parse"] == "failed"
        assert report["errors"][0]["path"] == "$"
        assert report["errors"][0]["message"].startswith("Malformed JSON body")

    def test_non_utf8_bytes(self):
        report = validate_intake_bytes(b"\xff\xfe{", source="t")
        assert report["valid"] is False
        assert "UTF-8" in report["errors"][0]["message"]

    def test_error_paths_deterministic(self):
        d = minimal_doc()
        del d["sigil"]
        d["intake_type"] = "nope"
        first = validate_schema(d)
        second = validate_schema(copy.deepcopy(d))
        assert first == second


# ---------------------------------------------------------------------------
# Semantic stage — game-intake rules
# ---------------------------------------------------------------------------

class TestSemantic:
    def test_non_game_intake_skips_game_rules(self):
        report = validate_intake_doc(minimal_doc())
        assert report["valid"] is True
        assert report["game"]["is_game_intake"] is False

    def test_game_without_rights_rejected(self):
        d = game_doc()
        del d["payload"]["data"]["ip_policy"]
        report = validate_intake_doc(d)
        assert report["valid"] is False
        assert report["stages"]["semantic"] == "failed"
        assert any(e["path"] == "$.payload.data.rights" and
                   e["stage"] == "semantic" for e in report["errors"])

    def test_game_with_rights_field_name(self):
        d = game_doc()
        data = d["payload"]["data"]
        data["rights"] = data.pop("ip_policy")
        assert validate_intake_doc(d)["valid"] is True

    def test_bad_engine_rejected(self):
        d = game_doc()
        d["payload"]["data"]["game_scope"]["engine"] = "playstation"
        report = validate_intake_doc(d)
        assert report["valid"] is False
        assert any("not in enum" in e["message"] for e in report["errors"]
                   if e["stage"] == "semantic")

    def test_known_engines_accepted(self):
        for engine in ("unity", "unreal", "godot", "engine_neutral"):
            d = game_doc()
            d["payload"]["data"]["game_scope"]["engine"] = engine
            assert validate_intake_doc(d)["valid"] is True, engine


# ---------------------------------------------------------------------------
# Policy stage — rights + capability admission (P1→P2 seam)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def resolver():
    return get_default_resolver()


class TestPolicy:
    def test_prohibited_reproduction_rejected(self, resolver):
        d = game_doc()
        d["command"] = "Reproduce the ad frame exactly, pixel-perfect, 1:1."
        report = validate_intake_doc(d, resolver=resolver)
        assert report["valid"] is False
        assert report["stages"]["policy"] == "failed"
        assert any(e["path"] == "$.policy.rights" and e["stage"] == "policy"
                   for e in report["errors"])

    def test_negation_not_flagged(self, resolver):
        # the golden fixture's own wording must not trip the detector
        report = validate_intake_bytes(GOLDEN.read_bytes(), resolver=resolver)
        assert report["valid"] is True

    def test_simulation_token_as_production_rejected(self, resolver):
        d = game_doc()
        d["payload"]["data"]["required_capabilities"] = [
            {"capability": "forge.graphics.png", "production": True}
        ]
        report = validate_intake_doc(d, resolver=resolver)
        assert report["valid"] is False
        err = next(e for e in report["errors"] if e["stage"] == "policy")
        assert "SIMULATION_TOKEN" in err["message"]
        assert "forge.graphics.png" in err["message"]

    def test_artifact_producing_as_production_rejected(self, resolver):
        d = game_doc()
        d["payload"]["data"]["required_capabilities"] = [
            {"capability": "forge.graphics.svg", "production": True}
        ]
        report = validate_intake_doc(d, resolver=resolver)
        assert report["valid"] is False
        err = next(e for e in report["errors"] if e["stage"] == "policy")
        assert "ARTIFACT_PRODUCING" in err["message"]

    def test_unknown_capability_as_production_rejected(self, resolver):
        d = game_doc()
        d["payload"]["data"]["required_capabilities"] = [
            {"capability": "forge.nope.unknown", "production": True}
        ]
        report = validate_intake_doc(d, resolver=resolver)
        assert report["valid"] is False

    def test_non_production_capability_allowed(self, resolver):
        d = game_doc()
        d["payload"]["data"]["required_capabilities"] = [
            {"capability": "forge.graphics.png", "production": False}
        ]
        assert validate_intake_doc(d, resolver=resolver)["valid"] is True

    def test_malformed_capability_entry_rejected(self, resolver):
        d = game_doc()
        d["payload"]["data"]["required_capabilities"] = [{"production": True}]
        report = validate_intake_doc(d, resolver=resolver)
        assert report["valid"] is False
        assert any("Missing required field: capability" in e["message"]
                   for e in report["errors"] if e["stage"] == "policy")


# ---------------------------------------------------------------------------
# Canonical schema artifact: no drift, verdict parity with JSON Schema
# ---------------------------------------------------------------------------

class TestSchemaArtifact:
    def test_shipped_schema_matches_render(self):
        shipped = Path(__file__).resolve().parent.parent / "src" / \
            "mini_concierge" / "intakev2" / SCHEMA_ID
        assert shipped.read_text(encoding="utf-8") == schema_json_text()

    def test_schema_version_pinned(self):
        assert SCHEMA_VERSION == "2.0.0"
        assert SCHEMA_ID == "intake_v2.schema.json"

    def test_jsonschema_verdict_parity(self):
        import jsonschema
        from jsonschema import Draft202012Validator, FormatChecker

        validator = Draft202012Validator(build_json_schema(),
                                        format_checker=FormatChecker())
        corpus = [minimal_doc(), game_doc(),
                  json.loads(GOLDEN.read_bytes().decode("utf-8"))]
        bad = minimal_doc()
        del bad["sigil"]
        corpus.append(bad)
        bad2 = minimal_doc()
        bad2["intake_type"] = "nope"
        corpus.append(bad2)
        bad3 = minimal_doc()
        bad3["payload"]["arena"] = "nope"
        corpus.append(bad3)
        bad4 = minimal_doc()
        bad4["extra"] = 1
        corpus.append(bad4)
        bad5 = minimal_doc()
        bad5["constraints"]["max_nodes"] = 999
        corpus.append(bad5)
        for doc in corpus:
            expected = validate_schema(doc) == []
            assert validator.is_valid(doc) == expected, \
                f"verdict divergence on {doc.get('sigil')}"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

class TestCli:
    def test_validate_golden_exit_0(self, tmp_path):
        runner = CliRunner()
        result = runner.invoke(intake_v2_app, ["validate", str(GOLDEN)])
        assert result.exit_code == 0, result.output
        body = json.loads(result.output)
        assert body["valid"] is True
        assert body["hash"]["digest"] == PINNED_HASH

    def test_validate_bad_exit_1(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text(json.dumps({"sigil": "bad"}), encoding="utf-8")
        runner = CliRunner()
        result = runner.invoke(intake_v2_app, ["validate", str(bad)])
        assert result.exit_code == 1
        body = json.loads(result.output)
        assert body["valid"] is False
        assert len(body["errors"]) > 0

    def test_validate_missing_file_exit_2(self):
        runner = CliRunner()
        result = runner.invoke(intake_v2_app,
                               ["validate", "/tmp/does-not-exist-xyz.json"])
        assert result.exit_code == 2

    def test_validate_output_file(self, tmp_path):
        out = tmp_path / "receipt.json"
        runner = CliRunner()
        result = runner.invoke(intake_v2_app,
                               ["validate", str(GOLDEN), "--output", str(out)])
        assert result.exit_code == 0
        saved = json.loads(out.read_text(encoding="utf-8"))
        assert saved["valid"] is True
        assert saved["hash"]["digest"] == PINNED_HASH

    def test_hash_golden(self):
        runner = CliRunner()
        result = runner.invoke(intake_v2_app, ["hash", str(GOLDEN)])
        assert result.exit_code == 0, result.output
        body = json.loads(result.output)
        assert body["ok"] is True
        assert body["hash"] == PINNED_HASH

    def test_hash_rejects_invalid(self, tmp_path):
        bad = tmp_path / "bad.json"
        bad.write_text(json.dumps({"sigil": "bad"}), encoding="utf-8")
        runner = CliRunner()
        result = runner.invoke(intake_v2_app, ["hash", str(bad)])
        assert result.exit_code == 1

    def test_inspect_golden(self):
        runner = CliRunner()
        result = runner.invoke(intake_v2_app, ["inspect", str(GOLDEN)])
        assert result.exit_code == 0, result.output
        assert "TOWERDEFENSE.ADRECREATION.V1" in result.output
        assert "VALID" in result.output
