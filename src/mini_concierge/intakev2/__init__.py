"""IntakeV2 — canonical contract enforcement (MC-GAME-PRODUCTION-001 P1).

Native, governed, machine-enforced IntakeV2: schema validation, semantic
validation, policy validation, canonical normalization, deterministic
hashing, and sealed validation receipts.

This namespace is the canonical IntakeV2. It is intentionally separate from
``mini_concierge.mini_concierge.core.intake``'s older portal/scrape
``IntakeV2`` class, which is a different, pre-existing concept and is left
untouched (see docs/game-production/INTAKEV2.md, "naming debt").
"""

from mini_concierge.intakev2.pipeline import (
    MISSION_ID,
    STAGE_ORDER,
    canonical_bytes,
    canonical_hash,
    get_default_resolver,
    hash_intake_file,
    is_game_intake,
    parse_intake_bytes,
    seal_report,
    validate_intake_bytes,
    validate_intake_doc,
    validate_intake_file,
)
from mini_concierge.intakev2.schema import (
    DEVIATIONS,
    LEVELS,
    SCHEMA_ID,
    SCHEMA_SOURCE,
    SCHEMA_VERSION,
    build_json_schema,
    schema_hash,
    schema_json_text,
    validate_schema,
)

__all__ = [
    "MISSION_ID",
    "STAGE_ORDER",
    "DEVIATIONS",
    "LEVELS",
    "SCHEMA_ID",
    "SCHEMA_SOURCE",
    "SCHEMA_VERSION",
    "build_json_schema",
    "canonical_bytes",
    "canonical_hash",
    "get_default_resolver",
    "hash_intake_file",
    "is_game_intake",
    "parse_intake_bytes",
    "schema_hash",
    "schema_json_text",
    "seal_report",
    "validate_intake_bytes",
    "validate_intake_doc",
    "validate_intake_file",
    "validate_schema",
]
