"""Cut12 — 双网关同会话争用禁双成.

争用裁定有两层：

1. 主写路径的会话绑定裁定（cut07 同链路）：同一会话键第二个网关的首片
   触发 ``GatewayBindError``，进入该网关自己的冷库隔离草稿，正式报文册
   最多只有一条他源零增的成册记录。
2. 网关写锁 ``gateway_locks``：同网关重入可重入，他网关持锁未过期时
   显式判定 ``contention_blocked``，不再裸抛 UNIQUE 约束错误。

只带 ``probe`` 字段时保持空桩 ``pending`` 语义。
"""

from __future__ import annotations

from typing import Any

from backend.fragrelay import db
from backend.fragrelay.burst import fragment
from backend.fragrelay.burst.errors import GatewayBindError
from backend.fragrelay.mesh import sessions as mesh_sessions

_REQUIRED_FIELDS = (
    "session_key",
    "seq_no",
    "total",
    "payload_b64",
    "checksum_hex",
    "gateway_code",
    "version_tag",
)


def handle(payload: dict[str, Any]) -> dict[str, Any]:
    if not all(field in payload for field in _REQUIRED_FIELDS):
        return {
            "status": "pending",
            "verdict": "pending",
            "cut": "cut12_dual_gateway_contention",
            "note": "双网关争用 探针：投递完整分片包以触发争用裁定",
            "received": payload,
        }

    with db.transaction() as conn:
        gw = db.fetch_one(
            conn,
            "SELECT id FROM mesh_gateways WHERE gateway_code=?",
            (str(payload["gateway_code"]),),
        )
        gateway_id = int(gw["id"]) if gw else -1
        lock_ok = mesh_sessions.acquire_gateway_lock(gateway_id, str(payload["session_key"]))

    if not lock_ok:
        return {
            "status": "contention_blocked",
            "verdict": "blocked",
            "cut": "cut12_dual_gateway_contention",
            "note": "他网关持写锁未过期，争用片拒写",
            "session_key": payload["session_key"],
            "gateway_code": payload["gateway_code"],
        }

    try:
        result = fragment.burst_feed_from_json({field: payload[field] for field in _REQUIRED_FIELDS})
    except GatewayBindError as exc:
        # 理论上主写路径已先行隔离，保留兜底，确保不向调用方泄漏 500。
        return {
            "verdict": "contention_quarantined",
            "cut": "cut12_dual_gateway_contention",
            "note": str(exc),
            "session_key": exc.session_key,
        }

    if result.get("status") == "quarantined_wrong_gateway":
        return {
            "verdict": "contention_quarantined",
            "cut": "cut12_dual_gateway_contention",
            "note": "争用负方分片已隔离，正式报文册无双成",
            **result,
        }
    return {
        "verdict": result.get("status", "accepted"),
        "cut": "cut12_dual_gateway_contention",
        "note": "持锁网关正常写入",
        "ingest": result,
    }
