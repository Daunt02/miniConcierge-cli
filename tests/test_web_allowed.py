import pytest
import time
from mini_concierge.cli.core.web_adapter import WebSearchAdapter, WebFetchAdapter, WebExtractAdapter
from mini_concierge.cli.core.orchestrator import BoundedAgentOrchestrator
from mini_concierge.cli.core.dag_ir import DagNode
from mini_concierge.cli.core.memory_guard import ExecutionStateGuard, ExecutionState

def test_web_search_adapter():
    results = WebSearchAdapter.search("test query")
    assert len(results) > 0
    assert "url" in results[0]
    assert "title" in results[0]
    assert "snippet" in results[0]

def test_web_fetch_adapter_mock():
    # Attempting to fetch a valid web URL or checking scheme validation
    with pytest.raises(ValueError):
        WebFetchAdapter.fetch("ftp://example.com")
        
    # Standard request test targeting example.com
    res = WebFetchAdapter.fetch("https://example.com")
    assert "status_code" in res
    assert "content" in res

def test_web_extract_pii_redaction():
    html_content = """
    <html>
        <body>
            <h1>Test Page</h1>
            <p>Contact support at admin@example.com or call 123-456-7890.</p>
        </body>
    </html>
    """
    res = WebExtractAdapter.extract(html_content, "text")
    assert "extracted_text" in res
    extracted = res["extracted_text"]
    assert "[REDACTED_EMAIL]" in extracted
    assert "[REDACTED_PHONE]" in extracted
    assert "admin@example.com" not in extracted
    assert "123-456-7890" not in extracted
    assert res["pii_redacted"] is True

def test_workflow_orchestrator_web_execution():
    orchestrator = BoundedAgentOrchestrator()
    # "search python news" should compile to web:search -> web:fetch -> web:extract
    res = orchestrator.run_workflow("search python news")
    
    assert "dag" in res
    assert "execution_log" in res
    assert "verification" in res
    assert res["verification"]["is_verified"] is True
    assert len(res["execution_log"]) == 3
    
    # Check sequence
    actions = [log["action"] for log in res["execution_log"]]
    assert actions == ["web:search", "web:fetch", "web:extract"]

def test_sentinel_c3_gate_fetch_limit():
    orchestrator = BoundedAgentOrchestrator()
    # Manually run ExecutorAgent's web fetch multiple times to trigger limit breach
    state_guard = ExecutionStateGuard(ExecutionState.NodeExecuting)
    node = DagNode(nodeId="n_test", type="ToolExecution", action="web:fetch", inputs={"url": "https://example.com"})
    
    # First 5 should succeed or complete without rate limit error (though might take a few seconds due to 2s cooldown)
    # To avoid long test runs, we can bypass/mock time.sleep in the test or keep checks quick.
    # Let's mock time.sleep to run quickly
    import time
    original_sleep = time.sleep
    time.sleep = lambda x: None
    
    try:
        # Run 5 times (should pass)
        for _ in range(5):
            orchestrator.executor._handle_web_fetch(node, state_guard)
        
        # 6th time should raise a Sentinel C3 Gate Violation error
        with pytest.raises(RuntimeError, match="Sentinel C3 Gate Violation"):
            orchestrator.executor._handle_web_fetch(node, state_guard)
    finally:
        time.sleep = original_sleep
