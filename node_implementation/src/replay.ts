import * as crypto from 'crypto';
import * as fs from 'fs';
import { deterministicStringify } from './sealer';

export function verifyCapsuleSignature(capsule: any, publicKeyPath?: string): boolean {
  const payloadToVerify = { ...capsule };
  const signatureHex = payloadToVerify.signature;
  delete payloadToVerify.signature;
  delete payloadToVerify.signed;

  const serialized = deterministicStringify(payloadToVerify);

  if (publicKeyPath && fs.existsSync(publicKeyPath)) {
    try {
      const publicKeyPem = fs.readFileSync(publicKeyPath, 'utf8');
      const publicKey = crypto.createPublicKey(publicKeyPem);
      const sigBytes = Buffer.from(signatureHex, 'hex');
      return crypto.verify(null, Buffer.from(serialized), publicKey, sigBytes);
    } catch (e) {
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

