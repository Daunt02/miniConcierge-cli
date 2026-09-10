import { ExecutionRequest, ExecutionResponse, Receipt } from './types';
import { Sentinel } from './sentinel';
import { CapabilityResolver } from './capabilityResolver';
import { Planner } from './planner';
import { AdapterDispatcher } from './adapterDispatcher';
import { ReceiptLedger } from './receiptLedger';
import { DummyAdapter } from './dummyAdapter';

export class ExecutionEngine {
  private sentinel = new Sentinel();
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

    // Policy evaluation via Sentinel
    const allowed = await this.sentinel.evaluate(request);
    if (!allowed) {
      emit({ request_id: request.request_id, status: 'failed', evidence: { reason: 'policy denied' } } as ExecutionResponse);
      return;
    }
    emit({ request_id: request.request_id, status: 'governed' } as ExecutionResponse);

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

    // Verification stage
    if (verified) {
      const verifyReceipt: Receipt = { step: 'verify', timestamp: new Date().toISOString(), details: {} };
      this.ledger.add(verifyReceipt);
      emit({ request_id: request.request_id, status: 'verified' } as ExecutionResponse);
    } else {
      emit({ request_id: request.request_id, status: 'failed', evidence: { reason: 'verification failed' } } as ExecutionResponse);
      return;
    }

    // Final receipt (sealed capsule)
    const finalReceipt: Receipt = { step: 'receipt', timestamp: new Date().toISOString(), details: {} };
    this.ledger.add(finalReceipt);
    emit({
      request_id: request.request_id,
      status: 'completed',
      receipts: this.ledger.getAll(),
      final_state: { capsuleId: 'capsule-' + request.request_id, receipts: this.ledger.getAll() }
    } as ExecutionResponse);
  }
}
