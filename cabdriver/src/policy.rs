use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct PolicyConfig {
    pub gates: GatesPolicy,
    pub signing: SigningPolicy,
    #[serde(default)]
    pub sandbox: SandboxPolicy,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct GatesPolicy {
    pub c0_threshold: f64,
    pub c1_threshold: f64,
    pub c2_threshold: f64,
    pub c3_threshold: f64,
    pub c4_threshold: f64,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct SigningPolicy {
    pub key_rotation_days: u32,
    pub current_key_fingerprint: String,
    pub last_rotation_date: String,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct SandboxPolicy {
    #[serde(default = "default_max_cpu")]
    pub max_cpu_ms: u64,
    #[serde(default = "default_max_mem")]
    pub max_memory_mb: u64,
    #[serde(default = "default_max_wall")]
    pub max_wall_time_sec: u64,
}

impl Default for SandboxPolicy {
    fn default() -> Self {
        Self {
            max_cpu_ms: default_max_cpu(),
            max_memory_mb: default_max_mem(),
            max_wall_time_sec: default_max_wall(),
        }
    }
}

fn default_max_cpu() -> u64 {
    2000
}
fn default_max_mem() -> u64 {
    512
}
fn default_max_wall() -> u64 {
    30
}

impl PolicyConfig {
    pub fn load_from_file<P: AsRef<Path>>(path: P) -> Result<Self, String> {
        let content =
            fs::read_to_string(path).map_err(|e| format!("Failed to read policy file: {}", e))?;
        toml::from_str(&content).map_err(|e| format!("Failed to parse policy TOML: {}", e))
    }

    pub fn print_show(&self) {
        println!("============================================================");
        println!(" miniConcierge C0-C4 Gate and Sandbox Policies              ");
        println!("============================================================");
        println!("Gates:");
        println!(
            "  C0 Intake Threshold      : {:.2} (Min score for ingestion)",
            self.gates.c0_threshold
        );
        println!(
            "  C1 Integrity Threshold   : {:.2} (Max structural schema deviation)",
            self.gates.c1_threshold
        );
        println!(
            "  C2 Budget Threshold      : {:.2} (Max projected resource usage fraction)",
            self.gates.c2_threshold
        );
        println!(
            "  C3 Execute Threshold     : {:.2} (Min confidence score for sandbox run)",
            self.gates.c3_threshold
        );
        println!(
            "  C4 Finalize Threshold    : {:.2} (Signature integrity verification margin)",
            self.gates.c4_threshold
        );
        println!();
        println!("Signing Policy:");
        println!(
            "  Key Rotation Interval    : {} days",
            self.signing.key_rotation_days
        );
        println!(
            "  Current Key Fingerprint  : '{}'",
            self.signing.current_key_fingerprint
        );
        println!(
            "  Last Rotation Date       : '{}'",
            self.signing.last_rotation_date
        );
        println!();
        println!("Tool Sandbox Policy:");
        println!(
            "  Max CPU Execution Time   : {} ms",
            self.sandbox.max_cpu_ms
        );
        println!(
            "  Max Memory Allocation    : {} MB",
            self.sandbox.max_memory_mb
        );
        println!(
            "  Max Wall-clock Timeout   : {} sec",
            self.sandbox.max_wall_time_sec
        );
        println!("============================================================");
    }
}
