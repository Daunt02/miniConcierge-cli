use std::fs;
use std::path::Path;
use crate::manifest::Manifest;
use crate::receipt::Receipt;
use crate::capsule::SealedCapsule;
use crate::crypto::load_verifying_key;

pub fn execute(
    manifest_path: &str,
    receipt_path: &str,
    output_path: &str,
    pubkey_path: &str,
) -> Result<(), String> {
    let manifest_file = Path::new(manifest_path);
    if !manifest_file.exists() {
        return Err(format!("Manifest file not found: '{}'", manifest_path));
    }
    let manifest_content = fs::read_to_string(manifest_file)
        .map_err(|e| format!("Failed to read manifest: {}", e))?;
    let manifest: Manifest = serde_json::from_str(&manifest_content)
        .map_err(|e| format!("Invalid manifest JSON: {}", e))?;

    let receipt_file = Path::new(receipt_path);
    if !receipt_file.exists() {
        return Err(format!("Receipt file not found: '{}'", receipt_path));
    }
    let receipt_content = fs::read_to_string(receipt_file)
        .map_err(|e| format!("Failed to read receipt: {}", e))?;
    let receipt: Receipt = serde_json::from_str(&receipt_content)
        .map_err(|e| format!("Invalid receipt JSON: {}", e))?;

    let pubkey_file = Path::new(pubkey_path);
    if !pubkey_file.exists() {
        return Err(format!("Public key file not found: '{}'", pubkey_path));
    }
    let verifying_key = load_verifying_key(pubkey_file)?;

    let capsule = SealedCapsule::create_capsule(manifest, receipt, &verifying_key);
    let capsule_json = serde_json::to_string_pretty(&capsule)
        .map_err(|e| format!("Failed to serialize sealed capsule: {}", e))?;

    fs::write(output_path, capsule_json)
        .map_err(|e| format!("Failed to write capsule file: {}", e))?;

    println!("✔ Sealed capsule written to '{}'", output_path);
    Ok(())
}
