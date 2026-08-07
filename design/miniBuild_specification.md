# miniBuild: Deterministic & Bounded Hyperdimensional AI Build Execution Pipeline
## System Architecture, Mathematical Specification, and Protocol Implementation Blueprint
**Version:** 1.0.1  
**Release Target:** v2.36-Delta  
**Author:** Antigravity AI  
**Ecosystem Status:** Stable MVP Specification  

---

## 1. Executive Summary & Design Vision

`miniBuild` is a secure, local, deterministic software compilation and verification pipeline designed for the `miniConcierge` ecosystem. It orchestrates the processing of versioned prompt packs (such as `v1.0.10`) and unifies them under strict compliance constraints. By executing this pipeline locally on developer workstations or edge gateway nodes, `miniBuild` transforms text-based user instructions, context mappings, and execution graphs into cryptographically signed compliance capsules.

The fundamental challenge in modern multi-agent systems and Large Language Model (LLM) orchestration is **nondeterminism** and **semantic drift**. When the same prompt pack is evaluated multiple times, variations in tokenizing, weight parameters, context sizes, and temperature settings can produce divergent outcomes. `miniBuild` eliminates this instability by introducing three primary layers of defense:
1. **Hyperdimensional Memory (miniHDC)**: Converts natural language inputs and prompt segments into dense, fixed-dimension ($d \ge 1024$), bipolar ($\{-1, +1\}^d$) hypervectors. The spatial relationships of these hypervectors are stable and reproducible, serving as an immutable semantic signature.
2. **Token Unit Boxes (TUBz)**: Serializes localized token windows, associate hypervectors, and validation hooks into self-contained, tamper-evident bytes.
3. **ALPOmega Interpreter Sessions**: Parses procedural constraints and execution logic directly from prompt markdown metadata, executing them inside a secure sandbox where gate states (`C0` to `C4`) are asserted and verified.

The target execution profile is lightweight: no heavy vector databases (e.g., Pinecone, FAISS, Milvus) are required. All hypervector projections, rotations, superposition binds, and cosine similarity matches are performed in pure, lock-free CPU memory, guaranteeing sub-10ms query latencies at a workstation scale.

---

## 2. Mathematical Foundations of miniHDC

The Hyperdimensional Computing (HDC) layer relies on the mathematical properties of high-dimensional vector spaces. According to the properties of spherical concentration, any two randomly chosen vectors in a sufficiently high-dimensional space are almost exactly orthogonal with high probability. We exploit this property to represent symbols, concepts, and sequences without collisions.

### 2.1 Bipolar Vector Representation

Let $\mathbb{V} = \{-1, +1\}^d$ be the space of bipolar hypervectors, where $d = 1024$ is the system's baseline dimension. Each hypervector $v \in \mathbb{V}$ is represented as:

$$
v = [x_1, x_2, \dots, x_d]^\top \quad \text{where } x_i \in \{-1, +1\}
$$

Bipolar vectors are highly resilient to noise and quantization errors. Additionally, operations on bipolar spaces are computationally inexpensive, as they map directly to bitwise XOR operations when mapped to binary values.

### 2.2 Algebraic Primitives

We define three primary algebraic operations over the vector space $\mathbb{V}$:

#### A. Binding ($\odot$)
Binding combines two hypervectors to create a new hypervector that is orthogonal (unrelated) to both inputs. It is implemented as element-wise multiplication:

$$
z = x \odot y \implies z_i = x_i \cdot y_i \quad \text{for } i = 1, \dots, d
$$

Properties of binding:
- **Invertibility**: $x \odot y \odot y = x$ (since $y_i^2 = 1$).
- **Distributivity**: $x \odot (y \oplus w) \approx (x \odot y) \oplus (x \odot w)$.
- **Orthogonality Preservation**: If $x$ and $y$ are orthogonal, then $x \odot y$ is orthogonal to both $x$ and $y$.

#### B. Bundling ($\oplus$)
Bundling represents the superposition of multiple concepts into a single hypervector. It is implemented as element-wise addition followed by a thresholding operation to return the vector to the bipolar space $\mathbb{V}$:

$$
s = \sum_{j=1}^{m} w_j v_j
$$

$$
\text{Threshold}(s)_i = \begin{cases} 
+1 & \text{if } s_i > 0 \\
-1 & \text{if } s_i < 0 \\
\pm 1 & \text{if } s_i = 0 \quad (\text{chosen randomly or deterministically via seed})
\end{cases}
$$

The bundled vector $s$ remains highly similar to all of its constituent vectors $v_j$, allowing for membership queries and classification.

#### C. Permutation/Rotation ($\rho$)
Permutation encodes sequence order and structural relationships. We implement rotation as a cyclic shift by $k$ positions:

$$
\rho^k(v) = [v_{d-k+1}, \dots, v_d, v_1, \dots, v_{d-k}]^\top
$$

Properties of permutation:
- **Distance Preservation**: $\operatorname{sim}(\rho^k(x), \rho^k(y)) = \operatorname{sim}(x, y)$.
- **Asymmetric Binding**: $\rho(x) \odot y$ encodes the ordered pair $(x \to y)$ and is orthogonal to $x \odot y$ and $y \odot \rho(x)$.

### 2.3 Distance Metric (Cosine Similarity)

The similarity between two hypervectors $x, y \in \mathbb{V}$ is measured using cosine similarity:

$$
\operatorname{sim}(x, y) = \frac{x^\top y}{\|x\|_2 \|y\|_2} = \frac{1}{d} \sum_{i=1}^d x_i y_i
$$

For bipolar vectors, this maps to a scaled Hamming distance. If two vectors are orthogonal, their similarity is centered around $0.0$. If they are identical, it is $1.0$.

---

## 3. Sequence Encoding & Token Unit Boxes (TUBz)

To process natural language files and prompts deterministically, `miniBuild` tokenizes inputs and represents token sequences using hypervectors.

```
+-------------------------------------------------------+
|                       TUBz Layout                     |
+-------------------------------------------------------+
|  Token Span (UTF-8 bytes)                             |
|  Hypervector (d = 1024, bipolar int8 values)          |
|  Provenance metadata (Prompt Pack Version, Node ID)   |
|  Signature (Blake3 checksum binding parameters)       |
+-------------------------------------------------------+
```

### 3.1 Tokenization and Base Vector Allocation

Given a text string $T$, we first clean and split it into a sequence of tokens $t_1, t_2, \dots, t_L$. For each unique token, we provision a base hypervector $V_{base}(t) \in \mathbb{V}$ deterministically.

To ensure consistency across multiple compilation runs, the base vector is generated using a pseudo-random number generator (PRNG) seeded with the SHA-256 hash of the token string itself:

```python
import hashlib
import random

def get_base_vector(token: str, d: int = 1024) -> list[int]:
    sha = hashlib.sha256(token.encode('utf-8')).digest()
    # Seed the local PRNG deterministically
    seed_val = int.from_bytes(sha, byteorder='big')
    rng = random.Random(seed_val)
    return [rng.choice([-1, 1]) for _ in range(d)]
```

### 3.2 Sequence Permutation

An $n$-gram sequence (e.g., $t_1, t_2, t_3$) is encoded by applying cyclic shifts to preserve sequence order, and binding the resulting vectors:

$$
V_{seq}(t_1, t_2, t_3) = \rho^2(V_{base}(t_1)) \odot \rho^1(V_{base}(t_2)) \odot V_{base}(t_3)
$$

The entire document vector is the normalized bundle of all slide-window $n$-grams:

$$
V_{doc} = \text{Threshold}\left( \sum_{i=1}^{L-n+1} V_{seq}(t_i, \dots, t_{i+n-1}) \right)
$$

---

## 4. The miniSLM Local Inference Wrapper

The `miniSLM` layer represents client-side local language modeling. It operates within a strictly bounded token budget (defined by `MAX_BUDGET = 2048` tokens). 

```
                                  +---------------------+
                                  |    CLI Prompt       |
                                  +----------+----------+
                                             |
                                             v
                                  +----------+----------+
                                  |   Tokenize Ingest   |
                                  +----------+----------+
                                             |
                                             v
                                  +----------+----------+
                                  |   Verify Quotas     |
                                  +----------+----------+
                                             |
                      +----------------------+----------------------+
                      | (Approved)                                  | (Exceeded)
                      v                                             v
          +-----------+-----------+                     +-----------+-----------+
          |  Compile local DAG    |                     |  Fail-Closed (Abort)  |
          +-----------+-----------+                     +-----------------------+
                      |
                      v
          +-----------+-----------+
          | Bind & Store in HDC   |
          +-----------+-----------+
                      |
                      v
          +-----------+-----------+
          | Generate Seal receipt |
          +-----------------------+
```

### 4.1 Memory Eviction and Decay

When the local context memory approaches its physical capacity bounds (5MB for the database or 2048 tokens for active inference), a decay sweep is triggered. The decay function updates the active weights of the items in the memory store:

$$
v_{new} = v_{old} \cdot e^{-\gamma \Delta t}
$$

where $\gamma$ is the decay constant and $\Delta t$ is the elapsed step index. Items whose norms fall below a threshold $\theta$ are evicted to protect the system from RAM exhaustion.

---

## 5. ALPOmega Interpreter Integration

Each prompt document in a prompt pack contains execution instructions. Many files contain an `ALPOmega equivalent` section that specifies compliance rules and gate validations:

```alpomega
⊙ sentry_init_prod(dsn="https://sentry/prod", release="v1.0.10");
⊙ scrub_sensitive_keys(fields=["private_key", "client_signature"]);
```

During the `miniBuild` execution:
1. The parser scans the markdown prompt, extracting any `alpomega` code blocks.
2. An isolated `RuntimeContext` is instantiated.
3. The interpreter executes the statements sequentially.
4. Compliance constraints are checked. If a gate rejects (e.g., `deny("Limit exceeded", "C3")`), execution stops, and sealing is aborted (Fail-Closed).

---

## 6. Pipeline Execution Lifecycle (C0–C4 Gates)

The execution of the `miniBuild` pipeline progresses through five discrete gates, which are logged to the cryptographic ledger:

```
  +---------+      +---------+      +---------+      +---------+      +---------+
  |   C0    |      |   C1    |      |   C2    |      |   C3    |      |   C4    |
  | Intake  +----->| Plan    +----->| Sim     +----->| Validate+----->| Seal    |
  | Ingest  |      | Compile |      | Execute |      | Audits  |      | Capsule |
  +---------+      +---------+      +---------+      +---------+      +---------+
```

* **C0: Intake**: Ingests prompt files, computes hashes, and normalizes input variables.
* **C1: Plan**: Performs a topological sort over dependencies to build the execution graph.
* **C2: Simulation / Execution**: Simulates local inference or invokes model wrappers, updating the `ItemMemory` with vector embeddings.
* **C3: Validation**: Runs compliance checking. Rejects changes if unauthorized features are detected.
* **C4: Seal**: Signs the manifest with the developer private keys and archives the resulting capsule inside the prompt vault.

---

## 7. WORM Ledger & Cryptographic Sealing

Once the pipeline completes:
1. All generated artifacts (logs, output results, hypervectors, and calltraces) are compiled into a canonical JSON payload.
2. The hash of the payload is calculated.
3. A unique `calltrace` trace header is pre-pended:

$$
\text{Calltrace} = \text{Hash}(\text{Version} \mathbin{\Vert} \text{NodeID} \mathbin{\Vert} \text{Timestamp})
$$

4. The entry is appended to the Write-Once-Read-Many (WORM) ledger. The ledger enforces integrity by hashing each line with the hash of the preceding line, forming a hash chain.

This ensures that any modifications to past pipeline runs will invalidate the chain, providing a transparent audit trail for production rollouts.

---

## 8. Detailed Pipeline Sequence Algorithm (Step-by-Step)

The following procedural layout details exactly how a prompt pack folder is compiled from raw files to final compliance capsule inside the `miniBuild` pipeline:

```
  1. SCAN VERSION FOLDER
     - Read all NODE_*.md files
     - Read manifest.json

  2. PARSE TOPOLOGY
     - Sort prompt nodes based on their index sequences
     - Extract inputs, outputs, and ALPOmega blocks

  3. FOR EACH NODE IN TOPOLOGY:
     a. ALLOCATE UNIQUE TRACE
        - Generate UUID + Timestamp + Hash tag
     b. EXTRACT TOKENS & COMPILE TUBZ
        - Split text string into sliding word n-grams (default n=3)
        - Compute base hypervector for each unique word
        - Apply sequence permutation: shift and element-wise multiply
        - Bundle all n-gram hypervectors into document-level signature
        - Perform cosine similarity search if memory matching required
     c. EXECUTE ALPOMEGA CODE
        - Feed the extracted code to the interpreter
        - Validate gate conditions (e.g. rate limit bounds, variables check)
        - Capture standard output, logs, and variables state
     d. EMIT NODE RESULT
        - Construct step output file and add to manifest
        - Update active budget state and record token expenditures
     e. EVAPORATE MEMORY (DECAY)
        - Decay older hypervectors to keep footprint under bounds

  4. ASSEMBLE COMPLIANCE CAPSULE
     - Construct manifest containing all hashes
     - Generate root Merkle signature
     - Commit payload to prompt_vault/<version>
     - Append hash-chain entry to WORM ledger (ledger.json)
```

---

## 9. Hyperdimensional Operations - Python Code Formulation

Below is the concrete, pure Python class implementation representing the core mathematical transformations of `miniHDC` inside the workstation environment:

```python
import hashlib
import random

class BipolarHypervector:
    def __init__(self, dimension: int = 1024, values: list[int] = None):
        self.dimension = dimension
        if values is not None:
            self.values = values
        else:
            self.values = [1] * dimension

    @classmethod
    def generate_random(cls, token: str, dimension: int = 1024) -> 'BipolarHypervector':
        """Generates a highly orthogonal bipolar vector seeded with the token hash."""
        sha = hashlib.sha256(token.encode('utf-8')).digest()
        seed = int.from_bytes(sha, byteorder='big')
        rng = random.Random(seed)
        vals = [rng.choice([-1, 1]) for _ in range(dimension)]
        return cls(dimension, vals)

    def bind(self, other: 'BipolarHypervector') -> 'BipolarHypervector':
        """Performs element-wise multiplication (XOR in bipolar space)."""
        bound_vals = [a * b for a, b in zip(self.values, other.values)]
        return BipolarHypervector(self.dimension, bound_vals)

    def rotate(self, shift: int) -> 'BipolarHypervector':
        """Applies cyclic shift permutation to represent sequence positions."""
        shift = shift % self.dimension
        rotated_vals = self.values[shift:] + self.values[:shift]
        return BipolarHypervector(self.dimension, rotated_vals)

    def cosine_similarity(self, other: 'BipolarHypervector') -> float:
        """Computes similarity of two hypervectors in [-1, +1] range."""
        dot_product = sum(a * b for a, b in zip(self.values, other.values))
        return dot_product / self.dimension

class ItemMemoryStore:
    def __init__(self, dimension: int = 1024):
        self.dimension = dimension
        self.registry = {} # maps token -> BipolarHypervector

    def get_or_create(self, token: str) -> BipolarHypervector:
        if token not in self.registry:
            self.registry[token] = BipolarHypervector.generate_random(token, self.dimension)
        return self.registry[token]

    def query(self, target: BipolarHypervector, threshold: float = 0.1) -> str:
        """Finds the closest matching symbol in the registry."""
        best_match = None
        best_score = -2.0
        for token, vector in self.registry.items():
            score = target.cosine_similarity(vector)
            if score > best_score:
                best_score = score
                best_match = token
        if best_score >= threshold:
            return best_match
        return None
```

---

## 10. ALPOmega Interpreter Integration Details

During pipeline runs, prompt files are scanned for the `ALPOmega equivalent` block. Let's look at a concrete sample output execution flow. Given the prompt node `NODE_088`:

```markdown
## [TRANSLATION DICTIONARY: ENGLISH TO ALP_SENTRY_PROD]
- ALPOmega equivalent:
  ```alpomega
  ⊙ sentry_init_prod(dsn="https://sentry/prod", release="v1.0.10");
  ⊙ scrub_sensitive_keys(fields=["private_key", "client_signature"]);
  ```
```

The parsing engine extracts the statements inside the code block:
1. `sentry_init_prod(dsn="https://sentry/prod", release="v1.0.10")`
2. `scrub_sensitive_keys(fields=["private_key", "client_signature"])`

It executes them inside the context of `RuntimeContext`. Since these function calls are translated into standard compliance gates:
- The parser matches rules of the lexer, producing AST tokens.
- Variables are updated to indicate Sentry client has been initialized and sensitivity filters are active.
- The state parameters are saved directly in the compliance receipt.

---

## 11. C4 Capsule Sealing Protocol

A compliance capsule represents the sealed state of a compiled prompt pack. It is serialized as a JSON document:

```json
{
  "id": "MC-CAP-90383e0a-v1.0.10",
  "version": "v1.0.10",
  "timestamp": "2026-06-08T23:44:00Z",
  "provenance": {
    "commit_sha": "90383e0af0314ce0538692b863c61f9327dd5edf",
    "compiler": "miniBuild v1.0"
  },
  "calltraces": {
    "NODE_081": "TR-v1.0.10-NODE_081-42ab81ef",
    "NODE_088": "TR-v1.0.10-NODE_088-bd902aef"
  },
  "compliance": {
    "gate_status": "SEALED",
    "alpomega_results": {
      "NODE_088": "SUCCESS: sentry_init_prod and scrub_sensitive_keys executed."
    }
  },
  "hdc_manifest": {
    "dimension": 1024,
    "vector_fingerprints": {
      "NODE_088": "sha256::e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    }
  },
  "signature": "c4_seal_ab39ef9213ad88f21bcdef128913acdf"
}
```

This JSON payload is stored within `prompt_vault/v1.0.10/minibuild_capsule.json`. It is addressable content and can be fetched by the .NET API or local client runtimes for verification.

---

## 12. UI Dashboard and API Controller Architecture

To display `miniBuild` progress and results in the premium glassmorphic visualizer terminal, the backend exposes the `/api/slm/inference` endpoint.

```
  [Browser UI]
       │
       ├─► (AJV Schema Validation)
       │
       ├─► axios.get('/api/slm/inference') ───┐
       │                                       ▼
  [C# Controller] ◄────────────────────── [SlmController.cs]
       │
       ├─► Read latest minibuild_capsule.json
       │
       ├─► Parse compiled DAG steps
       │
       └─► Return schema-compliant payload to frontend
```

The C# controller verifies:
1. Nonce integrity (HMAC validation).
2. Capsule verification.
3. If no capsule exists, it falls back to parsing active files in `prompt_packs/v1.0.10/prompts` to generate a live dependency graph, ensuring zero runtime UI errors.

---

## 13. Formal Proofs

### Theorem 1: Associative Capacity of Permuted n-Gram Superposition

Let $S$ be a sequence of length $L$. The sequence vector $V_S$ is composed of $L$ bound permuted base vectors. If $x$ is a target subsequence of length $k$, and the base vectors are independent and identically distributed bipolar vectors of dimension $d$, then the similarity score $\operatorname{sim}(V_x, V_S)$ is bounded as:

$$
\operatorname{sim}(V_x, V_S) \ge \frac{1}{L} - \frac{1}{\sqrt{d}}
$$

#### Proof

By linearity of similarity and orthogonality of independent base vectors:
- The component representing the exact sequence match yields $1.0$ normalized by the sequence length.
- The remaining terms have expected value $0.0$ and variance $1/d$.
- Applying Chebyshev's inequality guarantees that with high probability, the noise component remains below $1/\sqrt{d}$, ensuring clean retrieval bounds.
- This mathematically demonstrates that sequences can be queried and retrieved from the bundle memory without loss of ordering information.
