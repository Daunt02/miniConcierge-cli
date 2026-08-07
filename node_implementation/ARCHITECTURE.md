# System Architecture & Component Mapping

The Node.js implementation of miniConcierge replicates the deterministic execution capabilities of the original C# and Python runtimes.

```
       +─────────────────────────────────────────────────────────+
       │                      CLI (packages/cli)                 │
       +────────────────────────────┬────────────────────────────+
                                    │
                                    v
       +─────────────────────────────────────────────────────────+
       │                   Core (packages/core)                  │
       │  (Serialization, Hashing, WORM Vault, Sentinel, Gates)  │
       +────────────────────────────┬────────────────────────────+
                                    │
                                    v
       +─────────────────────────────────────────────────────────+
       │                Interpreter (packages/alpomega)          │
       │            (Lexer, AST Parser, Scoped Evaluator)        │
       +────────────────────────────┬────────────────────────────+
                                    │
                                    v
       +─────────────────────────────────────────────────────────+
       │                 UI Cockpit (packages/frontend)          │
       +─────────────────────────────────────────────────────────+
```

## Subpackage Invariants

### 1. `packages/cli` (Command namespace interface)
- Uses `commander` to map subcommands and route flags.
- Validates user input strings to prevent argument shell injections.

### 2. `packages/core` (Compliance engine core)
- **Serialization**: Stable sorted key JSON generation complying with RFC-8785.
- **Hashing**: SHA-256 state hashing utility with `sha256:` prefixing.
- **WORM Ledger**: Append-only log stream writing with file-level concurrency locks.
- **Sentinel**: Intercepts adapter calls to enforce capability effect ceilings (READ, WRITE, TRANSACT).
- **Checkpoints**: Sequential gate control running validations C0 through C4.

### 3. `packages/alpomega` (Language interpreter)
- **Lexer**: $O(N)$ linear scanner without regex backtracking vulnerabilities.
- **Parser**: Recursive descent compiler compiling scripts to AST structures up to depth 10.
- **Interpreter**: Lexically scoped evaluator supporting seed-based Mulberry32 deterministic PRNG calculations.

### 4. `packages/frontend` (Cockpit console UI)
- Glassmorphic sovereign dark mode UI.
- SSE telemetry stream client rendering Stepper indicators for active gate operations.

## Subsystems Integration
- **miniAuto**: Updates learning rate weights simplex ($\Delta$) and reputation vectors using expert rating interfaces.
- **Agora**: VCG auction bidding consensus resolves task weights.
- **Arena**: Turn-based VM sandboxed simulations model multi-agent dialogue.
- **miniHDC**: Holographic binding ($\odot$) and bundle addition ($\oplus$) of vectors.
- **TUBz**: Multi-dimensional vectors projection to SVG coordinates.
