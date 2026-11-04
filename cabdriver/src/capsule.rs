use crate::crypto::{compute_fingerprint, verify_signature, VerifyingKey};
use crate::executor::execute_manifest;
use crate::manifest::Manifest;
use crate::receipt::Receipt;
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct SealedCapsule {
    pub manifest: Manifest,
    pub receipt: Receipt,
    pub key_fingerprint: String,
    pub sealed_at: DateTime<Utc>,
}

impl SealedCapsule {
    pub fn create_capsule(
        manifest: Manifest,
        receipt: Receipt,
        verifying_key: &VerifyingKey,
    ) -> Self {
        let fingerprint = compute_fingerprint(verifying_key);
        SealedCapsule {
            manifest,
            receipt,
            key_fingerprint: fingerprint,
            sealed_at: Utc::now(),
        }
    }

    pub fn verify(&self, verifying_key: &VerifyingKey) -> Result<String, String> {
        // 1. Verify key fingerprint match
        let expected_fp = compute_fingerprint(verifying_key);
        if self.key_fingerprint != expected_fp {
            return Err(format!(
                "Fingerprint mismatch: expected '{}', got '{}'",
                expected_fp, self.key_fingerprint
            ));
        }

        // 2. Validate receipt signature using verifying key
        let sign_input = format!(
            "{}|{}|{}",
            self.receipt.manifest_id, self.receipt.trace_hash, self.receipt.x_correlation_id
        );
        verify_signature(
            verifying_key,
            sign_input.as_bytes(),
            &self.receipt.signature,
        )?;

        // 3. Replay execution deterministically to check for drift
        let replay_trace = execute_manifest(&self.manifest, &self.receipt.x_correlation_id)?;
        let serialized_replay = serde_json::to_string(&replay_trace.trace_entries)
            .map_err(|e| format!("Serialization error: {}", e))?;

        let mut hasher = Sha256::new();
        hasher.update(serialized_replay.as_bytes());
        let replay_hash = hex::encode(hasher.finalize());

        if replay_hash != self.receipt.trace_hash {
            return Err(format!(
                "DRIFT DETECTED: expected trace hash '{}', got '{}' on replay",
                self.receipt.trace_hash, replay_hash
            ));
        }

        Ok("PASS".to_string())
    }
}
