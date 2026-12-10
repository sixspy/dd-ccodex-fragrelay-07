import base64, hashlib, os, tempfile, threading
tmp = tempfile.mkdtemp()
os.environ["FRAGRELAY_DB"] = os.path.join(tmp, "stress.sqlite")
from backend.fragrelay import db
from backend.fragrelay.seed import bootstrap_database
from backend.fragrelay.burst.fragment import FragmentPacket, ingest_fragment
db.reset_database_for_tests(); bootstrap_database()

def pkt(sk, seq, text, gw):
    raw = text.encode()
    return FragmentPacket(sk, seq, 4, base64.b64encode(raw).decode(),
        hashlib.sha256(str(seq).encode()+raw).hexdigest(), gw, "mesh-burst-v3")

SK = "MSG-STRESS"
GWS = ["GW-NORTH-01", "GW-RIVER-02", "GW-HILL-03"]
outcomes = []
lock = threading.Lock()
barrier = threading.Barrier(12)

def worker(gw, seq):
    barrier.wait()
    try:
        r = ingest_fragment(pkt(SK, seq, f"{gw}-{seq}", gw))
        with lock: outcomes.append((gw, r["status"]))
    except Exception as exc:
        with lock: outcomes.append((gw, f"EXC:{type(exc).__name__}"))

threads = [threading.Thread(target=worker, args=(GWS[i % 3], i % 4)) for i in range(12)]
for t in threads: t.start()
for t in threads: t.join()

from collections import Counter
print("结果分布:", Counter(s for _, s in outcomes))
assert not any(str(s).startswith("EXC") for _, s in outcomes), "存在裸异常"
with db.transaction() as conn:
    sess = db.fetch_all(conn, "SELECT id, gateway_id FROM burst_sessions WHERE session_key=?", (SK,))
    assert len(sess) == 1, "会话被双开"
    sid = sess[0]["id"]; owner = sess[0]["gateway_id"]
    ingress = db.fetch_all(conn, "SELECT DISTINCT source_gateway_id FROM fragment_ingress WHERE session_id=?", (sid,))
    owners = {r["source_gateway_id"] for r in ingress}
    formal = db.fetch_all(conn, "SELECT COUNT(*) c FROM formal_messages WHERE message_uid=?", (SK,))
    drafts = db.fetch_all(conn, "SELECT origin_gateway_id, state FROM quarantine_drafts WHERE session_key=?", (SK,))
    print("会话唯一属主网关 id:", owner, "| 入站片来源网关集合:", owners, "| 正式报文数:", formal[0]["c"])
    print("隔离草稿来源:", Counter((r["origin_gateway_id"], r["state"]) for r in drafts))
    assert owners == {owner}, "他源片混进入站表"
    assert formal[0]["c"] <= 1
    assert all(d["state"] == "quarantined" for d in drafts)
    # 每个非属主网关的失败片都应在隔离草稿里（每网关4序列）
    for gw_id in {1,2,3} - {owner}:
        assert sum(1 for d in drafts if d["origin_gateway_id"] == gw_id) == 4
print("PASS: 12 路并发无双成、无裸异常、他源片全数隔离")
