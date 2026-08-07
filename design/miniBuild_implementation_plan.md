# Implementation Plan: miniBuild Deterministic Execution Pipeline (v1.0.0 Approved)

This plan outlines the architecture, specification, and codebase integrations required to implement **miniBuild**—a deterministic, capsulized execution pipeline within the `miniConcierge` ecosystem. The pipeline unifies prompt-bundle processing, deterministic token-span packaging (TUBz), Hyperdimensional Computing (miniHDC), local SLM simulation (miniSLM), unique execution calltraces, and ALPOmega interpreter session validation.

## User Review Required

> [!IMPORTANT]
> The backend API controller `/api/slm/inference` requires signed requests. The implementation will add a schema-compliant mock service that validates the signature nonce and returns a detailed graph of the execution.
>
> To support strict offline validation, the hyperdimensional computing (HDC) layer in the Python pipeline will generate deterministic $1024$-dimension bipolar vectors. This is fully self-contained and does not require external database or library dependencies (like `numpy`).

## Open Questions

> [!NOTE]
> Are there any specific tokenizers or dictionaries (alphabets) you would like us to pre-populate for the Python-based HDC encoder? Otherwise, we will default to a character/word-level hash-based orthogonal base vector generator. (Defaulting to hash-based base vector generation).

---

## Proposed Changes

### Documentation & Specifications

#### [NEW] [miniBuild_specification.md](file:///c:/Users/yumja/miniConcierge_MVP_v0/docs/design/miniBuild_specification.md)
* Create a detailed 500+ line architecture specification document detailing the mathematical formulations of miniHDC (bipolar hypervectors, sequence rotation, cosine similarity), TUBz layout structure, ALPOmega interpreter execution contexts, and the deterministic pipeline lifecycle.

#### [NEW] [miniBuild_implementation_plan.md](file:///c:/Users/yumja/miniConcierge_MVP_v0/docs/design/miniBuild_implementation_plan.md)
* Save a copy of this versioned implementation plan under the design directory for auditability.

---

### CLI & Python Pipeline Integration

#### [MODIFY] [mini_concierge_cli.py](file:///c:/Users/yumja/miniConcierge_MVP_v0/scripts/mini_concierge_cli.py)
* Add a `minibuild` namespace Typer application.
* Expose commands:
  * `run(version: str)`: Executes the miniBuild pipeline for the specified prompt pack version, generating compliance capsules, calltraces, and HDC/TUBz outputs.
  * `status(version: str)`: Inspects execution logs and results.

#### [NEW] [minibuild_pipeline.py](file:///c:/Users/yumja/miniConcierge_MVP_v0/worker/minibuild_pipeline.py)
* Implement the core pipeline sequence:
  1. **DAG Compiler**: Sorts prompt nodes (e.g. `NODE_081` to `NODE_090`).
  2. **miniHDC Memory**: Implements a seeded bipolar generator ($\pm 1$, dimension $d=1024$), shift-rotation position permutation ($\rho$), binding ($\odot$), and bundling ($\oplus$).
  3. **TUBz Builder**: Formulates Token Unit Boxes encapsulating token spans, hypervectors, and validation hooks.
  4. **ALPOmega Session**: Extracts and executes ALPOmega code blocks using the `alpomega` package, logging standard out and variables.
  5. **Calltrace Generator**: Emits a unique calltrace identifier `TR-v<version>-<node_id>-<timestamp_hash>`.
  6. **Capsule Sealer**: Signs/seals the aggregate results to `results/<version>/minibuild_capsules.json` and updates the ledger.

---

### C# Backend API

#### [NEW] [SlmController.cs](file:///c:/Users/yumja/miniConcierge_MVP_v0/services/api/SlmController.cs)
* Implement `SlmController` under `[Route("api/slm")]` handling `GET /api/slm/inference`.
* Validate the signature nonce.
* Output a JSON payload strictly conforming to the AJV schema in `SLMResultPanel.vue` (contains `dagId`, `graph` nodes/edges of the prompt pack steps, `tokensUsed`, and any compliance warnings).

---

### Verification Plan

### Automated Tests
* Create `tests/test_minibuild.py` to assert:
  * Determinism of HDC encoder and TUBz hashes.
  * Correctness of ALPOmega program execution and context extraction.
  * Consistency of generated calltraces.
* Run tests with:
  ```powershell
  pytest tests/
  ```

### Manual Verification
* Run the pipeline command:
  ```powershell
  python scripts/mini_concierge_cli.py minibuild run v1.0.10
  ```
* Build and run the .NET API server:
  ```powershell
  cd services/api
  dotnet build
  dotnet run
  ```
* Inspect the browser dashboard cockpit view, confirming the `SLMResultPanel` populates with the compiled miniBuild execution graph when Sentinel approval events occur.
