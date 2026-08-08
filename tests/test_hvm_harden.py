import time
from pathlib import Path
from mini_concierge.cli.core.hvm import HolographicVirtualMachine


def test_execute_plugin_subprocess_timeout(tmp_path: Path):
    # Create a payload that sleeps longer than the timeout
    code = """
import time
time.sleep(2)
print('done')
"""
    hvm = HolographicVirtualMachine()
    # run with short timeout (1s)
    run_id = hvm.execute_plugin(code, context_globals={"__timeout__": 1})
    assert isinstance(run_id, str)


def test_execute_plugin_inprocess_virtualfs_and_drifts():
    code = """
with open('virtual_out.txt','w',encoding='utf-8') as f:
    f.write('hello')
print('inproc')
"""
    hvm = HolographicVirtualMachine()
    res = hvm.execute_plugin(code, context_globals={"__inproc__": True})
    assert isinstance(res, dict)
    assert res["status"] == "COMPLETED"
    assert res["state_drifts"] == 1
