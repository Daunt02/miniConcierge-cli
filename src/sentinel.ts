import { ExecutionRequest } from './types';

export class Sentinel {
  // Simple policy placeholder – can be extended.
  async evaluate(request: ExecutionRequest): Promise<boolean> {
    // In a real system, inspect request.policy_context etc.
    // Returning true allows the request to proceed.
    return true;
  }
}
