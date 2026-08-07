import * as fs from 'fs';
import { compileIntent } from './compiler';
import { sealDagToCapsule } from './sealer';
import { verifyCapsuleSignature } from './replay';

function main() {
  const args = process.argv.slice(2);
  const command = args[0];

  if (command === 'compile') {
    const intentIdx = args.indexOf('--intent');
    const outIdx = args.indexOf('--out');
    const intent = intentIdx !== -1 ? args[intentIdx + 1] : '';
    const outFile = outIdx !== -1 ? args[outIdx + 1] : 'plan.json';

    if (!intent) {
      console.error('Error: Intent is required');
      process.exit(1);
    }

    const dag = compileIntent(intent);
    fs.writeFileSync(outFile, JSON.stringify(dag, null, 2), 'utf8');
    console.log(`[OK] DAG compiled successfully and written to ${outFile}`);
    process.exit(0);
  }

  if (command === 'seal') {
    const planIdx = args.indexOf('--plan');
    const keyIdx = args.indexOf('--key');
    const outIdx = args.indexOf('--out');
    const planFile = planIdx !== -1 ? args[planIdx + 1] : '';
    const keyPath = keyIdx !== -1 ? args[keyIdx + 1] : undefined;
    const outFile = outIdx !== -1 ? args[outIdx + 1] : 'SealedCapsule.json';

    if (!planFile || !fs.existsSync(planFile)) {
      console.error(`Error: Plan file ${planFile} not found`);
      process.exit(1);
    }

    const dag = JSON.parse(fs.readFileSync(planFile, 'utf8'));
    const capsule = sealDagToCapsule(dag, keyPath);
    fs.writeFileSync(outFile, JSON.stringify(capsule, null, 2), 'utf8');
    console.log(`[OK] Signed capsule successfully created at ${outFile}`);
    process.exit(0);
  }

  if (command === 'replay') {
    const capsuleIdx = args.indexOf('--capsule');
    const keyIdx = args.indexOf('--key');
    const capsuleFile = capsuleIdx !== -1 ? args[capsuleIdx + 1] : '';
    const keyPath = keyIdx !== -1 ? args[keyIdx + 1] : undefined;

    if (!capsuleFile || !fs.existsSync(capsuleFile)) {
      console.error(`Error: Capsule file ${capsuleFile} not found`);
      process.exit(1);
    }

    const capsule = JSON.parse(fs.readFileSync(capsuleFile, 'utf8'));
    const verified = verifyCapsuleSignature(capsule, keyPath);
    if (verified) {
      console.log('[OK] Signature is VALID. Zero drift detected in payload structure.');
      process.exit(0);
    } else {
      console.log('[WARNING] INTEGRITY DRIFT: Capsule signature verification failed!');
      process.exit(1);
    }
  }

  console.error(`Unknown command: ${command}`);
  process.exit(1);
}

main();
