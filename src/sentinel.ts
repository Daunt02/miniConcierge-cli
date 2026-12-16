import { ExecutionRequest } from './types';

/**
 * LegacyPolicyPlaceholder — QUARANTINED demo stub (SENTINEL-T2-QUARANTINE-001).
 *
 * This class is a legacy demonstration placeholder. It provides NO
 * assurance, performs NO policy evaluation, and must NEVER be treated
 * as a policy gate or as SENTINEL. Real assurance is provided by the
 * SENTINEL microkernel (Python, src/mini_concierge/sentinel/), under
 * miniGovern authorization — not by anything in this file.
 *
 * Fail-closed by construction: evaluate() denies every request, so
 * this placeholder can never manufacture a false ALLOW or a
 * governance-shaped receipt. Do not "fix" this into an approver;
 * integrating real assurance is a separately governed mission.
 */
export class LegacyPolicyPlaceholder {
  async evaluate(_request: ExecutionRequest): Promise<boolean> {
    // Deny by default: a placeholder must never allow execution.
    return false;
  }
}
