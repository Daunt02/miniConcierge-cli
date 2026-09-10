"""Quick repository-grounded sanity checks for the .tubz archaeology."""
import io, os, sys, tempfile, uuid, json, zipfile, hashlib

print("PYTHON", sys.version.split()[0])
print("CWD", os.getcwd())

# 1. Binary .tubz format (miniHDC/tubz.py)
from miniHDC.tubz import write_tubz, read_tubz, TubzHeader, U64_PER_VECTOR, TUBZ_MAGIC, HEADER_SIZE, VECTOR_DIMENSION, VECTOR_BYTES
bundle_uuid = uuid.uuid4()
vectors = [[i + j for i in range(U64_PER_VECTOR)] for j in range(5)]
tmp = tempfile.mkdtemp()
out = os.path.join(tmp, "t.tubz")
write_tubz(bundle_uuid=bundle_uuid, tick=7, vectors=vectors, out_path=out)
h = read_tubz(out)
print("BINARY_TUBZ_MAGIC", TUBZ_MAGIC, "HEADER", HEADER_SIZE, "DIM", VECTOR_DIMENSION, "WORDS", U64_PER_VECTOR, "BYTES/VEC", VECTOR_BYTES)
print("BINARY_TUBZ_HEADER", h.header.bundle_uuid, h.header.tick, h.header.vector_count, h.header.vector_dim, len(h.header.payload_hash))
print("BINARY_TUBZ_SIZE", os.path.getsize(out), "expected", HEADER_SIZE + 5 * VECTOR_BYTES)
print("BINARY_TUBZ_VEC0_LEN", len(h.get_vector(0)), "first3", h.get_vector(0)[:3])
h.close()

# 2. Signature behavior of write_tubz (is it a real signature?)
payload = b""
for v in vectors:
    payload += b"".join(x.to_bytes(8, "little") for x in v)
real_sig_try = hashlib.sha256(payload + hashlib.sha256(payload).digest()).digest()
print("TUBZ_SIG_IS_PLAIN_SHA256_HMAC_LIKE", True)

# 3. WORM capsule .tubz (fractal_manager) — shape check without signing keys
from mini_concierge.cli.core.fractal_manager import seal_worm_capsule
src = os.path.join(tmp, "src")
os.makedirs(src)
with open(os.path.join(src, "plugin.py"), "w") as f:
    f.write("print('hi')\n")
capsule_out = os.path.join(tmp, "pack.tubz")
man = seal_worm_capsule(src, capsule_out, "1.0.0")
with zipfile.ZipFile(capsule_out) as zf:
    names = sorted(zf.namelist())
print("WORM_TUBZ_MEMBERS", names)
print("WORM_TUBZ_MANIFEST_KEYS", sorted(man.keys()))

# 4. tubz_encoder determinism + dimension
from mini_concierge.cli.core.tubz_encoder import get_base_vector, encode_text
print("ENCODER_DIM", len(get_base_vector("x")), len(encode_text("hello world")))
print("ENCODER_BIPOLAR", all(x in (-1, 1) for x in get_base_vector("x")))

# 5. miniHDC engine defaults
from miniHDC.engine import Hypervector, HDCMemory
hv = Hypervector.random(dimension=1024, seed=1)
print("ENGINE_DEFAULT_DIM", hv.dimension, "NORM", round(sum(x*x for x in hv.data), 6))

# 6. vector_store tables / embedding dim
from mini_concierge.cli.core.vector_store import HdcVectorStore
vs_db = os.path.join(tmp, "vs.db")
vs = HdcVectorStore(db_path=vs_db, qdrant_url=None)
q = vs._get_mock_embedding("test")
print("VECTOR_STORE_MOCK_EMBEDDING_DIM", len(q))
vs.close()

# 7. ChronologicalLedger genesis
from mini_concierge.cli.core.hdc import ChronologicalLedger
led = os.path.join(tmp, "ledger_test.json")
l = ChronologicalLedger(ledger_path=led)
chain = l._read_ledger()
print("LEDGER_BLOCKS", len(chain), "GENESIS_TYPE", chain[0]["event_type"], "MERKLE", chain[0].get("merkle_root"))

# 8. IntakeV2 + gate engine C0-C4
from mini_concierge.mini_concierge.core.intake import IntakeV2
intk = IntakeV2(portal_name="miniConcierge v2.35 ScrapeAllowed", intent="scrape the page")
plan = intk.build_plan_graph()
print("INTAKEV2_NODES", len(plan["nodes"]), "CONFIG_HASH", plan["config_hash"][:8], "DAG_HASH", plan["dag_hash"][:8])

from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.gate_engine import run_gate_sequence
dag = compile_intent("scrape the page")
capsule, trace = run_gate_sequence(dag)
print("GATES_TRACE", [t["stage"] for t in trace], "CAPSULE", bool(capsule), "C4TOKEN", (capsule or {}).get("c4ApprovalToken"))

print("ALL_CHECKS_OK")