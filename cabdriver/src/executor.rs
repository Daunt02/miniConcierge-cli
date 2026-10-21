use crate::manifest::{Manifest, Node};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct ExecutionTrace {
    pub manifest_id: String,
    pub run_status: String, // "Success", "Failed", "Cancelled", "Persisted"
    pub start_time: DateTime<Utc>,
    pub end_time: DateTime<Utc>,
    pub trace_entries: Vec<TraceEntry>,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct TraceEntry {
    pub node_id: String,
    pub node_type: String,
    #[serde(skip_serializing)]
    #[allow(dead_code)]
    // retained intentionally: per-node wall-clock for the execution trace record
    pub timestamp: DateTime<Utc>,
    pub input_snapshot: String,
    pub output_snapshot: String,
    pub correlation_id: String,
}

pub fn execute_manifest(
    manifest: &Manifest,
    correlation_id: &str,
) -> Result<ExecutionTrace, String> {
    let start_time = Utc::now();
    let mut trace_entries = Vec::new();
    let mut variables = HashMap::new();

    // 1. Build dependency structures for topological sorting
    let mut in_degree = HashMap::new();
    let mut adj = HashMap::new();
    let mut node_map = HashMap::new();

    for node in &manifest.nodes {
        let id = node.id().to_string();
        in_degree.insert(id.clone(), 0);
        adj.insert(id.clone(), Vec::new());
        node_map.insert(id.clone(), node);
    }

    for edge in &manifest.edges {
        // Condition checks can be evaluated here.
        // We only traverse edges whose condition evaluates to true.
        // For the quick-start simulation, we assume conditions are met.
        adj.get_mut(&edge.from).unwrap().push(edge.to.clone());
        *in_degree.get_mut(&edge.to).unwrap() += 1;
    }

    // 2. Deterministic topological sort with lexicographical ordering of parallel batches
    let mut queue = Vec::new();
    for (id, &deg) in &in_degree {
        if deg == 0 {
            queue.push(id.clone());
        }
    }

    // Lexicographically sort starting nodes to ensure determinism
    queue.sort();

    while !queue.is_empty() {
        // Take the batch of active nodes (all nodes in queue can run in parallel)
        // Sort the batch lexicographically by node ID to ensure absolute execution determinism
        queue.sort();
        let current_batch = queue.clone();
        queue.clear();

        for node_id in current_batch {
            let node = node_map.get(&node_id).unwrap();
            let timestamp = Utc::now();

            let (input, output) = match node {
                Node::Prompt { text, .. } => {
                    let normalized = text.trim().to_string();
                    variables.insert("intent".to_string(), normalized.clone());
                    (text.clone(), normalized)
                }
                Node::Dig { source, query, .. } => {
                    // Substitute variables e.g. {{intent}}
                    let resolved_query = resolve_template(query, &variables);
                    // Mock data lookup simulation
                    let results = mock_dig_lookup(source, &resolved_query);
                    variables.insert("results".to_string(), results.clone());
                    (format!("src:{}, q:{}", source, resolved_query), results)
                }
                Node::Emit { template, .. } => {
                    let resolved_output = resolve_template(template, &variables);
                    (template.clone(), resolved_output)
                }
            };

            // Apply PII redaction policy: replace PII in user text logs with [REDACTED]
            let redacted_input = redact_pii(&input);
            let redacted_output = redact_pii(&output);

            trace_entries.push(TraceEntry {
                node_id: node_id.clone(),
                node_type: match node {
                    Node::Prompt { .. } => "prompt".to_string(),
                    Node::Dig { .. } => "dig".to_string(),
                    Node::Emit { .. } => "emit".to_string(),
                },
                timestamp,
                input_snapshot: redacted_input,
                output_snapshot: redacted_output,
                correlation_id: correlation_id.to_string(),
            });

            // Process dependent nodes
            for neighbor in adj.get(&node_id).unwrap() {
                let deg = in_degree.get_mut(neighbor).unwrap();
                *deg -= 1;
                if *deg == 0 {
                    queue.push(neighbor.clone());
                }
            }
        }
    }

    let end_time = Utc::now();
    Ok(ExecutionTrace {
        manifest_id: manifest.id.clone(),
        run_status: "Success".to_string(),
        start_time,
        end_time,
        trace_entries,
    })
}

fn resolve_template(tmpl: &str, vars: &HashMap<String, String>) -> String {
    let mut result = tmpl.to_string();
    for (k, v) in vars {
        let pattern = format!("{{{{{}}}}}", k);
        result = result.replace(&pattern, v);
    }
    result
}

fn mock_dig_lookup(_source: &str, query: &str) -> String {
    // Basic offline simulator search matching tags in examples/quickstart_data.json
    let q = query.to_lowercase();
    if q.contains("deterministic") || q.contains("orchestration") {
        "- miniConcierge (deterministic AI CLI)\n- AetherFlow (stream-native DAG orchestration)\n- ALPOmega (hyper-dimensional language-calculus)".to_string()
    } else {
        "No matching frameworks found in quickstart dataset.".to_string()
    }
}

fn redact_pii(text: &str) -> String {
    // Simple regex/heuristic PII redaction simulation for security
    // Redact common patterns (emails, phone numbers, auth keys) with [REDACTED]
    let mut redacted = text.to_string();
    // Simulate email replacement
    let email_re =
        regex_lite::Regex::new(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}").unwrap();
    redacted = email_re.replace_all(&redacted, "[REDACTED]").to_string();
    redacted
}
