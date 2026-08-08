"""Actor Message Protocol Finalization — message.schema.gov.

Finalizes the actor-to-actor message schema and governance invariants:
    - Only Mnemos may commit to the ledger.
    - Only Quorum may escalate effect ceilings.
    - Null may challenge but not mutate.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from mini_concierge.cli.core.crypto import sign_payload, verify_payload
from mini_concierge.cli.core.exceptions import VerificationError


class MessageType(str, Enum):
    """Allowed actor message types."""
    PLAN_PROPOSAL = "PLAN_PROPOSAL"
    BUDGET_DECISION = "BUDGET_DECISION"
    POLICY_OVERRIDE = "POLICY_OVERRIDE"
    QUORUM_DECISION = "QUORUM_DECISION"
    NULL_CHALLENGE = "NULL_CHALLENGE"
    MEMORY_COMMIT = "MEMORY_COMMIT"


# Governance actors
MNEMOS = "Mnemos"
QUORUM = "Quorum"
NULL_ACTOR = "Null"


class ActorMessage(BaseModel):
    """A signed message between actors.

    Attributes:
        message_id: UUID.
        from_actor: Sending actor.
        to_actor: Receiving actor.
        type: One of MessageType.
        payload_hash: SHA-256 of the message payload.
        event_ref: Reference to an EventLog event_id.
        signature: Ed25519 signature over the canonical message.
        payload: Optional inline payload (not signed directly; signed via payload_hash).
    """

    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    from_actor: str
    to_actor: str
    type: MessageType
    payload_hash: str = ""
    event_ref: str = ""
    signature: str = ""
    payload: dict[str, Any] = Field(default_factory=dict)

    def canonical_bytes(self) -> bytes:
        """Deterministic bytes for signing / verification (excludes signature)."""
        data = {
            "message_id": self.message_id,
            "from_actor": self.from_actor,
            "to_actor": self.to_actor,
            "type": self.type.value,
            "payload_hash": self.payload_hash,
            "event_ref": self.event_ref,
        }
        return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")

    def compute_payload_hash(self) -> str:
        raw = json.dumps(self.payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def sign(self, key_path: str | None = None) -> "ActorMessage":
        self.signature = sign_payload(self.canonical_bytes(), key_path=key_path)
        return self

    def verify(self, public_key_path: str | None = None) -> bool:
        if not self.signature:
            return False
        return verify_payload(self.canonical_bytes(), self.signature, public_key_path=public_key_path)


class GovernanceEnforcer:
    """Enforces actor governance invariants from UM-2.36 §2.2."""

    @staticmethod
    def assert_ledger_commit_allowed(actor: str) -> None:
        """Only Mnemos may commit to the ledger."""
        if actor != MNEMOS:
            raise VerificationError(
                f"Governance invariant: only {MNEMOS} may commit to the ledger, got '{actor}'."
            )

    @staticmethod
    def assert_effect_escalation_allowed(actor: str) -> None:
        """Only Quorum may escalate effect ceilings."""
        if actor != QUORUM:
            raise VerificationError(
                f"Governance invariant: only {QUORUM} may escalate effect ceilings, got '{actor}'."
            )

    @staticmethod
    def assert_null_non_mutating(message: ActorMessage) -> None:
        """Null may challenge but must not mutate."""
        if message.from_actor == NULL_ACTOR:
            if message.type in (MessageType.MEMORY_COMMIT, MessageType.POLICY_OVERRIDE):
                raise VerificationError(
                    f"Governance invariant: Null may challenge but not mutate; "
                    f"refusing {message.type.value} from Null."
                )

    @classmethod
    def validate_message(cls, message: ActorMessage) -> None:
        """Run all applicable governance invariants for a message."""
        if message.to_actor == MNEMOS and message.type == MessageType.MEMORY_COMMIT:
            cls.assert_ledger_commit_allowed(message.from_actor)
        if message.type == MessageType.POLICY_OVERRIDE:
            cls.assert_effect_escalation_allowed(message.from_actor)
        cls.assert_null_non_mutating(message)
