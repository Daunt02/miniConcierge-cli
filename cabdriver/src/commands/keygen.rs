use crate::crypto::{compute_fingerprint, generate_keypair, save_keys};
use std::fs;
use std::path::Path;

pub fn execute(
    private_path: &str,
    public_path: &str,
    policy_path: Option<String>,
) -> Result<(), String> {
    let (signing_key, verifying_key) = generate_keypair()?;
    save_keys(private_path, public_path, &signing_key)?;

    let fingerprint = compute_fingerprint(&verifying_key);
    println!("✔ Generated new ECDSA-P256 keypair.");
    println!("  Private key saved to: {}", private_path);
    println!("  Public key saved to : {}", public_path);
    println!("  Public key SHA-256 Fingerprint: {}", fingerprint);

    // If policy file path is provided, update policy.toml with new fingerprint
    if let Some(pol_path) = policy_path {
        let p_path = Path::new(&pol_path);
        if p_path.exists() {
            let mut content = fs::read_to_string(p_path)
                .map_err(|e| format!("Failed to read policy file: {}", e))?;

            // Replace current_key_fingerprint = "..."
            let pattern = "current_key_fingerprint = \"";
            if let Some(idx) = content.find(pattern) {
                let start_idx = idx + pattern.len();
                if let Some(end_idx) = content[start_idx..].find('"') {
                    let full_end = start_idx + end_idx;
                    content.replace_range(start_idx..full_end, &fingerprint);

                    // Also update last_rotation_date
                    let date_pattern = "last_rotation_date = \"";
                    if let Some(d_idx) = content.find(date_pattern) {
                        let d_start = d_idx + date_pattern.len();
                        if let Some(d_end) = content[d_start..].find('"') {
                            let d_full_end = d_start + d_end;
                            let today = chrono::Utc::now().to_rfc3339();
                            content.replace_range(d_start..d_full_end, &today);
                        }
                    }

                    fs::write(p_path, content)
                        .map_err(|e| format!("Failed to write updated policy file: {}", e))?;
                    println!(
                        "✔ Updated '{}' with new key fingerprint and rotation date.",
                        pol_path
                    );
                }
            }
        }
    }

    Ok(())
}
