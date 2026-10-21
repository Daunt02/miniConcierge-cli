"""
Unit tests for the CabDriver PortalConfig, PortalParser, and Sentinel state kinematics engine.
"""
from mini_concierge.cli.core.cab_driver import PortalParser
from mini_concierge.cli.core.sentinel_core import SentinelCore


def test_portal_parser_canonical_chat_only():
    portal_name = "miniConcierge v2.35 ChatOnly"
    config = PortalParser.parse(portal_name)

    assert config.name == portal_name
    assert config.version == "2.35"
    assert config.chat_only is True
    assert config.web_allowed is False
    assert config.tools_allowed is False
    assert config.scrape_allowed is False
    assert config.effect_ceiling == "READ"
    assert len(config.allowed_adapters) == 0

def test_portal_parser_tools_and_scrape():
    portal_name = "miniConcierge v2.35 ToolsAllowed + ScrapeAllowed + WebAllowed"
    config = PortalParser.parse(portal_name)

    assert config.version == "2.35"
    assert config.chat_only is False
    assert config.web_allowed is True
    assert config.tools_allowed is True
    assert config.scrape_allowed is True
    assert config.effect_ceiling == "WRITE"
    assert "agent_executor" in config.allowed_adapters
    assert "http_scraper" in config.allowed_adapters
    assert "browser_driver" in config.allowed_adapters

def test_portal_config_stable_hash():
    p1 = "miniConcierge v2.35 ChatOnly"
    p2 = "miniConcierge v2.35 ChatOnly"

    c1 = PortalParser.parse(p1)
    c2 = PortalParser.parse(p2)

    assert c1.get_config_hash() == c2.get_config_hash()


def test_cab_driver_educator():
    from rich.panel import Panel

    from mini_concierge.cli.core.cab_driver import CabDriverEducator

    # Uneducated intents
    assert CabDriverEducator.is_uneducated_or_incomplete("hello") is True
    assert CabDriverEducator.is_uneducated_or_incomplete("what is a DAG?") is True
    assert CabDriverEducator.is_uneducated_or_incomplete("") is True
    assert CabDriverEducator.is_uneducated_or_incomplete("help me") is True

    # Complete/Educated intents
    assert CabDriverEducator.is_uneducated_or_incomplete("pack_publish + hvm_execute") is False
    assert CabDriverEducator.is_uneducated_or_incomplete("ledger_verify + scrub_sensitive_keys") is False

    # Panel generation
    panel = CabDriverEducator.generate_guidance_panel("what is this?")
    assert isinstance(panel, Panel)
    assert "[CabDriver-ED]" in panel.renderable.markup

def test_sentinel_state_kinematics_below_threshold():
    sentinel = SentinelCore()
    # Mock stable transition (low deviation)
    prev = [1.0, 0.0, 0.0]
    curr = [1.0, 0.01, 0.0]

    event = sentinel.evaluate_state_kinematics("test", "op", curr, prev, threshold_multiplier=3.0)
    assert event is None

def test_sentinel_state_kinematics_above_threshold_trigger():
    sentinel = SentinelCore()
    sentinel.config["kairos"]["threshold"] = 0.5

    # Mock severe deviation: current vector deviates significantly from previous
    prev = [1.0, 0.0, 0.0]
    curr = [0.0, 2.0, 0.0] # Change is sqrt(1 + 4) = sqrt(5) = 2.23 > 0.5 * 3 = 1.5

    event = sentinel.evaluate_state_kinematics("test", "op_spike", curr, prev, threshold_multiplier=3.0)
    assert event is not None
    assert event["payload"]["kairos_trigger"] is True
    assert event["payload"]["polling_bypassed"] is True
    assert event["payload"]["potential"] > 1.5
    assert event["payload_type"] == "kairos_trigger"

def test_dynamic_polling_interval():
    from mini_concierge.cli.core.worker_engine import get_dynamic_polling_interval
    # 1. Low potential deviation -> sleep interval should be close to t_max (2.0)
    v1 = [1.0] * 10
    v2 = [1.02] * 10
    t_poll = get_dynamic_polling_interval(v2, v1, threshold=0.85, t_min=0.01, t_max=2.0)
    assert t_poll > 1.5

    # 2. High potential deviation -> sleep interval should drop to t_min (0.01)
    v3 = [5.0] * 10
    t_poll_spike = get_dynamic_polling_interval(v3, v1, threshold=0.85, t_min=0.01, t_max=2.0)
    assert t_poll_spike == 0.01

def test_bus_driver_circular_queue():
    from mini_concierge.cli.core.bus_driver import BusDriverCircularQueue
    queue = BusDriverCircularQueue(capacity=3)

    assert queue.is_empty() is True
    assert queue.enqueue("task_1") is True
    assert queue.enqueue("task_2") is True
    assert queue.enqueue("task_3") is True
    assert queue.is_full() is True

    # Non-blocking enqueue when full should return False
    assert queue.enqueue("task_4", timeout=0.01) is False

    assert queue.dequeue() == "task_1"
    assert queue.dequeue() == "task_2"
    assert queue.size() == 1
    assert queue.dequeue() == "task_3"
    assert queue.is_empty() is True

def test_sentinel_project_system_state():
    sentinel = SentinelCore()
    state_vector = sentinel.project_system_state()

    assert len(state_vector) == sentinel.config["kairos"]["hdc_dimensionality"]
    # Check that it is unit normalized (Euclidean norm is ~1.0)
    import math
    norm = math.sqrt(sum(x**2 for x in state_vector))
    assert abs(norm - 1.0) < 1e-6

def test_strike_simulation_executes():
    from mini_concierge.cli.core.matrix_engine import execute_strike_simulation
    report = execute_strike_simulation()

    assert report["status"] == "SUCCESS"
    assert report["trigger_fired_on_threat"] is True
    assert report["trigger_fired_on_benign"] is False
    assert report["detail"]["threat_potential"] > 1.5

def _udp_loopback_available() -> bool:
    """Probe whether this environment permits UDP loopback traffic.

    Sandboxed runners may block UDP sendto (EPERM); the gossip test would
    then fail deterministically for environmental reasons. Callers should
    pytest.skip() when this returns False.
    """
    import socket
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        rx.bind(("127.0.0.1", 0))
        port = rx.getsockname()[1]
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            tx.sendto(b"probe", ("127.0.0.1", port))
            rx.settimeout(2.0)
            rx.recvfrom(16)
            return True
        except Exception:
            return False
        finally:
            tx.close()
    except Exception:
        return False
    finally:
        rx.close()


def test_immune_mesh_gossip_network():
    import pytest
    if not _udp_loopback_available():
        pytest.skip("UDP loopback unavailable in this environment (sandboxed)")
    from mini_concierge.cli.core.immune_mesh import ImmuneMesh
    # Node A setup
    node_a = ImmuneMesh(host="127.0.0.1", port=0)
    node_a.start_gossip_receiver()

    # Node B setup targeting Node A
    node_b = ImmuneMesh(host="127.0.0.1", port=0, peers=[f"127.0.0.1:{node_a.port}"])

    try:
        threat_hash = "0x8F92A3B1E4C70192"
        node_b.broadcast_threat(threat_hash)

        # Give UDP packet time to arrive locally with a retry loop.
        # Generous budget: CI runners under parallel load can starve the
        # receiver thread well past the old 1s window.
        import time
        success = False
        for _ in range(100):
            if node_a.is_blocked(threat_hash):
                success = True
                break
            time.sleep(0.05)

        assert success is True
    finally:
        node_a.stop()
        node_b.stop()

def test_tachometer_rendering():
    from rich.panel import Panel

    from mini_concierge.cli.core.tachometer import render_tachometer

    p1 = render_tachometer(potential=0.1, threshold=0.85)
    assert isinstance(p1, Panel)
    assert "STABLE" in str(p1.renderable)

    p2 = render_tachometer(potential=3.0, threshold=0.85)
    assert isinstance(p2, Panel)
    assert "CRITICAL" in str(p2.renderable)

def test_circular_queue_backpressure():
    from mini_concierge.cli.core.bus_driver import BusDriverCircularQueue
    queue = BusDriverCircularQueue(capacity=10)

    # 1. Fill to 70% occupancy
    for i in range(7):
        queue.enqueue(f"task_{i}")
    assert queue.get_occupancy_ratio() == 0.7
    assert queue.trigger_backpressure() is False

    # 2. Fill to 90% occupancy (exceeds 80% limit)
    queue.enqueue("task_7")
    queue.enqueue("task_8")
    assert queue.get_occupancy_ratio() == 0.9
    assert queue.trigger_backpressure() is True


def test_portal_guide_cli():
    from typer.testing import CliRunner

    from mini_concierge.cli.main import app

    runner = CliRunner()
    # Mock standard inputs:
    # 1. Version: 2.35
    # 2. ChatOnly: y
    # 3. Proceed to step 2: n (exit early)
    result = runner.invoke(app, ["portal", "guide"], input="2.35\ny\nn\n")
    assert result.exit_code == 0
    assert "CabDriver Onboarding" in result.stdout
    assert "Step 1: The capability Portal Naming Boundary" in result.stdout



