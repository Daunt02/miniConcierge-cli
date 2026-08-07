# How-to Report: miniBuild Pipeline Execution & Validation

This guide provides instructions on how to use, execute, and verify the newly implemented **miniBuild** deterministic execution pipeline.

---

## 1. Running the compilation pipeline via the CLI

The `miniBuild` pipeline can compile any versioned prompt pack inside `prompt_packs/`. It topologically sorts prompts, processes sequence permuted hypervectors (miniHDC), constructs Token Unit Boxes (TUBz), runs ALPOmega sessions, and seals them in compliant C4 capsules.

### Run Command:
To run compilation for the version `v1.0.10` prompt pack:
```powershell
python scripts/mini_concierge_cli.py minibuild run v1.0.10
```

* **What it does**:
  1. Parses prompt nodes `NODE_081` to `NODE_090`.
  2. Resolves sequences using shift-rotation bipolar hypervectors ($d = 1024$).
  3. Executes custom `alpomega` blocks (such as `sentry_init_prod`, `scrub_sensitive_keys`, `limit_heap_size`, etc.).
  4. Generates unique step calltraces `TR-v1.0.10-NODE_XXX-XXXX`.
  5. Seals the output as `results/v1.0.10/minibuild_capsules.json`.
  6. Archives to `prompt_vault/v1.0.10`.
  7. Records the hash-chain link in `miniHDC_vault/ledger.json`.

---

## 2. Inspecting compilation status via the CLI

To verify the status of a compiled capsule:
```powershell
python scripts/mini_concierge_cli.py minibuild status v1.0.10
```

* **Expected Output**:
  ```
  miniBuild Status: SEALED
   - Capsule ID: MC-CAP-8331d741
   - Sealed At: 2026-06-08T23:48:19.943174Z
   - Steps Compiled: 10
   - Signature: 38a66dd7c880cc05d04833572b7317cf255bb8f0d1e9308442a24abdece524bc
  ```

---

## 3. Querying the C# backend API

The backend API controller handles visualization queries from the glassmorphic cockpit UI.

* **Endpoint**: `GET /api/slm/inference`
* **Query Params**: `requestId=<uuid>&nonce=<sig_hex>`
* **Behavior**:
  * Resolves the target capsule and extracts the step list.
  * Builds a clean DAG (nodes & edges representation) conforming to the frontend Vis-Network AJV schema.
  * Emits budget allocations, warning messages (if token limit > 2048), and edge pathways.
* **Testing locally**:
  ```powershell
  # Start C# API server
  cd services/api
  dotnet run
  # Query via browser or curl:
  # http://localhost:5000/api/slm/inference?requestId=test&nonce=test
  ```

---

## 4. Running automated unit tests

Automated verification tests are implemented using pytest.

To execute the tests:
```powershell
python -m pytest tests/test_minibuild.py
```

* **Validates**:
  * Determinism of bipolar hypervector creation.
  * Orthogonality properties of random seed values.
  * Invertibility of sequence binding.
  * Cyclic shift-rotation permutations.
  * Capsule JSON keys, WORM ledger entries, and sequential hashing.
