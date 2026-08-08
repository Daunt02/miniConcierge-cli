import json
from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.dag_sealer import seal_dag_to_capsule, resign_capsule_file
from mini_concierge.cli.commands.keygen import app as keygen_app
from typer.testing import CliRunner

# Create capsule
intent = 'Store reminder'
dag = compile_intent(intent)
capsule = seal_dag_to_capsule(dag, key_path=None, signer_id='original')
path = 'debug_capsule.json'
with open(path,'w',encoding='utf-8') as f:
    json.dump(capsule,f)

# rotate key
r = CliRunner().invoke(keygen_app, ['rotate','--key-id','rot1','--set-current'])
print('rotate rc', r.exit_code)
print(r.output)

# call resign
try:
    updated = resign_capsule_file(path)
    print('resigned ok', updated.get('last_signed_by'))
except Exception as e:
    print('resign failed', e)
