import base64, hashlib, os, tempfile, time, statistics
tmp = tempfile.mkdtemp()
os.environ["FRAGRELAY_DB"] = os.path.join(tmp, "b.sqlite")
from backend.fragrelay import db
from backend.fragrelay.seed import bootstrap_database
from backend.fragrelay.burst.fragment import FragmentPacket, ingest_fragment
db.reset_database_for_tests(); bootstrap_database()

def pkt(sk, seq, text, gw):
    raw = text.encode()
    return FragmentPacket(sk, seq, 2, base64.b64encode(raw).decode(),
        hashlib.sha256(str(seq).encode()+raw).hexdigest(), gw, "mesh-burst-v3")

sk = "MSG-BUDGET"
ingest_fragment(pkt(sk, 0, "北风-0", "GW-NORTH-01"))
bad = pkt(sk, 1, "岭脊-1", "GW-HILL-03")
ingest_fragment(bad)
samples = []
for _ in range(50):
    t = time.perf_counter(); ingest_fragment(bad); samples.append((time.perf_counter()-t)*1000)
samples.sort()
p95 = samples[int(50*0.95)-1]
print(f"misbind replay n=50  max={max(samples):.2f}ms  p95={p95:.2f}ms  median={statistics.median(samples):.2f}ms  budget=150ms")
with db.transaction() as conn:
    drafts = db.fetch_one(conn, "SELECT COUNT(*) c FROM quarantine_drafts WHERE session_key=? AND state='quarantined'", (sk,))["c"]
    cold = db.fetch_one(conn, "SELECT COUNT(*) c FROM cold_fragments WHERE session_key=? AND reason='会话错绑网关隔离草稿'", (sk,))["c"]
    formal = db.fetch_one(conn, "SELECT COUNT(*) c FROM formal_messages WHERE message_uid=?", (sk,))["c"]
    ingress = db.fetch_one(conn, "SELECT COUNT(*) c FROM fragment_ingress f JOIN burst_sessions s ON s.id=f.session_id WHERE s.session_key=?", (sk,))["c"]
print(f"账实: 隔离草稿={drafts} 冷库记录={cold} 正式报文={formal} 入站片={ingress}")
assert drafts == cold == 51 and formal == 0 and ingress == 1 and p95 < 150
print("PASS: 账实同时成立，预算内")
