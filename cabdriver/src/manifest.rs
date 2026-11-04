use semver::Version;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Manifest {
    pub id: String,
    pub version: String, // Must be valid SemVer
    pub nodes: Vec<Node>,
    pub edges: Vec<Edge>,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
#[serde(tag = "type", rename_all = "lowercase")]
pub enum Node {
    Prompt {
        id: String,
        #[serde(default)]
        description: String,
        text: String,
    },
    Dig {
        id: String,
        #[serde(default)]
        description: String,
        source: String,
        query: String,
    },
    Emit {
        id: String,
        #[serde(default)]
        description: String,
        template: String,
    },
}

impl Node {
    pub fn id(&self) -> &str {
        match self {
            Node::Prompt { id, .. } => id,
            Node::Dig { id, .. } => id,
            Node::Emit { id, .. } => id,
        }
    }
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Edge {
    pub from: String,
    pub to: String,
    #[serde(default = "default_condition")]
    pub condition: String, // e.g. "success", "always", or mini-expression e.g. "{{var}} == \"value\""
}

fn default_condition() -> String {
    "always".to_string()
}

impl Manifest {
    pub fn validate(&self) -> Result<(), String> {
        // 1. Semantic Versioning Check
        if Version::parse(&self.version).is_err() {
            return Err(format!("Invalid SemVer version: '{}'", self.version));
        }

        // 2. Max Nodes constraint (<= 25)
        if self.nodes.is_empty() {
            return Err("Manifest must contain at least one node".to_string());
        }
        if self.nodes.len() > 25 {
            return Err(format!(
                "Manifest contains {} nodes, exceeding max constraint of 25",
                self.nodes.len()
            ));
        }

        // 3. Node uniqueness and ID verification
        let mut node_ids = HashSet::new();
        for node in &self.nodes {
            let id = node.id();
            if id.is_empty() {
                return Err("Node ID cannot be empty".to_string());
            }
            if !node_ids.insert(id.to_string()) {
                return Err(format!("Duplicate node ID found: '{}'", id));
            }
        }

        // 4. Edge validation
        let mut adj = HashMap::new();
        let mut in_degree = HashMap::new();
        for id in &node_ids {
            adj.insert(id.clone(), Vec::new());
            in_degree.insert(id.clone(), 0);
        }

        let mut fan_out = HashMap::new();

        for edge in &self.edges {
            if !node_ids.contains(&edge.from) {
                return Err(format!(
                    "Edge references missing source node: '{}'",
                    edge.from
                ));
            }
            if !node_ids.contains(&edge.to) {
                return Err(format!(
                    "Edge references missing target node: '{}'",
                    edge.to
                ));
            }

            adj.get_mut(&edge.from).unwrap().push(edge.to.clone());
            *in_degree.get_mut(&edge.to).unwrap() += 1;

            // Track fan-out limit (<= 3)
            let out_count = fan_out.entry(edge.from.clone()).or_insert(0);
            *out_count += 1;
            if *out_count > 3 {
                return Err(format!(
                    "Node '{}' fan-out exceeds maximum constraint of 3",
                    edge.from
                ));
            }

            // Validate edge condition mini-grammar
            validate_edge_condition(&edge.condition)?;
        }

        // 5. Acyclicity and Max Depth Check
        let mut sorted = Vec::new();
        let mut queue = Vec::new();
        for (id, &deg) in &in_degree {
            if deg == 0 {
                queue.push(id.clone());
            }
        }

        // Sort initial queue lexicographically to ensure determinism
        queue.sort();

        let mut depth = HashMap::new();
        for id in &node_ids {
            depth.insert(id.clone(), 1);
        }

        while !queue.is_empty() {
            // Sort queue every iteration to guarantee deterministic topological processing
            queue.sort();
            let curr = queue.remove(0);
            sorted.push(curr.clone());

            let curr_depth = *depth.get(&curr).unwrap();
            if curr_depth > 3 {
                return Err(format!(
                    "DAG depth exceeds maximum constraint of 3 starting at node '{}'",
                    curr
                ));
            }

            for neighbor in adj.get(&curr).unwrap() {
                let next_depth = curr_depth + 1;
                if next_depth > *depth.get(neighbor).unwrap() {
                    depth.insert(neighbor.clone(), next_depth);
                }

                let deg = in_degree.get_mut(neighbor).unwrap();
                *deg -= 1;
                if *deg == 0 {
                    queue.push(neighbor.clone());
                }
            }
        }

        if sorted.len() != self.nodes.len() {
            return Err("Cyclic dependency detected in manifest execution graph".to_string());
        }

        // Final depth verification across all nodes
        for (id, d) in &depth {
            if *d > 3 {
                return Err(format!(
                    "DAG depth of node '{}' is {}, exceeding maximum constraint of 3",
                    id, d
                ));
            }
        }

        Ok(())
    }
}

// Mini-expression grammar validation: "success", "always", or "{{var}} == \"value\"", "{{var}} != \"value\"", "{{var}} > 10" etc.
fn validate_edge_condition(cond: &str) -> Result<(), String> {
    let cond_trimmed = cond.trim();
    if cond_trimmed == "success" || cond_trimmed == "always" || cond_trimmed.is_empty() {
        return Ok(());
    }

    // Grammar matching: {{var}} == "value" / {{var}} != "value" / {{var}} > number
    if cond_trimmed.starts_with("{{") && cond_trimmed.contains("}}") {
        let parts: Vec<&str> = cond_trimmed.splitn(2, "}}").collect();
        if parts.len() == 2 {
            let expr = parts[1].trim();
            // Operator checks
            if expr.starts_with("==")
                || expr.starts_with("!=")
                || expr.starts_with(">")
                || expr.starts_with("<")
            {
                return Ok(());
            }
        }
    }

    Err(format!(
        "Invalid edge condition grammar: '{}'. Condition must be 'success', 'always', or match expression grammar '{{{{var}}}} == \"value\"'",
        cond
    ))
}
