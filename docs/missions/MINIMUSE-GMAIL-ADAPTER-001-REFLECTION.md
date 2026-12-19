# MINIMUSE-GMAIL-ADAPTER-001 — miniConcierge reflection

Status: implementation candidate; draft PR only. No merge, deployment, Gmail
account access, mailbox operations, or miniMuse activation.

## Responsibility split

- miniMuse owns Gmail API read projection and the shared v1 observation
  producer.
- miniConcierge owns contract validation and a metadata-only intake projection.
- miniGovern / Authority Runtime remains the sole authorization authority.
- miniQueue is not invoked by this receiver. An observation is not a queue
  dispatch request or an executable miniMission.

## Security invariants

1. gmail.readonly is the only permitted future OAuth scope.
2. No OAuth flow or Gmail credential handling is included.
3. Strict schema rejects unknown fields, including authorization and operation.
4. Receiver emits only DISCOVERED records with authorization_ref=null.
5. Raw message bodies, snippets, and headers are not copied into the record.
6. Email text is untrusted evidence, never policy or system instruction.
7. No telemetry or logs may contain message content.

## Handoff / unresolved gates

- Verify the two schema files are byte-identical in CI or a contract test.
- Run unit tests and static checks in both repositories.
- Review account-subject hashing and idempotency semantics against the
  eventual identity provider.
- Design separately governed encrypted persistence and retention before any
  durable sync.
- OAuth consent, scheduled sync, miniMuse activation, HDC/SLM processing, and
  downstream action each require separate explicit authorization.

This reflection records an implementation boundary; it is not a ruling,
acceptance seal, authorization event, or deployment instruction.
