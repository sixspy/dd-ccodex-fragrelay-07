"""Check cold-store and other side doors for cross-gateway stitching."""
import base64, hashlib, os, tempfile

tmp = tempfile.mkdtemp()
os.environ["FRAGRELAY_DB"] = os.path.join(tmp, "bypass.sqlite")
os.chdir("/workspace")
from fastapi.testclient import TestClient
from backend.fragrelay import db
from backend.fragrelay.app import app
from backend.fragrelay.seed import bootstrap_database

db.reset_database_for_tests()
bootstrap_database()
c = TestClient(app)
tok = c.post("/api/auth/login", json={"username": "mesh01", "password": "mesh01"}).json()["token"]
H = {"Authorization": f"Bearer {tok}"}

def pkt(sk, seq, total, text, gw):
    raw = text.encode()
    return {"session_key": sk, "seq_no": seq, "total": total,
            "payload_b64": base64.b64encode(raw).decode(),
            "checksum_hex": hashlib.sha256(str(seq).encode()+raw).hexdigest(),
            "gateway_code": gw, "version_tag": "mesh-burst-v3"}

SK = "MSG-BYPASS-1"
# north legit frag 0/2
print("north f0:", c.post("/api/burst/ingest", json=pkt(SK,0,2,"北风-0","GW-NORTH-01"), headers=H).status_code)
# hill tries cold-store side door with same session key
r = c.post("/api/cold/store", json={"session_key": SK, "seq_no": 1,
          "payload_b64": base64.b64encode("岭脊冷库侧门-1".encode()).decode(),
          "gateway_code": "GW-HILL-03", "reason": "manual_residual"}, headers=H)
print("cold side-door from hill:", r.status_code, r.json().get("reason"))
# does cold row appear mixed with the session preview?
prev = c.get(f"/api/preview/{SK}", headers=H).json()
print("preview fragments count:", len(prev["fragments"]), "(cold must NOT appear here)")
# direct DB check: any way cold feeds formal?
with db.transaction() as conn:
    cold = db.fetch_all(conn, "SELECT session_key, gateway_code, reason FROM cold_fragments WHERE session_key=?", (SK,))
    print("cold rows:", [dict(r) for r in cold])
