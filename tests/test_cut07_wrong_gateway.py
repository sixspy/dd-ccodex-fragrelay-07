"""fragrelay-07 (cut07) acceptance — 会话错绑网关禁拼进他源报文.

选定乙路径（当班口径，不许改口）：
错绑片进入发送网关自己的残片冷库隔离草稿；他源正式报文裁定前零增，
裁定后一次成型且不得拼进他源。
"""

from __future__ import annotations

import base64
import hashlib
import threading
import time

from fastapi.testclient import TestClient

from backend.fragrelay import db
from backend.fragrelay.app import app
from backend.fragrelay.burst.fragment import FragmentPacket, ingest_fragment
from backend.fragrelay.coldfrag import store as cold_store
from backend.fragrelay.relay import promoter


def _checksum(seq: int, text: str) -> str:
    raw = text.encode("utf-8")
    return hashlib.sha256(str(seq).encode() + raw).hexdigest()


def _packet(session_key: str, seq: int, total: int, text: str, gateway_code: str) -> FragmentPacket:
    raw = text.encode("utf-8")
    return FragmentPacket(
        session_key=session_key,
        seq_no=seq,
        total=total,
        payload_b64=base64.b64encode(raw).decode(),
        checksum_hex=_checksum(seq, text),
        gateway_code=gateway_code,
        version_tag="mesh-burst-v3",
    )


def _body(session_key: str, seq: int, total: int, text: str, gateway_code: str) -> dict:
    raw = text.encode("utf-8")
    return {
        "session_key": session_key,
        "seq_no": seq,
        "total": total,
        "payload_b64": base64.b64encode(raw).decode(),
        "checksum_hex": _checksum(seq, text),
        "gateway_code": gateway_code,
        "version_tag": "mesh-burst-v3",
    }


def _counts(session_key: str) -> dict:
    with db.transaction() as conn:
        sess = db.fetch_one(conn, "SELECT id, gateway_id FROM burst_sessions WHERE session_key=?", (session_key,))
        sid = int(sess["id"]) if sess else None
        ingress = db.fetch_one(
            conn, "SELECT COUNT(*) AS c FROM fragment_ingress WHERE session_id=?", (sid or -1,)
        )
        preview = db.fetch_one(
            conn, "SELECT assembled_preview FROM reassembly_preview WHERE session_id=?", (sid or -1,)
        )
        formal = db.fetch_all(
            conn, "SELECT * FROM formal_messages WHERE message_uid=?", (session_key,)
        )
        drafts = db.fetch_all(
            conn, "SELECT * FROM quarantine_drafts WHERE session_key=?", (session_key,)
        )
        cold = db.fetch_all(
            conn, "SELECT * FROM cold_fragments WHERE session_key=?", (session_key,)
        )
        return {
            "session_id": sid,
            "bound_gateway_id": int(sess["gateway_id"]) if sess else None,
            "ingress": int(ingress["c"]) if ingress else 0,
            "preview_text": preview["assembled_preview"] if preview else "",
            "formal": db.rows_to_dicts(formal),
            "drafts": db.rows_to_dicts(drafts),
            "cold": db.rows_to_dicts(cold),
        }


# ---------- 失败现象甲：岭脊片绝不进入北风正式报文 ----------

def test_misbound_fragment_never_reaches_ingress_or_formal(fresh_db):
    sk = "MSG-C07-A"
    r0 = ingest_fragment(_packet(sk, 0, 2, "北风正文-片0", "GW-NORTH-01"))
    assert r0["status"] == "accepted"
    before = _counts(sk)
    assert before["formal"] == []

    r1 = ingest_fragment(_packet(sk, 1, 2, "岭脊混缝-片1", "GW-HILL-03"))
    # 唯一可观测写结局：隔离草稿
    assert r1["status"] == "quarantined_wrong_gateway"
    assert r1["origin_gateway_code"] == "GW-HILL-03"
    assert r1["bound_gateway_code"] == "GW-NORTH-01"

    after = _counts(sk)
    # 他源正式报文零增、入站表零增、位图零增
    assert after["ingress"] == 1
    assert after["formal"] == []
    assert len(after["drafts"]) == 1
    draft = after["drafts"][0]
    assert draft["state"] == "quarantined"
    # 隔离草稿归属发送网关（岭脊）自己，而不是绑定网关（北风）
    assert draft["origin_gateway_id"] != after["bound_gateway_id"]
    assert draft["bound_gateway_id"] == after["bound_gateway_id"]


# ---------- 失败现象乙：拼包预览不混呼号，裁定后一次成型 ----------

def test_preview_never_merges_foreign_callsign_and_promotes_clean(fresh_db):
    sk = "MSG-C07-B"
    ingest_fragment(_packet(sk, 0, 2, "北风正文-片0", "GW-NORTH-01"))
    ingest_fragment(_packet(sk, 1, 2, "岭脊混缝-片1", "GW-HILL-03"))

    mid = _counts(sk)
    assert "岭脊" not in mid["preview_text"]
    assert mid["preview_text"] == "北风正文-片0"

    # 绑定网关补齐自己的片 1：齐套后一次成型，正文不含他源载荷
    r2 = ingest_fragment(_packet(sk, 1, 2, "北风正文-片1", "GW-NORTH-01"))
    assert r2["status"] == "accepted"
    assert r2["promoted"] is not None

    final = _counts(sk)
    assert len(final["formal"]) == 1
    formal = final["formal"][0]
    assert formal["body_text"] == "北风正文-片0北风正文-片1"
    assert "岭脊" not in formal["body_text"]
    # 隔离草稿仍在，未被升册流程吃掉
    assert len(final["drafts"]) == 1


def test_misbound_replay_is_idempotent_and_stays_quarantined(fresh_db):
    sk = "MSG-C07-REPLAY"
    ingest_fragment(_packet(sk, 0, 3, "北风-0", "GW-NORTH-01"))
    pkt = _packet(sk, 2, 3, "岭脊-2", "GW-HILL-03")
    first = ingest_fragment(pkt)
    second = ingest_fragment(pkt)
    third = ingest_fragment(pkt)
    assert all(r["status"] == "quarantined_wrong_gateway" for r in (first, second, third))

    counts = _counts(sk)
    assert counts["ingress"] == 1
    assert counts["formal"] == []
    # 每次重放都留独立隔离草稿，但正式报文始终零增
    assert len(counts["drafts"]) == 3
    assert all(d["state"] == "quarantined" for d in counts["drafts"])


# ---------- 争用失败现象：江河 + 岭脊同时灌北风会话，只允许一路拼进 ----------

def test_dual_gateway_contention_only_one_wins(fresh_db):
    sk = "MSG-C07-RACE"
    outcomes: dict[str, object] = {}
    barrier = threading.Barrier(2)

    def worker(name: str, gateway: str, seq: int, text: str) -> None:
        barrier.wait()
        try:
            outcomes[name] = ingest_fragment(_packet(sk, seq, 2, text, gateway))
        except Exception as exc:  # noqa: BLE001
            outcomes[name] = exc

    t_hill = threading.Thread(target=worker, args=("hill", "GW-HILL-03", 0, "岭脊片0"))
    t_river = threading.Thread(target=worker, args=("river", "GW-RIVER-02", 1, "江河片1"))
    t_hill.start()
    t_river.start()
    t_hill.join()
    t_river.join()

    statuses = sorted(
        r["status"] if isinstance(r, dict) else f"EXC:{type(r).__name__}" for r in outcomes.values()
    )
    # 一路 accepted，一路隔离；绝不允许两路 accepted，也不允许裸 IntegrityError
    assert statuses == ["accepted", "quarantined_wrong_gateway"]

    counts = _counts(sk)
    assert counts["ingress"] == 1
    assert len(counts["drafts"]) == 1
    assert counts["formal"] == []


# ---------- 第二轴：错绑重放耗时压在预算内，账实同时成立 ----------

def test_misbound_replay_latency_budget(fresh_db):
    sk = "MSG-C07-BUDGET"
    ingest_fragment(_packet(sk, 0, 2, "北风-0", "GW-NORTH-01"))
    pkt = _packet(sk, 1, 2, "岭脊-1", "GW-HILL-03")
    # 预热
    ingest_fragment(pkt)

    replay_ms: list[float] = []
    for _ in range(20):
        start = time.perf_counter()
        result = ingest_fragment(pkt)
        replay_ms.append((time.perf_counter() - start) * 1000)
        assert result["status"] == "quarantined_wrong_gateway"
    p95 = sorted(replay_ms)[int(len(replay_ms) * 0.95) - 1]

    # 账：隔离草稿与冷库记录数一致；实：正式报文零增
    counts = _counts(sk)
    assert len(counts["drafts"]) == 21
    quarantine_cold = [c for c in counts["cold"] if c["reason"] == cold_store.QUARANTINE_REASON]
    assert len(quarantine_cold) == 21
    assert counts["formal"] == []
    # 预算：P95 远低于本地 SQLite 单次写入的宽松预算 150ms
    assert p95 < 150.0, p95


# ---------- 冷库侧门：他源会话键禁止挂靠 ----------

def test_cold_side_door_rejects_foreign_gateway(fresh_db):
    sk = "MSG-C07-SIDEDOOR"
    ingest_fragment(_packet(sk, 0, 2, "北风-0", "GW-NORTH-01"))
    client = TestClient(app)
    token = client.post(
        "/api/auth/login", json={"username": "mesh01", "password": "mesh01"}
    ).json()["token"]
    res = client.post(
        "/api/cold/store",
        json={
            "session_key": sk,
            "seq_no": 1,
            "payload_b64": base64.b64encode("侧门片".encode()).decode(),
            "gateway_code": "GW-HILL-03",
            "reason": "manual_residual",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 400

    counts = _counts(sk)
    assert counts["cold"] == []
    # 无主会话的独立残片仍允许入库
    ok = cold_store.store_residual("MSG-ORPHAN-1", 0, "eA==", "GW-HILL-03", "manual_residual")
    assert ok["id"] > 0


# ---------- HTTP 主链路与 cut07 探针的端到端一致性 ----------

def test_http_ingest_and_cut07_probe_agree(fresh_db):
    client = TestClient(app)
    token = client.post(
        "/api/auth/login", json={"username": "mesh01", "password": "mesh01"}
    ).json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    sk = "MSG-C07-HTTP"

    r0 = client.post("/api/burst/ingest", json=_body(sk, 0, 2, "北风-0", "GW-NORTH-01"), headers=hdr)
    assert r0.status_code == 200 and r0.json()["status"] == "accepted"

    r1 = client.post("/api/burst/ingest", json=_body(sk, 1, 2, "岭脊-1", "GW-HILL-03"), headers=hdr)
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["status"] == "quarantined_wrong_gateway"

    # cut07 探针走同一条主写路径，裁定口径一致
    r2 = client.post("/api/cuts/cut07", json=_body(sk, 1, 2, "岭脊-1", "GW-HILL-03"), headers=hdr)
    assert r2.status_code == 200
    assert r2.json()["verdict"] == "guarded"
    assert r2.json()["status"] == "quarantined_wrong_gateway"

    # 探针空载荷保持 pending
    r3 = client.post("/api/cuts/cut07", json={"probe": True}, headers=hdr)
    assert r3.json()["status"] == "pending"

    # 冷库页面能看到隔离草稿（含来源/绑定呼号两面）
    listed = client.get("/api/cold/list", headers=hdr).json()
    assert listed["summary"]["quarantined_drafts"] >= 2
    drafts = listed["quarantine_drafts"]
    for d in drafts:
        if d["session_key"] == sk:
            assert d["origin_gateway_code"] == "GW-HILL-03"
            assert d["bound_gateway_code"] == "GW-NORTH-01"

    counts = _counts(sk)
    assert counts["formal"] == []
    assert "岭脊" not in counts["preview_text"]


def test_cut12_probe_blocks_or_quarantines_contention(fresh_db):
    client = TestClient(app)
    token = client.post(
        "/api/auth/login", json={"username": "mesh01", "password": "mesh01"}
    ).json()["token"]
    hdr = {"Authorization": f"Bearer {token}"}
    sk = "MSG-C07-CUT12"

    client.post("/api/burst/ingest", json=_body(sk, 0, 2, "北风-0", "GW-NORTH-01"), headers=hdr)
    res = client.post("/api/cuts/cut12", json=_body(sk, 1, 2, "江河-1", "GW-RIVER-02"), headers=hdr)
    assert res.status_code == 200
    assert res.json()["verdict"] in {"contention_quarantined", "blocked"}
    probe = client.post("/api/cuts/cut12", json={"probe": True}, headers=hdr).json()
    assert probe["status"] == "pending" and probe["verdict"] == "pending"

    counts = _counts(sk)
    assert counts["ingress"] == 1
    assert counts["formal"] == []
