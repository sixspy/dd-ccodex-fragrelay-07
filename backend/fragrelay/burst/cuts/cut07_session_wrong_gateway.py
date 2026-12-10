"""Cut07 — 会话错绑网关禁拼进他源报文（乙路径：残片冷库隔离草稿）.

主写路径 ``fragment.ingest_fragment`` 已接入错绑裁定：当分片网关与会话
绑定网关不一致时，分片不会进入入站表 / 位图 / 拼包预览 / 正式报文，而是
进入发送网关自己的残片冷库隔离草稿。

本处理器是该主链路的可观测探针：投递一个完整分片包即可复现裁定并返回
隔离结果；只带 ``probe`` 字段时保持空桩 ``pending`` 语义。
"""

from __future__ import annotations

from typing import Any

from backend.fragrelay.burst import fragment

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
            "cut": "cut07_session_wrong_gateway",
            "note": "会话错绑网关 探针：投递完整分片包以触发主写路径隔离裁定",
            "received": payload,
        }
    result = fragment.burst_feed_from_json({field: payload[field] for field in _REQUIRED_FIELDS})
    if result.get("status") == "quarantined_wrong_gateway":
        return {
            "verdict": "guarded",
            "cut": "cut07_session_wrong_gateway",
            "note": "错绑片已隔离至发送网关残片冷库，未拼入他源报文",
            **result,
        }
    return {
        "verdict": result.get("status", "accepted"),
        "cut": "cut07_session_wrong_gateway",
        "note": "该分片与会话绑定网关一致，走正常入站流程",
        "ingest": result,
    }
