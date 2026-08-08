use std::fs;
use std::path::Path;
use crate::manifest::Manifest;

pub fn execute(manifest_path: &str) -> Result<(), String> {
    let path = Path::new(manifest_path);
    if !path.exists() {
        return Err(format!("Manifest file not found: '{}'", manifest_path));
    }

    let content = fs::read_to_string(path)
        .map_err(|e| format!("Failed to read manifest file: {}", e))?;

    let manifest: Manifest = serde_json::from_str(&content)
        .map_err(|e| format!("JSON Schema syntax validation failed: {}", e))?;

    manifest.validate()?;

    println!("✔ Manifest '{}' is structurally valid.", manifest.id);
    Ok(())
}
