use crate::capsule::SealedCapsule;
use crate::diff::{diff_capsules, print_diff};
use std::fs;
use std::path::Path;

pub fn execute(capsule_a_path: &str, capsule_b_path: &str) -> Result<(), String> {
    let file_a = Path::new(capsule_a_path);
    if !file_a.exists() {
        return Err(format!(
            "First capsule file not found: '{}'",
            capsule_a_path
        ));
    }
    let content_a =
        fs::read_to_string(file_a).map_err(|e| format!("Failed to read first capsule: {}", e))?;
    let capsule_a: SealedCapsule = serde_json::from_str(&content_a)
        .map_err(|e| format!("Invalid JSON structure in first capsule: {}", e))?;

    let file_b = Path::new(capsule_b_path);
    if !file_b.exists() {
        return Err(format!(
            "Second capsule file not found: '{}'",
            capsule_b_path
        ));
    }
    let content_b =
        fs::read_to_string(file_b).map_err(|e| format!("Failed to read second capsule: {}", e))?;
    let capsule_b: SealedCapsule = serde_json::from_str(&content_b)
        .map_err(|e| format!("Invalid JSON structure in second capsule: {}", e))?;

    let diff = diff_capsules(&capsule_a, &capsule_b);
    print_diff(&diff);
    Ok(())
}
