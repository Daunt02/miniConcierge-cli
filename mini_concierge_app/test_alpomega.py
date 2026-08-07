import sys
sys.stdout.reconfigure(encoding='utf-8')
import typer
from typer.testing import CliRunner
from mini_concierge.commands.alpomega import alpomega_app
from mini_concierge.commands.execution import execution_app

runner = CliRunner()

print("Testing ALPOmega Run...")
result = runner.invoke(alpomega_app, ["run", "print('hello from alpomega')"])
print(result.output)

print("Testing Sandbox Execution...")
result2 = runner.invoke(execution_app, ["sandbox", "print('hello from sandbox')"])
print(result2.output)

print("Testing Sandbox Shell Injection Rejection...")
result3 = runner.invoke(execution_app, ["sandbox", "echo 'hello'; rm -rf /"])
print(result3.output)

print("Testing Audit Trail...")
capsule_path = "SealedCapsule.json"
result4 = runner.invoke(execution_app, ["audit-trail", capsule_path])
print(result4.output)
