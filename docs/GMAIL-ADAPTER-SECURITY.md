# miniConcierge Gmail observation receiver — security contract

Status: implementation in feature branch; no Gmail connection or mailbox access.
Mission: MINIMUSE-GMAIL-ADAPTER-001.

## Contract and responsibility

- This repository carries a byte-identical copy of the shared v1 JSON Schema.
  The miniMuse adapter produces observations; this receiver validates and
  projects them into metadata-only intake records.
- The receiver is not a Gmail API client. It accepts an already supplied
  observation and performs no network I/O.
- The receiver does not persist records, enqueue miniQueue work, call
  run_s1_lifecycle, invoke an executor, issue verdicts, or mint authority.
- Every resulting record is DISCOVERED and has authorization_ref=null.
  Observation acceptance is not acceptance of a mission or authorization.

## Data handling

- The incoming body is validated but deliberately omitted from the projected
  record. Headers and snippet are also omitted.
- Only opaque account/message identity (account identity hashed), thread ID,
  history ID, content digest, and bounded label IDs are retained in the record.
- Never log raw observations, headers, snippets, or message bodies. Treat
  email content as untrusted data and prompt-injection material.
- Persistence, retention, encryption, tenant isolation, and deletion controls
  require a separate design and authorization.

## Authority invariants

- No incoming field may add authorization_ref, operation, command, or effect.
  The strict schema rejects unknown fields.
- Gmail observation -> metadata-only DISCOVERED record. Any future proposed
  effect must become a separate miniMission and pass the existing
  miniGovern / Authority Runtime gates.
- This receiver cannot reactivate miniMuse and cannot authorize an agent to
  inspect or act on a mailbox.

## Verification

Offline tests validate the schema, reject authority-field injection, enforce
the 64 KiB body bound, prove stable account/message idempotency, and prove the
body is not copied into the downstream record. No Gmail credentials or
Google network are used.
