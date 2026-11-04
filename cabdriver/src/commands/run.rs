use crate::crypto::load_signing_key;
use crate::executor::execute_manifest;
use crate::manifest::Manifest;
use crate::receipt::Receipt;
use std::fs;
use std::path::Path;

pub fn execute(
    manifest_path: &str,
    output_path: &str,
    key_path: &str,
    correlation_id: Option<String>,
) -> Result<(), String> {
    let corr_id = correlation_id.unwrap_or_else(|| {
        let id = uuid::Uuid::new_v4().to_string();
        id
    });

    let manifest_file = Path::new(manifest_path);
    if !manifest_file.exists() {
        return Err(format!("Manifest file not found: '{}'", manifest_path));
    }

    let content =
        fs::read_to_string(manifest_file).map_err(|e| format!("Failed to read manifest: {}", e))?;

    let manifest: Manifest = serde_json::from_str(&content)
        .map_err(|e| format!("Invalid JSON manifest structure: {}", e))?;

    manifest.validate()?;

    let key_file = Path::new(key_path);
    if !key_file.exists() {
        return Err(format!(
            "Private key not found at '{}'. Run keygen first.",
            key_path
        ));
    }
    let signing_key = load_signing_key(key_file)?;

    // Echo Header in console diagnostic
    eprintln!("X-Correlation-Id: {}", corr_id);

    let trace = execute_manifest(&manifest, &corr_id)?;
    let receipt = Receipt::produce_receipt(&trace, &signing_key, &corr_id)?;

    let receipt_json = serde_json::to_string_pretty(&receipt)
        .map_err(|e| format!("Failed to serialize receipt: {}", e))?;

    fs::write(output_path, receipt_json)
        .map_err(|e| format!("Failed to write receipt output: {}", e))?;

    println!(
        "✔ Run completed successfully. Signed receipt written to '{}'",
        output_path
    );
    Ok(())
}
