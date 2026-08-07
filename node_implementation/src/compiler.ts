import * as crypto from 'crypto';

export interface DagNode {
  nodeId: string;
  type: string;
  action: string;
  inputs: Record<string, any>;
}

export interface DagEdge {
  sourceNodeId: string;
  targetNodeId: string;
  condition: string;
}

export interface ExecutionDag {
  dagId: string;
  version: string;
  nodes: DagNode[];
  edges: DagEdge[];
  intentHash: string;
  createdAt: string;
}

export function compileIntent(intent: string, portal?: string): ExecutionDag {
  const intentHash = crypto.createHash('sha256').update(intent).digest('hex');
  const nodes: DagNode[] = [];
  const edges: DagEdge[] = [];

  const intentLower = intent.toLowerCase();
  if (intentLower.includes('scrape') || intentLower.includes('fetch')) {
    nodes.push({ nodeId: 'n1', type: 'ToolExecution', action: 'scrape:fetch', inputs: { url: 'https://example.com' } });
    nodes.push({ nodeId: 'n2', type: 'ToolExecution', action: 'scrape:extract', inputs: { query: 'h1' } });
    nodes.push({ nodeId: 'n3', type: 'SystemAction', action: 'scrape:seal', inputs: {} });
    edges.push({ sourceNodeId: 'n1', targetNodeId: 'n2', condition: 'success' });
    edges.push({ sourceNodeId: 'n2', targetNodeId: 'n3', condition: 'success' });
  } else if (intentLower.includes('remember') || intentLower.includes('store') || intentLower.includes('save')) {
    nodes.push({ nodeId: 'n1', type: 'MemoryWrite', action: 'memory:write', inputs: { text: intent } });
  } else {
    nodes.push({ nodeId: 'n1', type: 'ToolExecution', action: 'generic:run', inputs: { intent } });
  }

  return {
    dagId: crypto.randomUUID(),
    version: '1.0',
    nodes,
    edges,
    intentHash,
    createdAt: new Date().toISOString()
  };
}

