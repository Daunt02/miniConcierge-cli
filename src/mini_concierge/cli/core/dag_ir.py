from __future__ import annotations
import re
from pydantic import BaseModel, Field, field_validator
from typing import Any

# Allowlists for user-supplied DAG fields to prevent injection via node IDs
# or action strings flowing into ledger records and terminal output.
_SAFE_ID_RE = re.compile(r'^[\w\-. ]{1,256}$')
_SAFE_ACTION_RE = re.compile(r'^[\w\-.:/ ]{1,512}$')

class DagNode(BaseModel):
    nodeId: str
    type: str = Field(..., pattern="^(ToolExecution|MemoryWrite|SystemAction)$")
    action: str
    inputs: dict[str, Any] = Field(default_factory=dict)

    @field_validator('nodeId')
    @classmethod
    def validate_node_id(cls, v: str) -> str:
        if not _SAFE_ID_RE.match(v):
            raise ValueError(
                f"nodeId {v!r} contains disallowed characters. "
                "Use only word characters, hyphens, dots, or spaces (max 256)."
            )
        return v

    @field_validator('action')
    @classmethod
    def validate_action(cls, v: str) -> str:
        if not _SAFE_ACTION_RE.match(v):
            raise ValueError(
                f"action {v!r} contains disallowed characters. "
                "Use only word characters, hyphens, colons, slashes, dots, or spaces (max 512)."
            )
        return v

class DagEdge(BaseModel):
    sourceNodeId: str
    targetNodeId: str
    condition: str = "success"

class ExecutionDag(BaseModel):
    dagId: str
    version: str = "1.0"
    nodes: list[DagNode]
    edges: list[DagEdge]
    intentHash: str = ""
    createdAt: str = ""

class DagValidator:
    @staticmethod
    def validate_dag(dag: ExecutionDag) -> None:
        """Enforces all DAG constraints specified in SYSTEM_CONTRACT.md."""
        # 1. Node count checks
        if len(dag.nodes) > 25:
            raise ValueError("DAG exceeds maximum limit of 25 nodes")
        
        # 2. Cycle detection & Topological Sort
        node_map = {n.nodeId: n for n in dag.nodes}
        adj: dict[str, list[str]] = {n.nodeId: [] for n in dag.nodes}
        in_degree: dict[str, int] = {n.nodeId: 0 for n in dag.nodes}
        
        for edge in dag.edges:
            if edge.sourceNodeId not in adj or edge.targetNodeId not in adj:
                raise ValueError(f"Edge refers to non-existent node: {edge.sourceNodeId} -> {edge.targetNodeId}")
            adj[edge.sourceNodeId].append(edge.targetNodeId)
            in_degree[edge.targetNodeId] += 1
            
        # Fanout check
        for source, targets in adj.items():
            if len(targets) > 3:
                raise ValueError(f"Node {source} exceeds max fanout of 3")
                
        # Kahn's algorithm
        queue = [n for n, d in in_degree.items() if d == 0]
        visited_count = 0
        depth_map: dict[str, int] = {n: 1 for n in in_degree}
        
        while queue:
            curr = queue.pop(0)
            visited_count += 1
            curr_depth = depth_map[curr]
            if curr_depth > 3:
                raise ValueError(f"DAG depth exceeds maximum depth of 3 at node {curr}")
                
            for neighbor in adj[curr]:
                depth_map[neighbor] = max(depth_map[neighbor], curr_depth + 1)
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)
                    
        if visited_count != len(dag.nodes):
            raise ValueError("DAG contains cycles or disconnected elements")

def topological_sort(dag: ExecutionDag) -> list[list[DagNode]]:
    """Returns nodes ordered by execution layers (topological sorting chunks)."""
    node_map = {n.nodeId: n for n in dag.nodes}
    adj: dict[str, list[str]] = {n.nodeId: [] for n in dag.nodes}
    in_degree: dict[str, int] = {n.nodeId: 0 for n in dag.nodes}
    
    for edge in dag.edges:
        adj[edge.sourceNodeId].append(edge.targetNodeId)
        in_degree[edge.targetNodeId] += 1
        
    queue = [n for n, d in in_degree.items() if d == 0]
    layers: list[list[DagNode]] = []
    
    while queue:
        current_layer_ids = list(queue)
        queue.clear()
        layer_nodes = sorted([node_map[nid] for nid in current_layer_ids], key=lambda n: n.nodeId)
        layers.append(layer_nodes)
        
        for curr in current_layer_ids:
            for neighbor in adj[curr]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)
                    
    return layers
