export interface Adapter {
  discoverCapabilities(): Promise<string[]>;
  validate(request: unknown): Promise<boolean>;
  prepare(request: unknown): Promise<unknown>;
  execute(prepared: unknown): Promise<unknown>;
  verify(result: unknown): Promise<boolean>;
  receipt(result: unknown): Promise<Record<string, unknown>>;
}
