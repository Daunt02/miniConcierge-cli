"""Tests for the SpeedMode decision-schema validator (SPEEDMODE-S2).

One test family per validator rule, plus adversarial cases. The validator is
fail-closed: every non-conforming schema below must be REJECTED with specific
reasons naming the failed rule.
"""
import pytest

from mini_muse.schema_validator import (
    RULE_ORDER,
    ConformanceReport,
    validate_schema,
)


def make_decision(decision_id="d1", n_options=2, **overrides):
    decision = {
        "decision_id": decision_id,
        "prompt": "Choose.",
        "options": [
            {"option_id": "A", "label": "Alpha"},
            {"option_id": "B", "label": "Beta"},
            {"option_id": "C", "label": "Gamma"},
            {"option_id": "D", "label": "Delta"},
            {"option_id": "E", "label": "Epsilon"},
        ][:n_options],
    }
    decision.update(overrides)
    return decision


def make_schema(*decisions):
    return {"decisions": list(decisions)}


def failed_rules(report):
    return report.rules_failed


# --- family: valid schemas ---------------------------------------------------

class TestValidSchemas:
    def test_minimal_valid_schema_is_presentable(self):
        report = validate_schema(make_schema(make_decision()))
        assert report.conformant is True
        assert report.verdict == "PRESENTABLE"
        assert report.failures == ()
        assert report.decisions_checked == 1

    def test_bare_list_form_is_accepted(self):
        report = validate_schema([make_decision("d1"), make_decision("d2")])
        assert report.conformant is True
        assert report.decisions_checked == 2

    def test_all_optional_fields_valid(self):
        report = validate_schema(
            make_schema(
                make_decision(
                    "d1",
                    default_option="A",
                    depends_on=[],
                    clarification_required=True,
                    authorization_action=False,
                )
            )
        )
        assert report.conformant is True

    def test_five_options_is_the_upper_bound(self):
        report = validate_schema(make_schema(make_decision(n_options=5)))
        assert report.conformant is True

    def test_null_flags_treated_as_absent(self):
        report = validate_schema(
            make_schema(
                make_decision(
                    clarification_required=None, authorization_action=None
                )
            )
        )
        assert report.conformant is True

    def test_empty_schema_is_vacuously_conformant(self):
        report = validate_schema({"decisions": []})
        assert report.conformant is True
        assert report.verdict == "PRESENTABLE"


# --- family: option-count ----------------------------------------------------

class TestOptionCount:
    def test_one_option_rejected(self):
        report = validate_schema(make_schema(make_decision(n_options=1)))
        assert report.verdict == "REJECTED"
        assert "option-count" in failed_rules(report)

    def test_six_options_rejected(self):
        decision = make_decision(n_options=5)
        decision["options"].append({"option_id": "F", "label": "Zeta"})
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "option-count" in failed_rules(report)

    def test_zero_options_rejected(self):
        report = validate_schema(make_schema(make_decision(n_options=0)))
        assert report.verdict == "REJECTED"
        assert "option-count" in failed_rules(report)

    def test_missing_options_rejected(self):
        decision = make_decision()
        del decision["options"]
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "option-count" in failed_rules(report)


# --- family: option-id-unique -------------------------------------------------

class TestOptionIdUnique:
    def test_duplicate_option_ids_rejected(self):
        decision = make_decision()
        decision["options"].append({"option_id": "A", "label": "Alpha again"})
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "option-id-unique" in failed_rules(report)
        assert any("A" in f.detail for f in report.failures)


# --- family: default-in-options ------------------------------------------------

class TestDefaultInOptions:
    def test_default_outside_option_set_rejected(self):
        report = validate_schema(
            make_schema(make_decision(default_option="Z"))
        )
        assert report.verdict == "REJECTED"
        assert "default-in-options" in failed_rules(report)

    def test_non_string_default_rejected(self):
        report = validate_schema(make_schema(make_decision(default_option=1)))
        assert report.verdict == "REJECTED"
        assert "default-in-options" in failed_rules(report)

    def test_null_default_is_absent(self):
        report = validate_schema(
            make_schema(make_decision(default_option=None))
        )
        assert report.conformant is True


# --- family: depends-on-resolves ----------------------------------------------

class TestDependsOnResolves:
    def test_dangling_reference_rejected(self):
        report = validate_schema(
            make_schema(make_decision("d1", depends_on=["ghost"]))
        )
        assert report.verdict == "REJECTED"
        assert "depends-on-resolves" in failed_rules(report)

    def test_non_string_entry_rejected(self):
        report = validate_schema(
            make_schema(make_decision("d1", depends_on=[42]))
        )
        assert report.verdict == "REJECTED"
        assert "depends-on-resolves" in failed_rules(report)

    def test_depends_on_not_a_list_rejected(self):
        report = validate_schema(
            make_schema(make_decision("d1", depends_on="d2"))
        )
        assert report.verdict == "REJECTED"
        assert "depends-on-resolves" in failed_rules(report)

    def test_valid_dependency_passes(self):
        report = validate_schema(
            make_schema(
                make_decision("d1"),
                make_decision("d2", depends_on=["d1"]),
            )
        )
        assert report.conformant is True


# --- family: depends-on-acyclic -------------------------------------------------

class TestDependsOnAcyclic:
    def test_two_node_cycle_rejected(self):
        report = validate_schema(
            make_schema(
                make_decision("d1", depends_on=["d2"]),
                make_decision("d2", depends_on=["d1"]),
            )
        )
        assert report.verdict == "REJECTED"
        assert "depends-on-acyclic" in failed_rules(report)
        assert any("d1" in f.detail and "d2" in f.detail for f in report.failures)

    def test_self_loop_rejected(self):
        report = validate_schema(
            make_schema(make_decision("d1", depends_on=["d1"]))
        )
        assert report.verdict == "REJECTED"
        assert "depends-on-acyclic" in failed_rules(report)

    def test_three_node_cycle_rejected(self):
        report = validate_schema(
            make_schema(
                make_decision("d1", depends_on=["d3"]),
                make_decision("d2", depends_on=["d1"]),
                make_decision("d3", depends_on=["d2"]),
            )
        )
        assert report.verdict == "REJECTED"
        assert "depends-on-acyclic" in failed_rules(report)

    def test_valid_dag_passes(self):
        report = validate_schema(
            make_schema(
                make_decision("d1"),
                make_decision("d2", depends_on=["d1"]),
                make_decision("d3", depends_on=["d1", "d2"]),
            )
        )
        assert report.conformant is True


# --- family: flags-boolean ------------------------------------------------------

class TestFlagsBoolean:
    @pytest.mark.parametrize("flag", ["clarification_required", "authorization_action"])
    def test_integer_flag_rejected(self, flag):
        report = validate_schema(make_schema(make_decision(**{flag: 1})))
        assert report.verdict == "REJECTED"
        assert "flags-boolean" in failed_rules(report)

    @pytest.mark.parametrize("flag", ["clarification_required", "authorization_action"])
    def test_string_flag_rejected(self, flag):
        report = validate_schema(make_schema(make_decision(**{flag: "yes"})))
        assert report.verdict == "REJECTED"
        assert "flags-boolean" in failed_rules(report)

    @pytest.mark.parametrize("flag", ["clarification_required", "authorization_action"])
    def test_true_false_accepted(self, flag):
        for value in (True, False):
            report = validate_schema(make_schema(make_decision(**{flag: value})))
            assert report.conformant is True


# --- family: stable-ids ----------------------------------------------------------

class TestStableIds:
    def test_missing_decision_id_rejected(self):
        decision = make_decision()
        del decision["decision_id"]
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)

    def test_empty_decision_id_rejected(self):
        report = validate_schema(make_schema(make_decision(decision_id="  ")))
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)

    def test_duplicate_decision_ids_rejected(self):
        report = validate_schema(
            make_schema(make_decision("dup"), make_decision("dup"))
        )
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)

    def test_option_missing_option_id_rejected(self):
        decision = make_decision()
        decision["options"][0] = {"label": "No id"}
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)

    def test_empty_option_id_rejected(self):
        decision = make_decision()
        decision["options"][0] = {"option_id": "", "label": "Empty"}
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)

    def test_non_mapping_decision_rejected(self):
        report = validate_schema({"decisions": ["not-a-decision"]})
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)

    def test_non_mapping_option_rejected(self):
        decision = make_decision()
        decision["options"][0] = "not-an-option"
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "stable-ids" in failed_rules(report)


# --- family: fail-closed ----------------------------------------------------------

class TestFailClosed:
    def test_multiple_failures_all_reported(self):
        decision = make_decision(
            n_options=1, default_option="Z", depends_on=["ghost"]
        )
        report = validate_schema(make_schema(decision))
        assert report.verdict == "REJECTED"
        assert "option-count" in failed_rules(report)
        assert "default-in-options" in failed_rules(report)
        assert "depends-on-resolves" in failed_rules(report)
        assert len(report.failures) >= 3

    def test_string_schema_rejected_with_shape_reason(self):
        report = validate_schema("not a schema")
        assert report.verdict == "REJECTED"
        assert "schema-shape" in failed_rules(report)
        assert report.decisions_checked == 0

    def test_none_schema_rejected(self):
        report = validate_schema(None)
        assert report.verdict == "REJECTED"
        assert "schema-shape" in failed_rules(report)

    def test_decisions_not_a_list_rejected(self):
        report = validate_schema({"decisions": "d1"})
        assert report.verdict == "REJECTED"
        assert "schema-shape" in failed_rules(report)

    def test_rejection_never_presentable(self):
        # every failure mode above shares one property: verdict != PRESENTABLE
        bad = [
            make_schema(make_decision(n_options=1)),
            make_schema(make_decision(decision_id="")),
            "garbage",
            {"decisions": [{"decision_id": "x"}]},
        ]
        for schema in bad:
            report = validate_schema(schema)
            assert report.verdict == "REJECTED"
            assert report.conformant is False


# --- report API --------------------------------------------------------------------

class TestReportApi:
    def test_rules_passed_lists_clean_rules_in_order(self):
        report = validate_schema(make_schema(make_decision()))
        assert report.rules_passed == RULE_ORDER
        assert report.rules_failed == ()

    def test_rules_failed_subset_in_order(self):
        report = validate_schema(make_schema(make_decision(n_options=1)))
        assert "option-count" in report.rules_failed
        assert "option-count" not in report.rules_passed
        assert list(report.rules_failed) == sorted(
            report.rules_failed, key=RULE_ORDER.index
        )

    def test_failure_carries_rule_decision_and_detail(self):
        report = validate_schema(
            make_schema(make_decision("d9", depends_on=["ghost"]))
        )
        assert len(report.failures) == 1
        failure = report.failures[0]
        assert failure.rule == "depends-on-resolves"
        assert failure.decision_id == "d9"
        assert "ghost" in failure.detail

    def test_report_is_immutable(self):
        report = validate_schema(make_schema(make_decision()))
        with pytest.raises(Exception):
            report.failures = ()  # frozen dataclass
        assert isinstance(report, ConformanceReport)
