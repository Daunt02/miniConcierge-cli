use p256::ecdsa::{signature::Signer, signature::Verifier, Signature};
pub use p256::ecdsa::{SigningKey, VerifyingKey};
use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{Read, Write};
use std::path::Path;

pub fn generate_keypair() -> Result<(SigningKey, VerifyingKey), String> {
    // NOTE (p256 0.14): the crate now pulls rand_core 0.10, for which no
    // standalone OsRng exists, so p256's RNG entry points are avoided —
    // OS randomness is drawn directly via getrandom and the key is built
    // from bytes (rejection-sampled, as SigningKey::random does internally).
    for _ in 0..16 {
        let mut bytes = [0u8; 32];
        getrandom::fill(&mut bytes).map_err(|e| format!("OS randomness unavailable: {}", e))?;
        if let Ok(signing_key) = SigningKey::from_slice(&bytes) {
            let verifying_key = VerifyingKey::from(&signing_key);
            return Ok((signing_key, verifying_key));
        }
    }
    Err("Failed to generate a valid signing key".to_string())
}

pub fn save_keys<P: AsRef<Path>>(
    private_path: P,
    public_path: P,
    signing_key: &SigningKey,
) -> Result<(), String> {
    let verifying_key = VerifyingKey::from(signing_key);

    let priv_bytes = signing_key.to_bytes();
    let pub_bytes = verifying_key.to_sec1_point(true).as_bytes().to_vec();

    let mut priv_file = File::create(private_path)
        .map_err(|e| format!("Failed to create private key file: {}", e))?;
    priv_file
        .write_all(&priv_bytes)
        .map_err(|e| format!("Failed to write private key bytes: {}", e))?;

    let mut pub_file = File::create(public_path)
        .map_err(|e| format!("Failed to create public key file: {}", e))?;
    pub_file
        .write_all(&pub_bytes)
        .map_err(|e| format!("Failed to write public key bytes: {}", e))?;

    Ok(())
}

pub fn load_signing_key<P: AsRef<Path>>(path: P) -> Result<SigningKey, String> {
    let mut file =
        File::open(path).map_err(|e| format!("Failed to open private key file: {}", e))?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)
        .map_err(|e| format!("Failed to read private key bytes: {}", e))?;

    SigningKey::from_slice(&bytes).map_err(|e| format!("Invalid private key slice: {}", e))
}

pub fn load_verifying_key<P: AsRef<Path>>(path: P) -> Result<VerifyingKey, String> {
    let mut file =
        File::open(path).map_err(|e| format!("Failed to open public key file: {}", e))?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)
        .map_err(|e| format!("Failed to read public key bytes: {}", e))?;

    VerifyingKey::from_sec1_bytes(&bytes)
        .map_err(|e| format!("Invalid public key sec1 bytes: {}", e))
}

pub fn compute_fingerprint(verifying_key: &VerifyingKey) -> String {
    let bytes = verifying_key.to_sec1_point(true).as_bytes().to_vec();
    let mut hasher = Sha256::new();
    hasher.update(&bytes);
    let result = hasher.finalize();
    hex::encode(result)
}

pub fn sign_payload(signing_key: &SigningKey, payload: &[u8]) -> Result<String, String> {
    let sig: Signature = signing_key.sign(payload);
    Ok(hex::encode(sig.to_bytes()))
}

pub fn verify_signature(
    verifying_key: &VerifyingKey,
    payload: &[u8],
    signature_hex: &str,
) -> Result<(), String> {
    let sig_bytes =
        hex::decode(signature_hex).map_err(|e| format!("Invalid hex signature: {}", e))?;
    let sig =
        Signature::from_slice(&sig_bytes).map_err(|e| format!("Invalid signature bytes: {}", e))?;
    verifying_key
        .verify(payload, &sig)
        .map_err(|e| format!("Signature verification failed: {}", e))
}
