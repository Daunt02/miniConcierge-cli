"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
const fs = __importStar(require("fs"));
const compiler_1 = require("./compiler");
const sealer_1 = require("./sealer");
const replay_1 = require("./replay");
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
        const dag = (0, compiler_1.compileIntent)(intent);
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
        const capsule = (0, sealer_1.sealDagToCapsule)(dag, keyPath);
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
        const verified = (0, replay_1.verifyCapsuleSignature)(capsule, keyPath);
        if (verified) {
            console.log('[OK] Signature is VALID. Zero drift detected in payload structure.');
            process.exit(0);
        }
        else {
            console.log('[WARNING] INTEGRITY DRIFT: Capsule signature verification failed!');
            process.exit(1);
        }
    }
    console.error(`Unknown command: ${command}`);
    process.exit(1);
}
main();
