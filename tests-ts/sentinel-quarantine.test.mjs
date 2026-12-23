// SENTINEL-T2-QUARANTINE-001 — deny-path regression test.
//
// Proves the quarantined TS policy stub can never allow execution:
//   (a) LegacyPolicyPlaceholder.evaluate(...) === false for every
//       request shape, including autonomous mode;
//   (b) ExecutionEngine.handle(...) emits the denial (failed /
//       policy denied) and never emits a governance-claim or
//       downstream demo status.
//
// The TS runtime is intentionally NOT runnable from src/ (planner.ts
// is absent by quarantine design). This test therefore copies the
// scoped TS sources into a temp dir, applies test-only import
// rewrites (explicit .ts extensions + `import type` for type-only
// imports, required by Node's type stripping), and supplies a
// test-only planner stub that throws if ever called — proving the
// downstream path stays unreachable. Nothing under src/ is created
// or modified by this test.
//
// Run: node tests-ts/sentinel-quarantine.test.mjs

import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const repoRoot = join(dirname(fileURLToPath(import.meta.url)), '..');
const srcDir = join(repoRoot, 'src');

const SOURCES = [
  'sentinel.ts',
  'executionEngine.ts',
  'types.ts',
  'capabilityResolver.ts',
  'adapterDispatcher.ts',
  'adapter.ts',
  'receiptLedger.ts',
  'dummyAdapter.ts',
];

// Test-only rewrites so Node type-stripping can load the copies:
// extensionless relative imports gain .ts; type-only imports become
// `import type`. No logic is altered.
function rewriteForNode(source) {
  return source
    .replace(/from '(\.\/[A-Za-z]+)'/g, "from '$1.ts'")
    // types.ts and adapter.ts export interfaces only: every import
    // from them is type-only and must become `import type`.
    .replace(
      /import \{([^}]*)\} from '(\.\/(?:types|adapter)\.ts)'/g,
      "import type {$1} from '$2'",
    );
}

const work = mkdtempSync(join(tmpdir(), 'sentinel-quarantine-'));
try {
  for (const file of SOURCES) {
    const original = readFileSync(join(srcDir, file), 'utf8');
    writeFileSync(join(work, file), rewriteForNode(original));
  }
  // Test-only planner stub: throws if reached, proving the deny gate
  // makes every downstream stage unreachable. Never written to src/.
  writeFileSync(
    join(work, 'planner.ts'),
    `export class Planner {
  async createPlan() {
    throw new Error('planner stub reached: deny gate failed');
  }
}
`,
  );

  const { LegacyPolicyPlaceholder } = await import(
    pathToFileURL(join(work, 'sentinel.ts')).href
  );
  const { ExecutionEngine } = await import(
    pathToFileURL(join(work, 'executionEngine.ts')).href
  );

  const requests = [
    { request_id: 't1', intent: 'demo', capabilities: [], mode: 'dry-run' },
    { request_id: 't2', intent: 'demo', capabilities: ['x'], mode: 'autonomous' },
    {
      request_id: 't3',
      intent: 'demo',
      capabilities: ['x'],
      mode: 'supervised',
      policy_context: { approved: true, sentinel: 'ALLOW' },
    },
  ];

  // (a) evaluate() denies unconditionally.
  const placeholder = new LegacyPolicyPlaceholder();
  for (const request of requests) {
    const allowed = await placeholder.evaluate(request);
    assert.equal(allowed, false, `evaluate(${request.request_id}) must deny`);
    console.log(`PASS (a) evaluate(${request.request_id}) === false`);
  }

  // (b) handle() emits denial only; no governance or downstream status.
  const FORBIDDEN = ['governed', 'verified', 'completed', 'simulation', 'executed', 'planned'];
  for (const request of requests) {
    const emitted = [];
    const engine = new ExecutionEngine();
    await engine.handle(request, (msg) => emitted.push(msg));
    const statuses = emitted.map((m) => m.status);
    assert.deepEqual(
      statuses,
      ['received', 'failed'],
      `handle(${request.request_id}) must emit received->failed, got ${statuses}`,
    );
    assert.equal(emitted[1].evidence?.reason, 'policy denied');
    for (const status of statuses) {
      assert.ok(!FORBIDDEN.includes(status), `forbidden status emitted: ${status}`);
    }
    console.log(
      `PASS (b) handle(${request.request_id}) emitted [${statuses.join(', ')}], no governance claim`,
    );
  }

  console.log('SENTINEL-T2-QUARANTINE deny-path regression: ALL PASS');
} finally {
  rmSync(work, { recursive: true, force: true });
}
