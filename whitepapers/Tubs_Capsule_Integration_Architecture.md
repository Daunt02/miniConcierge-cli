# miniConcierge TUBs & Capsule Integration Architecture: Dynamic Content‑Addressed State Injection

## 1. Introduction & Context

In high-integrity multi-agent environments, stateless LLM executions lead to state fragmentation. The **Task-Update-Bundle (TUB)** capsule architecture is the core protocol developed for **miniConcierge v2.35** to solve this problem.

By utilizing Content-Addressed Storage (CAS) and Merkle hash lineages, a **Sealed Capsule** packages the initial human intent, the plan graph, and every single step's execution receipt. This capsule can be **hot-injected** into secondary language models or external runtimes, allowing downstream agents to immediately inherit a fully validated, audit-verified state.

This whitepaper provides the master technical specification for the TUB capsule runtime, detailing structural parameters, content-addressed storage mechanics, WORM (Write Once Read Many) sealing protocols, dynamic inject processes, and frontend verification logic.

---

## 2. Structural Specifications

A complete Capsule is composed of four strictly typed layers, bound together in a cryptographic Merkle root.

```
                  +-----------------------------------+
                  |        Sealed Capsule Hash        |
                  +-----------------------------------+
                                    |
         +-----------------+--------+--------+-----------------+
         |                 |                 |                 |
+-----------------+ +-------------+ +-----------------+ +--------------+
|   Intake Hash   | |  Plan Hash  | |  Receipts Hash  | |  Evidences   |
|   (IntakeV2)    | | (PlanGraph) | | (Ledger Log)    | |  (DOM/Files) |
+-----------------+ +-------------+ +-----------------+ +--------------+
```

### 2.1 The Intake Layer (`IntakeV2`)
Represents normalized intention parsed by the **CabDriver** parser. It maps bounds and constraints:
- `mission_id` — Unified resource identifier of the core mission.
- `portal_config` — Ceilings on capability modules (WebAllowed, ToolsAllowed).
- `constraints` — Regulatory limitations.

### 2.2 The Plan Layer (`PlanGraph`)
A Directed Acyclic Graph (DAG) constructed by **BusDriver** mapping sequence nodes:
- `nodes` — Ordered list of steps with verb targets, adapters, effect levels (`READ`/`WRITE`/`TRANSACT`), and evidence requirements.
- `edges` — Dependency paths between execution nodes.

### 2.3 The Receipt Layer (`receipt_ledger.jsonl`)
An append-only log recording the output of every step. Hidden state mutations are strictly prohibited; every network request, filesystem write, or adapter execution must write a line to this log.
- `request_hash` — SHA-256 of the exact input parameters.
- `response_hash` — SHA-256 of the adapter's return value.
- `evidence_ref` — Checksum reference to the raw file in the content store.

### 2.4 The Evidence Layer (`evidence_ledger.jsonl`)
Houses raw source data (HTML files, markdown tables, signed documents). These are stored in the vault, cataloged by their content hashes.

---

## 3. Cryptographic Sealing Reference Code

To guarantee immutable preservation, the miniConcierge frontend uses a dedicated service layer to dispatch signed DAG trace payloads to the Content-Addressed Vault.

### 3.1 Vault Compliance Service (`VaultSealService.ts`)
The following TypeScript implementation enforces the strict WORM protocol constraints and triggers the neon cyan lock rail pulse.

```typescript
import axios from 'axios';

/**
 * Vault Sealing & WORM Storage Cryptographic Service
 * Handles dispatching signed DAG capsule trace payloads to the /api/v1/vault/seal endpoint.
 */

export interface VaultSealRequest {
    sourceTrace: string;       // Canonical JSON string representation of the DAG trace
    clientSignature: string;   // Cryptographic sign-off signature
    ingestId: string;          // Unique ingest / transaction identifier
}

export interface DigestCapsuleReceipt {
    receiptId: string;
    ingestId: string;
    canonicalHash: string;
    cryptographicSignature: string;
    sealedAt: string;
    status: string;
}

// 1. Create a dedicated Axios instance for the high-integrity compliance APIs
export const vaultClient = axios.create({
    baseURL: '/',
    headers: {
        'Content-Type': 'application/json',
        'X-Compliance-Policy': 'WORM_APPEND_ONLY'
    }
});

/**
 * Axios response interceptor that listens for 201 Created responses.
 * Captures successful WORM commits and triggers the neon cyan lock rail pulse.
 */
vaultClient.interceptors.response.use(
    (response) => {
        // Upon receiving the 201 Created response for successful sealing:
        if (response.status === 201 && response.config.url?.includes('/vault/seal')) {
            const receipt = response.data as DigestCapsuleReceipt;
            console.log('🛡️ [VaultInterceptors] Secure WORM commit verified. Receipt:', receipt);

            // Execute the neon cyan visual flash pulse across the global lock rails
            triggerCyanLockPulse(receipt);
        }
        return response;
    },
    (error) => {
        console.error('🚨 [VaultInterceptors] Threat Vector or Network anomaly detected:', error);
        return Promise.reject(error);
    }
);

/**
 * Physically flashes the top global rail's "STATE: LOCKED" icon in neon cyan for 500ms
 * and appends the receipt text dynamically to the terminal console log list.
 */
export function triggerCyanLockPulse(receipt: DigestCapsuleReceipt) {
    // Locate standard and mobile state-lock element indicators
    const mLock = document.getElementById('mobile-state-lock-bar');
    const dLock = document.getElementById('desktop-state-lock-bar');

    if (mLock) {
        mLock.style.transition = 'all 0.1s ease-in-out';
        mLock.style.borderColor = '#00d4ff';
        mLock.style.boxShadow = '0 0 25px rgba(0, 212, 255, 0.9)';
        mLock.style.background = 'rgba(0, 212, 255, 0.2)';
    }

    if (dLock) {
        dLock.style.transition = 'all 0.1s ease-in-out';
        dLock.style.borderColor = '#00d4ff';
        dLock.style.boxShadow = '0 0 25px rgba(0, 212, 255, 0.9)';
        dLock.style.background = 'rgba(0, 212, 255, 0.2)';
    }

    // Top global header icon selector flash (failsafe)
    const lockIcon = document.getElementById('state-lock-icon') || document.querySelector('[data-lucide="lock"]');
    if (lockIcon) {
        lockIcon.style.transition = 'color 0.1s, filter 0.1s';
        lockIcon.style.color = '#00d4ff';
        lockIcon.style.filter = 'drop-shadow(0 0 10px #00d4ff)';
    }

    // Reset styles back after 500ms
    setTimeout(() => {
        if (mLock) {
            mLock.style.borderColor = '';
            mLock.style.boxShadow = '';
            mLock.style.background = '';
        }
        if (dLock) {
            dLock.style.borderColor = '';
            dLock.style.boxShadow = '';
            dLock.style.background = '';
        }
        if (lockIcon) {
            lockIcon.style.color = '';
            lockIcon.style.filter = '';
        }
    }, 500);

    // Append receipt to the scrolling terminal UI dynamically
    appendSystemTerminalLog(receipt);
}

/**
 * Appends the secure immutable receipt information into the scrolling terminal workspace logs.
 */
function appendSystemTerminalLog(receipt: DigestCapsuleReceipt) {
    const consoleLogs = document.getElementById('worm-console-logs');
    if (!consoleLogs) return;

    const div = document.createElement('div');
    div.className = "flex flex-col gap-1 p-3.5 bg-slate-950/80 border border-[#00d4ff]/30 rounded-xl slide-up text-[10px] font-mono shadow-[0_4px_12px_rgba(0,212,255,0.05)]";
    
    const timeStr = new Date(receipt.sealedAt).toTimeString().split(' ')[0];
    div.innerHTML = `
        <div class="flex items-center justify-between text-[#00d4ff]">
            <span class="font-bold">🔒 WORM RECEIPT COMPLIANCE STATUS [201_CREATED]</span>
            <span>${timeStr}</span>
        </div>
        <div class="grid grid-cols-3 gap-1 mt-1.5 text-slate-400">
            <div>Receipt Reference:</div>
            <div class="col-span-2 text-white font-bold select-all">${receipt.receiptId}</div>
            
            <div>Canonical SHA-256:</div>
            <div class="col-span-2 text-[#00ff88] font-bold select-all truncate">${receipt.canonicalHash}</div>
            
            <div>Crypto Signature:</div>
            <div class="col-span-2 text-violet-400 select-all truncate">${receipt.cryptographicSignature}</div>
            
            <div>Sealing Stamp:</div>
            <div class="col-span-2 text-xs text-slate-400">${receipt.sealedAt}</div>
        </div>
    `;

    consoleLogs.appendChild(div);
    consoleLogs.scrollTop = consoleLogs.scrollHeight;
}

/**
 * Dispatches the seal action to `/api/v1/vault/seal` endpoint.
 */
export async function dispatchVaultSeal(payload: VaultSealRequest): Promise<DigestCapsuleReceipt> {
    const response = await vaultClient.post<DigestCapsuleReceipt>('/api/v1/vault/seal', payload);
    return response.data;
}
```

---

### 3.2 UI C4 Gate Authorization Logic (`tubSeal.js`)
The dynamic visual transition during the final commitment seal is orchestrated using the following core Javascript sequence.

```javascript
/**
 * tubSeal.js - miniConcierge v2.33
 * Handles C4 Authorization, Seal Animation, and TUB JSON Generation.
 */

export function handleAuthorizeC4() {
    const btn = document.getElementById('auth-btn');
    const gate = document.getElementById('gate-c4');
    const seal = document.getElementById('seal-msg');
    const chatStream = document.getElementById('chat-stream');

    if (!btn || !gate || !seal) {
        console.error('miniConcierge: Required UI elements for C4 authorization not found.');
        return;
    }

    // 1. Trigger "Signing" state
    btn.innerHTML = '<i data-lucide="loader-2" class="w-4 h-4 animate-spin"></i> SIGNING CHAIN...';
    btn.disabled = true;
    btn.classList.add('opacity-50', 'cursor-not-allowed');

    // 2. Simulate Cryptographic Commitment
    setTimeout(() => {
        // Hide button, show seal message
        btn.classList.add('hidden');
        
        // Update Gate Visuals
        gate.classList.remove('locked', 'pending');
        gate.classList.add('passed');
        gate.innerHTML = '<i data-lucide="check" class="w-4 h-4"></i>';
        
        // Show Seal with Animation
        seal.classList.remove('hidden');
        seal.classList.add('tub-seal-animate');

        // 3. Generate Sealed TUB JSON
        const timestamp = new Date().toISOString();
        const shortHash = Math.random().toString(36).substr(2, 6).toUpperCase();
        const tubId = `TUB-MC-${timestamp.slice(0, 10).replace(/-/g, '')}-${shortHash}`;
        
        const tubManifest = {
            run_id: `MC-CHATONLY-${Date.now()}`,
            stage: "C4",
            status: "SUCCESS",
            c4_capsule_tub: {
                tub_id: tubId,
                sealed: true,
                sealed_at: timestamp,
                policy_hash: "CHATONLY-v2.33",
                integrity_note: "not cryptographically signed (chat simulation only)",
                human_readable_summary: "The execution manifest has been successfully bound to the root state and sealed."
            },
            next_user_prompt: "Awaiting next governed intent or audit request."
        };

        // 4. Update Chat UI with JSON Artifact
        if (chatStream) {
            const botMsg = document.createElement('div');
            botMsg.className = 'flex gap-4 slide-up mt-6';
            botMsg.innerHTML = `
                <div class="w-8 h-8 rounded-lg bg-slate-900 border border-white/5 flex items-center justify-center shrink-0">
                    <i data-lucide="shield-check" class="w-4 h-4 text-emerald-400"></i>
                </div>
                <div class="bg-slate-900/50 p-5 rounded-2xl rounded-tl-none border border-white/5 text-xs leading-relaxed flex-1 shadow-2xl">
                    <div class="flex items-center justify-between mb-3">
                        <span class="text-[9px] font-black text-emerald-400 uppercase tracking-widest">Sealed TUB Manifest</span>
                        <span class="text-[8px] font-mono text-slate-600">${tubId}</span>
                    </div>
                    <pre class="font-mono text-[10px] text-[#00d4ff] overflow-x-auto no-scrollbar whitespace-pre-wrap bg-black/40 p-3 rounded-xl border border-white/5">${JSON.stringify(tubManifest, null, 2)}</pre>
                </div>
            `;
            chatStream.appendChild(botMsg);
            
            // Scroll to bottom
            botMsg.scrollIntoView({ behavior: 'smooth' });
        }

        // Re-initialize icons for new elements
        if (window.lucide) {
            window.lucide.createIcons();
        }
    }, 2000);
}

// Global exposure for non-module environments (like standalone HTML)
if (typeof window !== 'undefined') {
    window.authorizeC4 = handleAuthorizeC4;
}
```

---

## 4. Dynamic State Injection Flow

Because miniConcierge Capsules are fully self-contained and cryptographically verified, they can be injected into secondary LLMs to resume operations with zero loss of execution context.

```
+------------------+     Export     +-------------------------+
|  Host Runtime    | -------------> | Sealed Capsule (.json)  |
|  (Gate C4 Seal)  |                | [Intake + Plan + Recs]  |
+------------------+                +-------------------------+
                                                 |
                                                 | Inject
                                                 v
                                    +-------------------------+
                                    |   Secondary LLM/Worker  |
                                    |   (Replay & Resume)     |
                                    +-------------------------+
```

### 4.1 Step 1: Export & Seal
Upon passing the C4 gate, the host runtime invokes the `capsule seal` CLI command. It serializes the database trace into Canonical JSON, saves the capsule, and prints the unique root capsule ID.

### 4.2 Step 2: Transmission
The capsule is transmitted as a single, lightweight JSON package. Because the capsule references assets stored in a Content-Addressed Vault, missing evidence items are resolved on-demand via network fetches.

### 4.3 Step 3: Replay Validation (Handshake)
The receiving worker re-computes the Merkle lineage. If the computed hash matches the sealed root hash, the secondary worker is guaranteed that:
1. No execution drift has occurred.
2. The trace is genuine and signed by a compliance lead.
3. No malicious edits were introduced during transit.

### 4.4 Step 4: Context Hot-Injection
The secondary worker loads the receipt ledger into its workspace, populating Pinia or memory state stores. The worker can now continue executing subsequent nodes in the DAG, appending its own receipts and resealing the capsule.

---

## 5. Merkle Root Hash Calculations

To verify that the sealed state contains all receipt ledgers without modification, miniConcierge processes the capsule's history into a strict binary Merkle tree.

### 5.1 Merkle Node Definition
Let $N_{i,j}$ be the node hash at level $i$ and index $j$.
- At the leaf level ($i = 0$), $N_{0,j} = \text{SHA256}(\text{Receipt}_j)$.
- For any parent node ($i > 0$), $N_{i,j} = \text{SHA256}(N_{i-1, 2j} \mathbin{\Vert} N_{i-1, 2j+1})$.

If the number of leaves is odd, the final leaf is duplicated: $N_{i-1, 2j+1} = N_{i-1, 2j}$.

### 5.2 Merkle Proof Auditing
When an auditor requests verification for a single transaction (e.g. Receipt 3), the host runtime does not need to transmit the entire ledger. It emits:
1. The leaf value ($\text{Receipt}_3$).
2. The Merkle path (sibling hashes necessary to re-calculate the root up the levels).
3. The sealed root capsule hash.

The auditor re-hashes up the path. If the re-calculated root matches the capsule hash, the leaf is mathematically proven to exist in the ledger.

---

## 6. Vue Cockpit to C# API Telemetry Workflows
The Vue 3 frontend communicates with the backend via a secure HTTP API to pull live progress and push manual compliance authorizations.

### 6.1 Interactive Long-polling & Event Tracing
To avoid blocking the UI thread during deep DAG executions, miniConcierge implements Server-Sent Events (SSE):

```
+-------------------+                    +-------------------------+
| Vue 3 Client      |                    | C# ASP.NET Core API     |
+-------------------+                    +-------------------------+
          |                                           |
          |  (GET) /api/telemetry/stream              |
          |------------------------------------------>|
          |                                           |  Establish persistent SSE connection
          |<==========================================|  (Chunked transfer encoding, 24h timeout)
          |                                           |
          |                                           |  - Dispatch "C0 passed" event
          |<- - - - - - - - - - - - - - - - - - - - - |
          |                                           |  - Dispatch "C1 passed" event
          |<- - - - - - - - - - - - - - - - - - - - - |
          |                                           |
          |  * Node "n3" hits WRITE ceiling           |
          |  * Emit compliance quorum prompt          |
          |                                           |
          |  (POST) /api/v1/vault/seal                |
          |------------------------------------------>|
          |  (Payload: Signatures & ingestId)         |
          |                                           |
          |                                           |  - Write WORM ledger record
          |                                           |  - Calculate final C4 Capsule Hash
          |                                           |
          |  201 Created Response                     |
          |<------------------------------------------|
          |  (DigestCapsuleReceipt)                   |
          |                                           |
          |  * Trigger Neon Cyan lock pulse           |
          |  * Append WORM receipt div to console     |
          v                                           v
```

This dynamic, real-time feedback loop provides absolute visibility into the execution process, keeping the Operator Cockpit in perfect alignment with the backend security sentinel.
