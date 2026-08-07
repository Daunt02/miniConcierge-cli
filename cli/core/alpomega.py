import json
import hashlib
import uuid
import re
from datetime import datetime, timezone
from typing import Dict, List, Any

class IntentParser:
    """
    Translates fuzzy natural language into deterministic DAG execution nodes.
    For scaffolding, uses heuristic regex mapping.
    """
    def __init__(self):
        self.vocabulary_map = {
            r"(?i)(seal|pack|publish|capsule)": {"action": "pack_publish", "deps": []},
            r"(?i)(hash|geometry poetry)": {"action": "pack_hash", "deps": []},
            r"(?i)(run|execute|hvm|sandbox)": {"action": "hvm_execute", "deps": []},
            r"(?i)(verify|check|ledger)": {"action": "ledger_verify", "deps": []}
        }
        
    def parse_intent(self, text: str) -> List[Dict]:
        nodes = []
        node_id_counter = 1
        
        # Simple heuristic matching to build the DAG
        for pattern, node_template in self.vocabulary_map.items():
            if re.search(pattern, text):
                nodes.append({
                    "id": f"node_{node_id_counter}",
                    "action": node_template["action"],
                    "dependencies": node_template["deps"],
                    "status": "PENDING"
                })
                node_id_counter += 1
                
        # If no nodes matched, default to a null operation
        if not nodes:
            nodes.append({
                "id": "node_1",
                "action": "NO_OP",
                "dependencies": [],
                "status": "PENDING"
            })
            
        return nodes

class CheckpointGate:
    """
    Executes C0-C4 governance checks on proposed DAG plans.
    """
    @staticmethod
    def run_gates(dag_nodes: List[Dict]) -> Dict[str, Any]:
        report = {
            "C0_Syntax": True,
            "C1_Permissions": True,
            "C2_StateSafety": True,
            "C3_LedgerReady": True,
            "C4_SealApproval": True,
            "overall_status": "APPROVED"
        }
        
        # Dummy validation logic for scaffolding
        for node in dag_nodes:
            if node["action"] == "NO_OP":
                report["C0_Syntax"] = False
                report["overall_status"] = "REJECTED_SYNTAX_ERROR"
                break
                
        return report

class DigestCapsule:
    """
    Formats the validated DAG plan into an immutable DIGESTCAPSULE 
    with E/I/H provenance tagging.
    """
    @staticmethod
    def create(intent_text: str, dag_nodes: List[Dict], checkpoint_report: Dict) -> Dict:
        capsule = {
            "capsule_id": f"CAP-{uuid.uuid4().hex[:8].upper()}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "provenance": {
                "E_Evidence": "Heuristic NLP Parser v1.0",
                "I_Intent": intent_text,
                "H_Hypothesis": f"Execution will trigger {len(dag_nodes)} node(s)"
            },
            "dag_plan": dag_nodes,
            "governance": checkpoint_report
        }
        
        capsule_bytes = json.dumps(capsule, sort_keys=True).encode('utf-8')
        capsule["capsule_hash"] = hashlib.sha256(capsule_bytes).hexdigest()
        return capsule
