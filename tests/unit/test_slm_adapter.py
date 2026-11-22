import pytest

from miniSLM.encoder import SemanticEncoder
from miniSLM.mcp_client import MCPClient


def test_encoder_determinism():
    encoder = SemanticEncoder(dimension=10000)
    v1 = encoder.encode("Explain quantum computing", seed=42)
    v2 = encoder.encode("Explain quantum computing", seed=42)
    v3 = encoder.encode("Explain quantum computing", seed=99)

    assert v1 == v2
    assert v1 != v3
    assert len(v1) == 10000

def test_mcp_client_mock_execution():
    # Test client mock execution in safe ceiling
    client = MCPClient(command=None, effect_ceiling="READ")
    res = client.execute_tool("read_file", {"path": "test.txt"}, tool_effect="READ")
    assert res["result"]["status"] == "SUCCESS"
    assert "Mock execution" in res["result"]["content"]

def test_mcp_client_permission_denied():
    # Test ceiling boundary violations
    client = MCPClient(command=None, effect_ceiling="READ")
    with pytest.raises(PermissionError):
        client.execute_tool("write_file", {"path": "test.txt", "content": "hello"}, tool_effect="WRITE")

def test_mcp_client_stochastic_isolation():
    # Test stochastic isolation logic
    client = MCPClient(command=None, effect_ceiling="DETERMINISTIC")

    # Running a deterministic tool should succeed
    res = client.execute_tool("pure_add", {"a": 1, "b": 2}, tool_effect="DETERMINISTIC")
    assert res["result"]["status"] == "SUCCESS"

    # Running a stochastic tool in deterministic ceiling must raise ValueError
    with pytest.raises(ValueError):
        client.execute_tool("random_sample", {}, tool_effect="STOCHASTIC")

def test_slm_adapter_run(tmp_path):
    from miniSLM.adapter import SLMAdapter
    # D-006-1 (MINIHDC-HARDEN-006, contract 4.0): the adapter requires a
    # tenant; the repo test uses "test" on an isolated tmp persistence
    # path (the default CWD-relative path must not gain real state from
    # a test run). No assertion changed.
    adapter = SLMAdapter(tenant="test", persistence_path=str(tmp_path / "mem.json"))
    res = adapter.run("Generate test function")
    assert "bluf" in res or "Deterministic" in res

