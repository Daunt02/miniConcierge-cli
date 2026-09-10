export interface ExecutionRequest {
  request_id: string;
  intent: string;
  capabilities: string[];
  policy_context?: Record<string, unknown>;
  resources?: Record<string, unknown>;
  mode: 'dry-run' | 'simulation' | 'supervised' | 'autonomous';
}

export interface ExecutionResponse {
  request_id: string;
  status: 'received' | 'planned' | 'governed' | 'executed' | 'verified' | 'completed' | 'failed';
  plan_hash?: string;
  execution_id?: string;
  receipts?: Receipt[];
  evidence?: Record<string, unknown>;
  final_state?: Record<string, unknown>;
}

export interface Receipt {
  step: string;
  timestamp: string;
  details: Record<string, unknown>;
}
