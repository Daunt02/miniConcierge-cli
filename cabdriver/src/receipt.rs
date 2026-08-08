use serde::{Deserialize, Serialize};
use crate::executor::ExecutionTrace;
use crate::crypto::{sign_payload, SigningKey};
use chrono::{Utc, DateTime};
use sha2::{Digest, Sha256};

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Receipt {
    pub manifest_id: String,
    pub executed_at: DateTime<Utc>,
    pub trace_hash: String,
    pub signature: String,
    pub x_correlation_id: String,
}

impl Receipt {
    pub fn produce_receipt(
        trace: &ExecutionTrace,
        signing_key: &SigningKey,
        correlation_id: &str,
    ) -> Result<Self, String> {
        let serialized_trace = serde_json::to_string(&trace.trace_entries)
            .map_err(|e| format!("Serialization error: {}", e))?;

        let mut hasher = Sha256::new();
        hasher.update(serialized_trace.as_bytes());
        let trace_hash = hex::encode(hasher.finalize());

        let sign_input = format!("{}|{}|{}", trace.manifest_id, trace_hash, correlation_id);
        let signature = sign_payload(signing_key, sign_input.as_bytes())?;

        Ok(Receipt {
            manifest_id: trace.manifest_id.clone(),
            executed_at: trace.end_time,
            trace_hash,
            signature,
            x_correlation_id: correlation_id.to_string(),
        })
    }
}
