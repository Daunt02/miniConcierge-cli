use crate::capsule::SealedCapsule;
use serde::{Deserialize, Serialize};

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct DiffReport {
    pub manifest_id_changed: bool,
    pub manifest_version_changed: bool,
    pub nodes_added: Vec<String>,
    pub nodes_removed: Vec<String>,
    pub edges_changed: bool,
    pub trace_hash_changed: bool,
    pub key_fingerprint_changed: bool,
    pub correlation_id_changed: bool,
}

pub fn diff_capsules(a: &SealedCapsule, b: &SealedCapsule) -> DiffReport {
    let manifest_id_changed = a.manifest.id != b.manifest.id;
    let manifest_version_changed = a.manifest.version != b.manifest.version;

    let a_nodes: std::collections::HashSet<String> = a
        .manifest
        .nodes
        .iter()
        .map(|n| n.id().to_string())
        .collect();
    let b_nodes: std::collections::HashSet<String> = b
        .manifest
        .nodes
        .iter()
        .map(|n| n.id().to_string())
        .collect();

    let nodes_removed: Vec<String> = a_nodes.difference(&b_nodes).cloned().collect();
    let nodes_added: Vec<String> = b_nodes.difference(&a_nodes).cloned().collect();

    let edges_changed = serde_json::to_string(&a.manifest.edges).unwrap_or_default()
        != serde_json::to_string(&b.manifest.edges).unwrap_or_default();

    let trace_hash_changed = a.receipt.trace_hash != b.receipt.trace_hash;
    let key_fingerprint_changed = a.key_fingerprint != b.key_fingerprint;
    let correlation_id_changed = a.receipt.x_correlation_id != b.receipt.x_correlation_id;

    DiffReport {
        manifest_id_changed,
        manifest_version_changed,
        nodes_added,
        nodes_removed,
        edges_changed,
        trace_hash_changed,
        key_fingerprint_changed,
        correlation_id_changed,
    }
}

pub fn print_diff(report: &DiffReport) {
    println!("============================================================");
    println!(" miniConcierge Sealed Capsule Diff Report                    ");
    println!("============================================================");
    println!("Manifest ID changed       : {}", report.manifest_id_changed);
    println!(
        "Manifest Version changed  : {}",
        report.manifest_version_changed
    );
    println!("Nodes Added               : {:?}", report.nodes_added);
    println!("Nodes Removed             : {:?}", report.nodes_removed);
    println!("Edges Configuration change: {}", report.edges_changed);
    println!("Execution Trace Hash drift: {}", report.trace_hash_changed);
    println!(
        "Key Fingerprint change    : {}",
        report.key_fingerprint_changed
    );
    println!(
        "Correlation ID changed    : {}",
        report.correlation_id_changed
    );
    println!("============================================================");
}
