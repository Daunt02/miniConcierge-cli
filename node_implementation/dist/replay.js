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
exports.verifyCapsuleSignature = verifyCapsuleSignature;
const crypto = __importStar(require("crypto"));
const fs = __importStar(require("fs"));
const sealer_1 = require("./sealer");
function verifyCapsuleSignature(capsule, publicKeyPath) {
    const payloadToVerify = { ...capsule };
    const signatureHex = payloadToVerify.signature;
    delete payloadToVerify.signature;
    delete payloadToVerify.signed;
    const serialized = (0, sealer_1.deterministicStringify)(payloadToVerify);
    if (publicKeyPath && fs.existsSync(publicKeyPath)) {
        try {
            const publicKeyPem = fs.readFileSync(publicKeyPath, 'utf8');
            const publicKey = crypto.createPublicKey(publicKeyPem);
            const sigBytes = Buffer.from(signatureHex, 'hex');
            return crypto.verify(null, Buffer.from(serialized), publicKey, sigBytes);
        }
        catch (e) {
            return false;
        }
    }
    // HMAC verification fallback
    const expected = crypto.createHmac('sha256', 'default_worm_secret').update(serialized).digest('hex');
    if (expected.length !== signatureHex.length) {
        return false;
    }
    return crypto.timingSafeEqual(Buffer.from(expected, 'hex'), Buffer.from(signatureHex, 'hex'));
}
