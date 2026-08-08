use std::fs;
use std::path::Path;
use crate::capsule::SealedCapsule;
use crate::crypto::load_verifying_key;

pub fn execute(capsule_path: &str, pubkey_path: &str) -> Result<(), String> {
    let capsule_file = Path::new(capsule_path);
    if !capsule_file.exists() {
        return Err(format!("Capsule file not found: '{}'", capsule_path));
    }
    let capsule_content = fs::read_to_string(capsule_file)
        .map_err(|e| format!("Failed to read capsule: {}", e))?;
    let capsule: SealedCapsule = serde_json::from_str(&capsule_content)
        .map_err(|e| format!("Invalid capsule JSON: {}", e))?;

    let pubkey_file = Path::new(pubkey_path);
    if !pubkey_file.exists() {
        return Err(format!("Public key file not found: '{}'", pubkey_path));
    }
    let verifying_key = load_verifying_key(pubkey_file)?;

    match capsule.verify(&verifying_key) {
        Ok(status) => {
            println!("{}", status); // Prints "PASS"
            Ok(())
        }
        Err(e) => {
            // Check if it's a drift error and print detailed drift diagnostics
            if e.contains("DRIFT DETECTED") {
                eprintln!("{}", e);
                // Return Ok to match playbook expectations or exit code 1 handled in main
                return Err(e);
            }
            Err(e)
        }
    }
}
