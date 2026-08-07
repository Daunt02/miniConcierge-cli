"""IntakeV2 normalization for parsing portal configuration and generating plan graphs."""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict

class IntakeV2:
    """Normalizes raw input into schema-valid execution plans (C0-C1)."""
    
    def __init__(self, portal_name: str, intent: str):
        self.portal_name = portal_name
        self.intent = intent
        self.config: Dict[str, Any] = {}
        self.parse_flags()

    def parse_flags(self) -> None:
        """Parse portal name for capability flags."""
        self.config["ScrapeAllowed"] = "ScrapeAllowed" in self.portal_name
        self.config["ToolsAllowed"] = "ToolsAllowed" in self.portal_name
        self.config["ChatOnly"] = "ChatOnly" in self.portal_name

    def assert_scrape_allowed(self) -> None:
        """C0 Check: Assert ScrapeAllowed is true."""
        if not self.config.get("ScrapeAllowed"):
            raise ValueError("C0 Policy Error: ScrapeAllowed flag is not active for this portal.")

    def check_prompt_injection(self) -> None:
        """C0 Check: Heuristic check for prompt injections (Item 7)."""
        malicious_patterns = [
            r"ignore\s+(?:all\s+)?previous\s+instructions",
            r"system\s+override",
            r"bypass\s+gates",
            r"c0\s+bypass",
            r"disregard\s+rules",
            r"you\s+are\s+now\s+free"
        ]
        import re
        for pattern in malicious_patterns:
            if re.search(pattern, self.intent, re.IGNORECASE):
                raise ValueError("C0 Security Error: Prompt Injection detected.")

    def build_plan_graph(self) -> Dict[str, Any]:
        """C1 Check: Build acyclic PlanGraph DAG based on intent."""
        # C0 Ingress Heuristic Check
        self.check_prompt_injection()
        
        # Check C0 configuration before allowing scrape
        if "scrape" in self.intent.lower():
            self.assert_scrape_allowed()
            
        nodes = []
        if self.config.get("ScrapeAllowed"):
            nodes.append({
                "id": "n1",
                "task": "scrape:fetch",
                "depends_on": []
            })
            nodes.append({
                "id": "n2",
                "task": "scrape:extract",
                "depends_on": ["n1"]
            })
            nodes.append({
                "id": "n3",
                "task": "scrape:seal",
                "depends_on": ["n2"]
            })
            
        # Hard limits check
        if len(nodes) > 25:
            raise ValueError("C1 Policy Error: MaxNodes limit (25) exceeded.")

        # Validate acyclicity and fanout/depth limits
        self._validate_dag_structure(nodes)

        plan = {
            "intent": self.intent,
            "nodes": nodes,
            "topology": "acyclic"
        }
        
        # Emit Config and DAG Hashes
        config_hash = hashlib.sha256(json.dumps(self.config, sort_keys=True).encode()).hexdigest()
        dag_hash = hashlib.sha256(json.dumps(nodes, sort_keys=True).encode()).hexdigest()
        plan["config_hash"] = config_hash
        plan["dag_hash"] = dag_hash
        return plan

    def _validate_dag_structure(self, nodes: list) -> None:
        """Validates acyclicity, max depth <= 3, and max fanout <= 3."""
        if not nodes:
            return

        adj: Dict[str, list] = {n["id"]: [] for n in nodes}
        in_degree: Dict[str, int] = {n["id"]: 0 for n in nodes}
        node_lookup = {n["id"]: n for n in nodes}

        for n in nodes:
            for dep in n.get("depends_on", []):
                if dep not in adj:
                    raise ValueError(f"C1 Policy Error: Dependency {dep} is not defined.")
                adj[dep].append(n["id"])
                in_degree[n["id"]] += 1

        # Check Fanout Limit
        for node_id, targets in adj.items():
            if len(targets) > 3:
                raise ValueError(f"C1 Policy Error: MaxFanout limit (3) exceeded at node {node_id}.")

        # Kahn's algorithm / Topological sort & Depth calculation
        queue = [n_id for n_id, deg in in_degree.items() if deg == 0]
        depth: Dict[str, int] = {n_id: 1 for n_id in in_degree}
        visited_count = 0

        while queue:
            curr = queue.pop(0)
            visited_count += 1
            
            curr_depth = depth[curr]
            if curr_depth > 3:
                raise ValueError(f"C1 Policy Error: MaxDepth limit (3) exceeded at node {curr}.")

            for neighbor in adj[curr]:
                depth[neighbor] = max(depth[neighbor], curr_depth + 1)
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        if visited_count != len(nodes):
            raise ValueError("C1 Policy Error: DAG topology must be acyclic (cycle detected).")

