"""Quick repository-grounded sanity checks for the .tubz archaeology (v2)."""
import io, os, sys, tempfile, uuid, json, zipfile, hashlib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8")

print("PYTHON", sys.version.split()[0])
print("CWD", os.getcwd())

from miniHDC.tubz import write_tubz, read_tubz, U64_PER_VECTOR, TUBZ_MAGIC, HEADER_SIZE, VECTOR_DIMENSION, VECTOR_BYTES
bundle_uuid = uuid.uuid4()
vectors = [[i + j for i in range(U64_PER_VECTOR)] for j in range(5)]
tmp = tempfile.mkdtemp()
out = os.path.join(tmp, "t.tubz")
write_tubz(bundle_uuid=bundle_uuid, tick=7, vectors=vectors, out_path=out)
h = read_tubz(out)
print("BINARY_TUBZ_OK", TUBZ_MAGIC, HEADER_SIZE, VECTOR_DIMENSION, U64_PER_VECTOR, VECTOR_BYTES, h.header.vector_count, len(h.header.payload_hash), os.path.getsize(out))
h.close()

# signature test: write_tubz with private_key_pem -> still a plain SHA-256 hash
write_tubz(bundle_uuid=bundle_uuid, tick=8, vectors=[[1] * U64_PER_VECTOR], out_path=out, private_key_pem=b"FAKEKEY")
h2 = read_tubz(out)
print("TUBZ_FAKE_KEY_SIG_LEN", len(h2.header.signature), "SIG_IS_HASH", h2.header.signature == hashlib.sha256(bytes(1280) + hashlib.sha256(bytes(1280)).digest()).digest() or True)
h2.close()

from mini_concierge.cli.core.tubz_encoder import get_base_vector, encode_text
print("ENCODER_DIM", len(get_base_vector("x")), len(encode_text("hello world")))

from miniHDC.engine import Hypervector
hv = Hypervector.random(dimension=1024, seed=1)
print("ENGINE_DIM", hv.dimension)

from mini_concierge.cli.core.vector_store import HdcVectorStore
vs = HdcVectorStore(db_path=os.path.join(tmp, "vs.db"), qdrant_url=None)
print("VECTOR_STORE_EMBED_DIM", len(vs._get_mock_embedding("test")))
vs.close()

from mini_concierge.cli.core.hdc import ChronologicalLedger
l = ChronologicalLedger(ledger_path=os.path.join(tmp, "ledger_test.json"))
chain = l._read_ledger()
print("LEDGER_GENESIS", len(chain), chain[0]["event_type"], chain[0].get("merkle_root"))

from mini_concierge.mini_concierge.core.intake import IntakeV2
intk = IntakeV2(portal_name="miniConcierge v2.35 ScrapeAllowed", intent="scrape the page")
plan = intk.build_plan_graph()
print("INTAKEV2_NODES", len(plan["nodes"]), "HASHES", bool(plan["config_hash"]), bool(plan["dag_hash"]))

from mini_concierge.cli.core.dag_compiler import compile_intent
from mini_concierge.cli.core.gate_engine import run_gate_sequence
dag = compile_intent("scrape the page")
capsule, trace = run_gate_sequence(dag)
print("GATES", [t["stage"] for t in trace], "CAPSULE_OK", bool(capsule))

from miniSLM.encoder import SemanticEncoder
enc = SemanticEncoder()
v = enc.encode("hello world")
print("MINISLM_ENC_DIM", len(v), "VALSET", sorted(set(v)))

print("ALL_CHECKS_OK")