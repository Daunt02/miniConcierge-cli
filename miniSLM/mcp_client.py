"""
miniSLM MCP (Model Context Protocol) JSON-RPC Client Capability Surface
Allows the DAG execution engine to invoke local/remote tools via JSON-RPC,
while strictly enforcing stochastic isolation and effect-lattice boundaries.
"""

import json
import sys
import subprocess
from typing import Any, Dict, List, Optional

class EffectLattice:
    """Defines effect-lattice levels for capability checking."""
    DETERMINISTIC = 0
    STOCHASTIC = 1
    READ = 2
    WRITE = 3
    TRANSACT = 4

    @classmethod
    def from_str(cls, val: str) -> int:
        mapping = {
            "DETERMINISTIC": cls.DETERMINISTIC,
            "STOCHASTIC": cls.STOCHASTIC,
            "READ": cls.READ,
            "WRITE": cls.WRITE,
            "TRANSACT": cls.TRANSACT,
        }
        return mapping.get(val.upper(), cls.STOCHASTIC)


class MCPClient:
    """
    Active runtime capability surface executing local tool services via MCP JSON-RPC.
    """

    def __init__(self, command: Optional[List[str]] = None, effect_ceiling: str = "READ"):
        self.command = command
        self.effect_ceiling = EffectLattice.from_str(effect_ceiling)
        self._id_counter = 0

    def _next_id(self) -> int:
        self._id_counter += 1
        return self._id_counter

    def execute_tool(self, tool_name: str, arguments: Dict[str, Any], tool_effect: str = "STOCHASTIC") -> Dict[str, Any]:
        """
        Executes an MCP tool call if it complies with the effect lattice boundaries.
        Enforces STOCHASTIC isolation against DETERMINISTIC contexts.
        """
        req_effect = EffectLattice.from_str(tool_effect)

        # Enforce STOCHASTIC Isolation:
        # If the context is strictly DETERMINISTIC, calling a STOCHASTIC tool is prohibited
        # unless explicit entropy-measurement (de-randomization/grounding) is applied.
        if self.effect_ceiling == EffectLattice.DETERMINISTIC and req_effect == EffectLattice.STOCHASTIC:
            raise ValueError(
                f"Stochastic isolation violation: Cannot flow STOCHASTIC output from '{tool_name}' "
                f"into a strictly DETERMINISTIC execution node without a measurement operator."
            )

        # Enforce Effect-Lattice Ceiling Boundaries
        if req_effect > self.effect_ceiling:
            raise PermissionError(
                f"Capability violation: Tool '{tool_name}' requires effect level '{tool_effect}', "
                f"which exceeds the configured portal effect ceiling."
            )


        # Construct standard JSON-RPC payload
        rpc_id = self._next_id()
        payload = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments
            },
            "id": rpc_id
        }

        # If no command is configured, run in mock sandbox mode
        if not self.command:
            return {
                "jsonrpc": "2.0",
                "id": rpc_id,
                "result": {
                    "status": "SUCCESS",
                    "content": f"Mock execution of tool '{tool_name}' with args {arguments}",
                    "effect_applied": tool_effect
                }
            }

        try:
            # Spawn the MCP server process
            process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            stdout_data, stderr_data = process.communicate(input=json.dumps(payload), timeout=10)
            
            if process.returncode != 0:
                raise RuntimeError(f"MCP server process exited with code {process.returncode}: {stderr_data}")
                
            response = json.loads(stdout_data)
            if "error" in response:
                raise RuntimeError(f"MCP JSON-RPC Error: {response['error']}")
            return response
            
        except subprocess.TimeoutExpired as te:
            process.kill()
            raise TimeoutError(f"MCP tool execution timed out: {te}")
        except Exception as e:
            raise RuntimeError(f"Failed to execute MCP tool call: {e}")
