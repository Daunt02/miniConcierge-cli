# TypeScript Type Synchronization Protocol

To ensure absolute alignment between the Node.js backend logic and the visual Operator Cockpit front-end, the monorepo enforces type sync across workspaces using TypeScript compiler configuration paths.

## Type Reference Sync Map
All frontend elements import model type contracts directly from the core package declarations:
```typescript
import type { IntakeV2, SealedCapsule, PlanGraph, DriftReport } from '@mini-concierge/core';
```

## Shared Interface Specifications

### 1. `IntakeV2`
Represents the normalized intent constraints:
```typescript
export interface IntakeV2 {
  mission_id: string;
  portal_config: PortalConfig;
  constraints: {
    max_cost_usd: number;
    max_duration_sec: number;
  };
  inputs: Record<string, any>;
}

export interface PortalConfig {
  portal_name: string;
  flags: {
    ChatOnly: boolean;
    WebAllowed: boolean;
    ToolsAllowed: boolean;
    ScrapeAllowed: boolean;
  };
  effect_ceiling: {
    READ: boolean;
    WRITE: boolean;
    TRANSACT: boolean;
  };
  allowed_adapters: string[];
}
```

### 2. `SealedCapsule`
Represents the final C4 cryptographic commitment:
```typescript
export interface SealedCapsule {
  intake_hash: string;
  plan_graph_hash: string;
  receipt_ledger_hash: string;
  evidence_ledger_hash: string;
  capsule_hash: string;
  signature: string | null;
}
```

### 3. `DriftReport`
Identifies execution divergences during capsule replay:
```typescript
export interface DriftReport {
  capsule_id: string;
  replay_timestamp: string;
  verdict: 'NOMINAL' | 'DRIFT_DETECTED';
  drifted_steps: Array<{
    node_id: string;
    expected_hash: string;
    computed_hash: string;
    difference_fields: string[];
  }>;
}
```

## Compiler Path Checking
Path imports are validated at compile time by the root compiler using:
```bash
npm run build --workspace=packages/frontend
```
Any mismatch in model declarations throws compilation errors, failing CI/CD builds.
