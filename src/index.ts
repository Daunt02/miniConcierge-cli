import express from 'express';
import cors from 'cors';
import { ExecutionEngine } from './executionEngine';
import { ExecutionRequest, ExecutionResponse } from './types';
import { v4 as uuidv4 } from 'uuid';

const app = express();
app.use(cors());
app.use(express.json());

const engine = new ExecutionEngine();

// SSE endpoint
app.post('/execute', (req, res) => {
  const request: ExecutionRequest = {
    request_id: req.body.request_id ?? uuidv4(),
    intent: req.body.intent ?? '',
    capabilities: req.body.capabilities ?? [],
    policy_context: req.body.policy_context,
    resources: req.body.resources,
    mode: req.body.mode ?? 'dry-run',
  };

  // Set SSE headers
  res.set({
    'Content-Type': 'text/event-stream',
    'Cache-Control': 'no-cache',
    Connection: 'keep-alive',
  });

  const emit = (msg: ExecutionResponse) => {
    res.write(`data: ${JSON.stringify(msg)}\n\n`);
  };

  engine.handle(request, emit).catch(err => {
    emit({
      request_id: request.request_id,
      status: 'failed',
      evidence: { error: err.message },
    } as ExecutionResponse);
    res.end();
  });
});

const PORT = process.env.PORT ?? 4000;
app.listen(PORT, () => console.log(`MiniConcierge runtime listening on http://localhost:${PORT}`));

import cors from 'cors';
import { ExecutionEngine } from './executionEngine';
import { ExecutionRequest, ExecutionResponse } from './types';
import { v4 as uuidv4 } from 'uuid';

const app = express();
app.use(cors());
app.use(express.json());

const engine = new ExecutionEngine();

// SSE endpoint
app.post('/execute', (req, res) => {
  const request: ExecutionRequest = {
    request_id: req.body.request_id ?? uuidv4(),
    intent: req.body.intent ?? '',
    capabilities: req.body.capabilities ?? [],
    policy_context: req.body.policy_context,
    resources: req.body.resources,
    mode: req.body.mode ?? 'dry-run'
  };

  // Set SSE headers
  res.set({
    'Content-Type': 'text/event-stream',
    'Cache-Control': 'no-cache',
    Connection: 'keep-alive'
  });

  const emit = (msg: ExecutionResponse) => {
  res.write(`data: ${JSON.stringify(msg)}\n\n`);
};
  res.write(`data: ${JSON.stringify(msg)}\n\n`);
};
n\n);
  };

  engine.handle(request, emit).catch(err => {
    emit({ request_id: request.request_id, status: 'failed', evidence: { error: err.message } } as ExecutionResponse);
    res.end();
  });
});

const PORT = process.env.PORT ?? 4000;
app.listen(PORT, () => console.log(MiniConcierge runtime listening on http://localhost:));
