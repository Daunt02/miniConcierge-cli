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
exports.deterministicStringify = deterministicStringify;
exports.sealDagToCapsule = sealDagToCapsule;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
function deterministicStringify(val) {
    if (val === null)
        return 'null';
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
function sealDagToCapsule(dag, keyPath, signerId = 'default_signer') {
    const payload = {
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
        }
        catch (e) {
            // Fallback signature
            signature = crypto.createHmac('sha256', 'default_worm_secret').update(finalPayload).digest('hex');
        }
    }
    else {
        // Fallback HMAC
        signature = crypto.createHmac('sha256', 'default_worm_secret').update(finalPayload).digest('hex');
    }
    payload.signature = signature;
    payload.signed = signed;
    return payload;
}
