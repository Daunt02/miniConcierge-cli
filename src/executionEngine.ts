import { ExecutionRequest, ExecutionResponse, Receipt } from './types';
import { LegacyPolicyPlaceholder } from './sentinel';
import { CapabilityResolver } from './capabilityResolver';
import { Planner } from './planner';
import { AdapterDispatcher } from './adapterDispatcher';
import { ReceiptLedger } from './receiptLedger';
import { DummyAdapter } from './dummyAdapter';

export class ExecutionEngine {
  // Quarantined demo placeholder (SENTINEL-T2-QUARANTINE-001): always
  // denies; provides no assurance and is not SENTINEL.
  private policyPlaceholder = new LegacyPolicyPlaceholder();
  private resolver = new CapabilityResolver();
  private planner = new Planner();
  private dispatcher = new AdapterDispatcher();
  private ledger = new ReceiptLedger();

  constructor() {
    // Register a dummy adapter for demonstration purposes.
    this.dispatcher.register(new DummyAdapter());
  }

  async handle(request: ExecutionRequest, emit: (msg: ExecutionResponse) => void) {
    // INTAKE stage
    emit({ request_id: request.request_id, status: 'received' } as ExecutionResponse);

    // Legacy placeholder check (SENTINEL-T2-QUARANTINE-001): this is
    // NOT policy evaluation and confers no governance. The placeholder
    // denies unconditionally, so the deny branch below is the only
    // reachable outcome until a real, separately governed assurance
    // integration replaces it.
    const allowed = await this.policyPlaceholder.evaluate(request);
    if (!allowed) {
      emit({ request_id: request.request_id, status: 'failed', evidence: { reason: 'policy denied' } } as ExecutionResponse);
      return;
    }
    // Unreachable behind the quarantined placeholder. If a future
    // governed integration ever reaches this line, it still may not
    // claim governance from placeholder components: simulation only.
    emit({ request_id: request.request_id, status: 'simulation' } as ExecutionResponse);

    // Resolve capabilities (placeholder for future logic)
    const caps = await this.resolver.resolve(request);
    // caps could be used to select specific adapters.

    // Planning stage – generate deterministic hash
    const { planHash } = await this.planner.createPlan(request);
    emit({ request_id: request.request_id, status: 'planned', plan_hash: planHash } as ExecutionResponse);

    // Execution via adapters, respecting mode
    const { execResult, verified, receipt } = await this.dispatcher.run(request, request.mode);
    const execReceipt: Receipt = { step: 'execute', timestamp: new Date().toISOString(), details: receipt };
    this.ledger.add(execReceipt);
    emit({ request_id: request.request_id, status: 'executed', execution_id: 'exec-' + request.request_id } as ExecutionResponse);

    // Demo self-check stage (unreachable behind the deny gate; a
    // placeholder adapter's verify() is not verification and must
    // never be reported as such — simulation only).
    if (verified) {
      const verifyReceipt: Receipt = { step: 'simulation-check', timestamp: new Date().toISOString(), details: {} };
      this.ledger.add(verifyReceipt);
      emit({ request_id: request.request_id, status: 'simulation' } as ExecutionResponse);
    } else {
      emit({ request_id: request.request_id, status: 'failed', evidence: { reason: 'verification failed' } } as ExecutionResponse);
      return;
    }

    // Final demo receipt (unreachable behind the deny gate; not a
    // sealed capsule and not completion evidence — simulation only).
    const finalReceipt: Receipt = { step: 'simulation-receipt', timestamp: new Date().toISOString(), details: {} };
    this.ledger.add(finalReceipt);
    emit({
      request_id: request.request_id,
      status: 'simulation',
      receipts: this.ledger.getAll(),
      final_state: { simulationId: 'simulation-' + request.request_id, receipts: this.ledger.getAll() }
    } as ExecutionResponse);
  }
}
