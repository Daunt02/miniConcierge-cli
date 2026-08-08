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
    elif "⊙tubz_load" in intent:
        # Parse ⊙tubz_load ⟨path⟩ or uuid:<uuid>
        match = re.search(r"⊙tubz_load\s+(?:⟨([^⟩]+)⟩|(uuid:[a-f0-9\-]+)|(\S+))", intent)
        target = match.group(1) or match.group(2) or match.group(3) if match else "resources/tubz/default.tubz"
        nodes.append(DagNode(nodeId="n1", type="TUBzLoad", action="tubz:load", inputs={"target": target}))
    elif "⊙tubz_lookup" in intent:
        # Parse ⊙tubz_lookup uuid:<uuid> index:<n>
        uuid_match = re.search(r"uuid:([a-f0-9\-]+)", intent, re.IGNORECASE)
        idx_match = re.search(r"index:([0-9]+)", intent, re.IGNORECASE)
        target_uuid = uuid_match.group(1) if uuid_match else "default-uuid"
        idx = int(idx_match.group(1)) if idx_match else 0
        nodes.append(DagNode(nodeId="n1", type="TUBzLookup", action="tubz:lookup", inputs={"uuid": target_uuid, "index": idx}))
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
