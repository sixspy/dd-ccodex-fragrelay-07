"""Contention repro: two gateways race to open the same fresh session key."""
import base64, hashlib, os, tempfile, threading, time

tmp = tempfile.mkdtemp()
os.environ["FRAGRELAY_DB"] = os.path.join(tmp, "cont.sqlite")

from backend.fragrelay import db
from backend.fragrelay.seed import bootstrap_database
from backend.fragrelay.burst.fragment import FragmentPacket, ingest_fragment

db.reset_database_for_tests()
bootstrap_database()


def mk(gw, seq, text):
    raw = text.encode()
    return FragmentPacket(
        session_key="MSG-RACE-1", seq_no=seq, total=2,
        payload_b64=base64.b64encode(raw).decode(),
        checksum_hex=hashlib.sha256(str(seq).encode() + raw).hexdigest(),
        gateway_code=gw, version_tag="mesh-burst-v3",
    )

results = {}
barrier = threading.Barrier(2)

def worker(name, gw, seq, text):
    barrier.wait()
    try:
        results[name] = ingest_fragment(mk(gw, seq, text))
    except Exception as exc:  # noqa
        results[name] = f"ERROR: {exc}"

t1 = threading.Thread(target=worker, args=("river", "GW-RIVER-02", 0, "江河片0"))
t2 = threading.Thread(target=worker, args=("hill", "GW-HILL-03", 1, "岭脊片1"))
t1.start(); t2.start(); t1.join(); t2.join()
for k, v in results.items():
    if isinstance(v, dict):
        print(k, "->", v.get("status"), "sid=", v.get("session_id"))
    else:
        print(k, "->", v)

with db.transaction() as conn:
    rows = db.fetch_all(conn, """
        SELECT s.session_key, g.gateway_code, f.seq_no, f.source_gateway_id, sg.gateway_code AS src
        FROM burst_sessions s
        JOIN mesh_gateways g ON g.id=s.gateway_id
        LEFT JOIN fragment_ingress f ON f.session_id=s.id
        JOIN mesh_gateways sg ON sg.id=f.source_gateway_id
        WHERE s.session_key='MSG-RACE-1' ORDER BY f.seq_no
    """)
    for r in rows:
        print("DB:", dict(r))
    formal = db.fetch_all(conn, "SELECT message_uid, gateway_id, body_text FROM formal_messages WHERE message_uid='MSG-RACE-1'")
    print("formal:", [dict(r) for r in formal])
