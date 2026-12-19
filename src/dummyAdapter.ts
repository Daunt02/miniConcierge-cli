import { Adapter } from './adapter';

export class DummyAdapter implements Adapter {
  async discoverCapabilities(): Promise<string[]> {
    return ['demo'];
  }
  async validate(_request: unknown): Promise<boolean> {
    return true;
  }
  async prepare(request: unknown): Promise<unknown> {
    return request;
  }
  async execute(prepared: unknown): Promise<unknown> {
    // Simulate async work
    await new Promise(r => setTimeout(r, 500));
    return { result: 'ok', prepared };
  }
  async verify(_result: unknown): Promise<boolean> {
    return true;
  }
  async receipt(_result: unknown): Promise<Record<string, unknown>> {
    return { receipt: 'dummy' };
  }
}
