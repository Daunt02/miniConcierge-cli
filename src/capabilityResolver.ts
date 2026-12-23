import { ExecutionRequest } from './types';

export class CapabilityResolver {
  async resolve(request: ExecutionRequest): Promise<string[]> {
    // For now, echo back the requested capabilities.
    return request.capabilities;
  }
}
