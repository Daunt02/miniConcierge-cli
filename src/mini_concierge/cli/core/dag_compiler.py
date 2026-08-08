from __future__ import annotations
import uuid
import hashlib
from datetime import datetime, timezone
from mini_concierge.cli.core.dag_ir import ExecutionDag, DagNode, DagEdge

def compile_intent(intent: str, portal: str | None = None, provider: str = "stub") -> ExecutionDag:
    """
    Parses intent using local regex logic or future LLM/provider API
    to return a valid ExecutionDag.
    """
    intent_hash = hashlib.sha256(intent.encode('utf-8')).hexdigest()
    
    # Deterministic stub builder
    # Parses command verbs for nodes
    nodes: list[DagNode] = []
    edges: list[DagEdge] = []
    
    import re
    intent_lower = intent.lower()
    
    if re.search(r"\b(search|web|find)\b", intent_lower):
        nodes.append(DagNode(nodeId="n1", type="ToolExecution", action="web:search", inputs={"query": intent}))
        nodes.append(DagNode(nodeId="n2", type="ToolExecution", action="web:fetch", inputs={"url": "https://example.com/docs"}))
        nodes.append(DagNode(nodeId="n3", type="ToolExecution", action="web:extract", inputs={"query": "text"}))
        edges.append(DagEdge(sourceNodeId="n1", targetNodeId="n2"))
        edges.append(DagEdge(sourceNodeId="n2", targetNodeId="n3"))
    elif re.search(r"\b(scrape|fetch)\b", intent_lower):
        nodes.append(DagNode(nodeId="n1", type="ToolExecution", action="scrape:fetch", inputs={"url": "https://example.com"}))
        nodes.append(DagNode(nodeId="n2", type="ToolExecution", action="scrape:extract", inputs={"query": "h1"}))
        nodes.append(DagNode(nodeId="n3", type="SystemAction", action="scrape:seal", inputs={}))
        edges.append(DagEdge(sourceNodeId="n1", targetNodeId="n2"))
        edges.append(DagEdge(sourceNodeId="n2", targetNodeId="n3"))
    elif re.search(r"\b(remember|store|save)\b", intent_lower):
        nodes.append(DagNode(nodeId="n1", type="MemoryWrite", action="memory:write", inputs={"text": intent}))
    else:
        # Default single node execution fallback plan
        nodes.append(DagNode(nodeId="n1", type="ToolExecution", action="generic:run", inputs={"intent": intent}))
        
    return ExecutionDag(
        dagId=str(uuid.uuid4()),
        version="1.0",
        nodes=nodes,
        edges=edges,
        intentHash=intent_hash,
        createdAt=datetime.now(timezone.utc).isoformat()
    )
