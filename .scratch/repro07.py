"""Reproduce fragrelay-07: session bound to north, hill pushes same session key."""
import base64
import hashlib
import os
import tempfile

tmp = tempfile.mkdtemp()
os.environ["FRAGRELAY_DB"] = os.path.join(tmp, "repro.sqlite")

from fastapi.testclient import TestClient

from backend.fragrelay import db
from backend.fragrelay.app import app
from backend.fragrelay.seed import bootstrap_database

db.reset_database_for_tests()
bootstrap_database()
client = TestClient(app)
token = client.post("/api/auth/login", json={"username": "mesh01", "password": "mesh01"}).json()["token"]
H = {"Authorization": f"Bearer {token}"}


def pkt(session_key, seq, total, text, gw, ver="mesh-burst-v3"):
    raw = text.encode()
    b64 = base64.b64encode(raw).decode()
    h = hashlib.sha256(str(seq).encode() + raw).hexdigest()
    return {
        "session_key": session_key, "seq_no": seq, "total": total,
        "payload_b64": b64, "checksum_hex": h,
        "gateway_code": gw, "version_tag": ver,
    }

SK = "MSG-REPRO-07"
print("== step1: north opens session with frag 0/2 ==")
r = client.post("/api/burst/ingest", json=pkt(SK, 0, 2, "北风正文-片0", "GW-NORTH-01"), headers=H)
print(r.status_code, r.json().get("status"), "preview=", r.json().get("preview", {}).get("text"))

print("== step2: HILL pushes same session key (misbind) ==")
r = client.post("/api/burst/ingest", json=pkt(SK, 1, 2, "岭脊混缝-片1", "GW-HILL-03"), headers=H)
print(r.status_code, r.text[:300])

print("== step3: RIVER also pushes same session key (contention) ==")
r = client.post("/api/burst/ingest", json=pkt(SK, 1, 2, "江河混缝-片1", "GW-RIVER-02"), headers=H)
print(r.status_code, r.text[:300])

print("== state checks ==")
ingress = client.get("/api/burst/recent", headers=H).json()
mine = [f for f in ingress if f["session_key"] == SK]
print("ingress rows for session:", [(f["seq_no"], f["gateway_code"]) for f in mine])
prev = client.get(f"/api/preview/{SK}", headers=H).json()
print("preview text:", prev["fragments"] and "".join(
    __import__("base64").b64decode(f["payload_b64"]).decode() for f in sorted(prev["fragments"], key=lambda x: x["seq_no"])))
print("bitmap:", prev["bitmap"])
formal = client.get("/api/formal/messages", headers=H).json()
print("formal rows for session:", [m["message_uid"] for m in formal if m["session_key"] == SK])
cold = client.get("/api/cold/list", headers=H).json()
print("cold rows for session:", [(c["seq_no"], c["gateway_code"], c["reason"]) for c in cold["items"] if c["session_key"] == SK])
print("cut07 endpoint:", client.post("/api/cuts/cut07", json={"probe": True}, headers=H).json())
