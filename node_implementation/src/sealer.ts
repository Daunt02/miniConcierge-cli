import * as crypto from 'crypto';
import * as fs from 'fs';
import { ExecutionDag } from './compiler';

export function deterministicStringify(val: any): string {
  if (val === null) return 'null';
  if (typeof val !== 'object') {
    return JSON.stringify(val);
  }
  if (Array.isArray(val)) {
    return '[' + val.map(deterministicStringify).join(',') + ']';
  }
  const keys = Object.keys(val).sort();
  const parts = keys.map(k => `${JSON.stringify(k)}:${deterministicStringify(val[k])}`);
  return '{' + parts.join(',') + '}';
}

export function sealDagToCapsule(dag: ExecutionDag, keyPath?: string, signerId: string = 'default_signer'): any {
  const payload: Record<string, any> = {
    version: '1.0',
    dagId: dag.dagId,
    intentHash: dag.intentHash,
    createdAt: dag.createdAt,
    nodes: dag.nodes,
    edges: dag.edges,
    signer: signerId,
    timestamp: new Date().toISOString()
  };

  const serializedPayload = deterministicStringify(payload);
  const manifestHash = crypto.createHash('sha256').update(serializedPayload).digest('hex');
  payload.manifestHash = manifestHash;

  const finalPayload = deterministicStringify(payload);
  let signature = '';
  let signed = 'false';

  if (keyPath && fs.existsSync(keyPath)) {
    try {
      const privateKeyPem = fs.readFileSync(keyPath, 'utf8');
      const privateKey = crypto.createPrivateKey(privateKeyPem);
      const sigBuffer = crypto.sign(null, Buffer.from(finalPayload), privateKey);
      signature = sigBuffer.toString('hex');
      signed = 'true';
    } catch (e) {
      // Fallback signature
      signature = crypto.createHmac('sha256', 'default_worm_secret').update(finalPayload).digest('hex');
    }
  } else {
    // Fallback HMAC
    signature = crypto.createHmac('sha256', 'default_worm_secret').update(finalPayload).digest('hex');
  }

  payload.signature = signature;
  payload.signed = signed;

  return payload;
}

