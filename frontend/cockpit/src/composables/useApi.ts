/**
 * R7 typed read client for the real `/api/v2/` surface (plus the missions
 * mount — see the deviation note below). `fetch` only; no axios (the dead
 * composables imported an uninstalled `axios` against paths that do not
 * exist — they are deleted by this slice).
 *
 * Reads only. R7 invokes NO write endpoint (no dispatch, approve/deny,
 * hold/resume/abort, seal, verify). Every method returns real server data
 * or throws `ApiError`; a failed fetch is an explicit error state in the
 * UI, never a fake empty list (R2's rule, R7-AC8).
 *
 * DEVIATION (scope-vs-implementation, with evidence): the scope's
 * endpoint table lists `GET /api/v2/missions` and `GET /api/v2/missions/{id}`.
 * The API at main `95f1047` mounts `MissionEndpoints` at `/missions`
 * (`MissionEndpoints.cs:22`, `MapGroup("/missions")`, mounted directly on
 * the app in `Program.cs:91`) — verified live 2026-12-06 against the real
 * Api on 127.0.0.1:5199: `GET /api/v2/missions` → 404,
 * `GET /missions` → 200 `[]`. The client therefore reads missions from
 * `/missions` and `/missions/{id}`. All other reads are `/api/v2/` as
 * scoped (each verified live: queue, auth requests, policy, public key
 * all 200; capsules list 404s only for a nonexistent mission id, which is
 * the endpoint's own NotFound behavior).
 */

/** Wire shapes (camelCase — the API serializes with JsonSerializerDefaults.Web). */

export interface MissionRunLink {
  runId: string;
  status: string;
  executionKind: string;
  grantId: string;
  c4SealPending: boolean;
  stepIndex: number;
  createdAtUtc: string;
  capsuleId?: string | null;
}

export interface Mission {
  id: string;
  objective: string;
  scope?: string | null;
  acceptanceCriteria?: string | null;
  status: string;
  createdAtUtc: string;
  updatedAtUtc: string;
  tenantId?: string | null;
  origin?: string | null;
  principalId?: string | null;
  specVersion: string;
  specHash: string;
  runs: MissionRunLink[];
}

export interface QueueItem {
  queueId: string;
  missionId: string;
  grantId: string;
  priority: number;
  eligibility: boolean;
  eligibilityReason: string;
  position: number;
  enqueuedAtUtc: string;
  runStatus: string;
}

export interface RunStep {
  id: string;
  stepIndex: number;
  name: string;
  action: string;
  actionInput?: string | null;
  status: string;
  logDigest?: string | null;
  artifactDigestsJson?: string | null;
  startedAtUtc?: string | null;
  completedAtUtc?: string | null;
  retryCount: number;
  failureKind?: string | null;
  failureReason?: string | null;
}

export interface Run {
  id: string;
  missionId: string;
  grantId: string;
  receiptId?: string | null;
  status: string;
  executionKind: string;
  idempotencyKey: string;
  attempt: number;
  stepIndex: number;
  priority: number;
  workerId?: string | null;
  claimLeaseExpiresAtUtc?: string | null;
  failureRecord?: string | null;
  partialOutputsJson?: string | null;
  gateDecisionsJson?: string | null;
  c4SealPending: boolean;
  createdAtUtc: string;
  startedAtUtc?: string | null;
  completedAtUtc?: string | null;
  steps: RunStep[];
}

export interface VerificationSummary {
  verificationId: string;
  result: string;
  recomputedMerkleRoot: string;
  signatureValid: boolean;
  replayMatches: boolean;
  verifiedAtUtc: string;
}

export interface Capsule {
  id: string;
  capsuleId: string;
  missionId: string;
  runId: string;
  evidenceMerkleRoot: string;
  capsuleDigest: string;
  signature: string;
  keyId: string;
  evidencePublicKeyBase64: string;
  sealedAtUtc: string;
  sealedBy: string;
  verificationStatus: string;
  latestVerification?: VerificationSummary | null;
}

export interface Approval {
  approverPrincipalId: string;
  decidedAtUtc: string;
}

export interface AuthRequest {
  id: string;
  missionId: string;
  principalId: string;
  capabilities: string[];
  sideEffectClass: string;
  targetResources: string[];
  riskLevel: string;
  status: string;
  requestedAtUtc: string;
  decidedAtUtc?: string | null;
  decidedBy?: string | null;
  rationale?: string | null;
  validUntilUtc: string;
  consentVersion: number;
  authorizationGrantId?: string | null;
  policyId: string;
  policyVersion: number;
  dualApprovalRequired: boolean;
  approvals: Approval[];
  specHash: string;
  specVersion: string;
}

export interface Policy {
  policyId: string;
  version: number;
  policyHash: string;
  evaluatorVersions: Record<string, string>;
  forbiddenCapabilities: string[];
  transactEnabled: boolean;
}

export interface EvidencePublicKey {
  keyId: string;
  publicKeyBase64: string;
  algorithm: string;
}

export class ApiError extends Error {
  readonly status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export interface ApiClientOptions {
  /**
   * Origin prefix. Default `''` (same-origin relative paths). The live
   * smoke and tests pass the Api origin explicitly
   * (e.g. `http://127.0.0.1:5199`); production serves the cockpit from
   * the same origin as the Api. May also be set via `VITE_API_BASE_URL`.
   */
  baseUrl?: string;
  /** Bearer token supplier. May also be set via `VITE_API_TOKEN`. */
  getToken?: () => string | null;
}

function envBaseUrl(): string {
  // `import.meta.env` is only defined under Vite; guard for vitest/node.
  try {
    const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;
    return env?.['VITE_API_BASE_URL'] ?? '';
  } catch {
    return '';
  }
}

function envToken(): string | null {
  try {
    const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env;
    return env?.['VITE_API_TOKEN'] ?? null;
  } catch {
    return null;
  }
}

export function createApiClient(options: ApiClientOptions = {}) {
  const baseUrl = (options.baseUrl ?? envBaseUrl()).replace(/\/$/, '');
  const getToken = options.getToken ?? envToken;
  // Missions mount (see the deviation note): `/missions`, not `/api/v2/missions`.
  const missionsBase = `${baseUrl}/missions`;
  const v2Base = `${baseUrl}/api/v2`;

  async function request<T>(path: string): Promise<T> {
    const token = getToken();
    let response: Response;
    try {
      response = await fetch(path, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
    } catch (e) {
      throw new ApiError(0, `network error reading ${path}: ${(e as Error).message}`);
    }
    if (!response.ok) {
      throw new ApiError(response.status, `read ${path} failed: HTTP ${response.status}`);
    }
    return (await response.json()) as T;
  }

  return {
    listMissions: () => request<Mission[]>(`${missionsBase}`),
    getMission: (id: string) => request<Mission>(`${missionsBase}/${encodeURIComponent(id)}`),
    listQueueItems: () => request<QueueItem[]>(`${v2Base}/queue/items`),
    getRun: (id: string) => request<Run>(`${v2Base}/runs/${encodeURIComponent(id)}`),
    listCapsules: (missionId: string) =>
      request<Capsule[]>(`${v2Base}/capsules?missionId=${encodeURIComponent(missionId)}`),
    getCapsule: (id: string) => request<Capsule>(`${v2Base}/capsules/${encodeURIComponent(id)}`),
    listAuthRequests: (status?: string) =>
      request<AuthRequest[]>(
        status ? `${v2Base}/auth/requests?status=${encodeURIComponent(status)}` : `${v2Base}/auth/requests`,
      ),
    getActivePolicy: () => request<Policy>(`${v2Base}/policy/active`),
    getEvidencePublicKey: () => request<EvidencePublicKey>(`${v2Base}/evidence/public-key`),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;

/** Shared client for the components. Tests construct their own client. */
export const api: ApiClient = createApiClient();
