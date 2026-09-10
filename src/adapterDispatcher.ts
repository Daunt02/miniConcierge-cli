import { Adapter } from './adapter';

export class AdapterDispatcher {
  private adapters: Adapter[] = [];

  register(adapter: Adapter) {
    this.adapters.push(adapter);
  }

  async run(request: unknown) {
    for (const adapter of this.adapters) {
      const caps = await adapter.discoverCapabilities();
      // Simplified: assume first adapter handles the request.
      if (caps.length) {
        const valid = await adapter.validate(request);
        if (!valid) continue;
        const prepared = await adapter.prepare(request);
        const execResult = await adapter.execute(prepared);
        const verified = await adapter.verify(execResult);
        const receipt = await adapter.receipt(execResult);
        return { execResult, verified, receipt };
      }
    }
    throw new Error('No suitable adapter found');
  }
}
