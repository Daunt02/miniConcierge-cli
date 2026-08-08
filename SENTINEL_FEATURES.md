# SENTINEL Telemetry Architecture and Feature Manual

This document details the capabilities, mathematical foundations, protocol specifications, and CLI references of the **SENTINEL** telemetry system integrated into the **miniConcierge** platform.

---

## 1. System Features & Capabilities

SENTINEL replaces noisy chronological logs with a deterministic, event-driven, hyperdimensional observability framework.

### 1.1 Kairos-Potentiate (Event-Potential Detection)
- **Math**: Evaluates the Euclidean derivative magnitude of state-changes between consecutive checkpoints:
  $$\delta(t) = \| V(t) - V(t-\Delta) \|$$
- **Trigger**: Emits a `KairosEvent` signed envelope if $\delta(t) > \theta$ (threshold configured in `minibuild_manifest.json`).
- **Use Case**: Instantly alerts operators when transition states spike (e.g., locking resources or spawning virtual machine sandboxes).

### 1.2 Inverse-Artifact Detection (Negative-Space Anomaly)
- **Math**: Compares runtime state hypervector $V(t)$ to a registered baseline vector $B$ via cosine similarity:
  $$\sigma = 1.0 - \frac{V(t) \cdot B}{\|V(t)\| \|B\|}$$
- **Trigger**: Emits an `InverseArtifactEvent` if $\sigma > \mu$ (deviation threshold).
- **Use Case**: Identifies missing steps in execution chains, such as unreleased lock tags or un-cleared memory caches.

### 1.3 miniSLM Telemetry Translation
- Translates raw event data into human-readable messages using a greedy temperature=0.0 strategy, simulating a local frozen 3M parameter transformer (`miniSLM-v0.3`).
- All messages are deterministic and mapped strictly based on event contexts.

---

## 2. Wire-format (Protobuf v3 Schema)

Each telemetry event is packaged into a secure `Envelope` structured as follows:

```proto
syntax = "proto3";
package sentinel;

message Envelope {
  uint64 sequence = 1;
  string source_id = 2;
  google.protobuf.Timestamp timestamp = 3;
  string version = 4;
  bytes signature = 5;

  oneof payload {
    KairosEvent kairos = 6;
    InverseArtifactEvent artifact = 7;
  }
}
```

Every envelope is cryptographically signed using the local platform key, ensuring non-repudiation and enabling audit trails inside Digest Capsules.

---

## 3. CLI Command Reference

Exposed via `python -m cli.main sentinel <COMMAND>`:

| Command | Args / Options | Purpose |
|---|---|---|
| `watch` | `[TARGET] [-k] [-t] [-i] [-d] [-s] [-a]` | Live watch telemetry flow and SLM comments. |
| `trace` | `[PID] [-f] [--max-events]` | Attach hooks to a running process. |
| `baseline` | `[TARGET] [-o]` | Record a golden run hypervector representation. |
| `export` | `[OUTPUT] [--format]` | Dump in-memory telemetry log. |
| `config` | `show` or `set [key=val]` | Inspect or modify telemetry variables. |
