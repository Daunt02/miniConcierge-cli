# miniConcierge Cryptographic Key Lifecycle

This document describes the workflow for generating, rotating, and managing cryptographic keys used in the miniConcierge ecosystem. Security and immutability are guaranteed via C4 Capsule signatures and Temporal Execution traces.

## 1. Key Generation
- Worker Nodes and Verification Layers use ED25519 or RSA-4096 keys to sign C4 capsules.
- Private keys must be injected into the worker environment securely (e.g. via `MINICONCIERGE_WORKER_KEY` environment variables).

## 2. API Tokens
- The interaction between the CLI, the React UI, and the Backend Stub relies on a Bearer Token model.
- The `MINICONCIERGE_API_TOKEN` environment variable must be set on both the backend service and the client surfaces.
- For local development and production deployments, token validation is STRICTLY ENFORCED. Omitting the token or providing an invalid one will result in a `401 Unauthorized` block.

## 3. C4 Capsule Signing
- When an execution intent completes or a prompt pack is compiled (TUBz), a **C4 Capsule** is generated.
- The capsule contains a `signature` field computed over the SHA-256 hash of the `ast_plan` or vault contents.
- Changing the contents invalidates the signature, triggering a Temporal Paradox warning on the next verification pass (`civ verify`).

## 4. Key Rotation
- If a worker key is compromised, it must be rotated.
- The CLI command `miniConcierge vault sign-capsule <capsule_id>` allows an administrator to resign an existing payload with a new key.
- A secondary audit (`civ audit-export`) will log the rotation in the Ephemeral Validation Ledger.
