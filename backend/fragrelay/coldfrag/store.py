"""Cold storage for late or stale mesh fragments.

Two storage tiers live here:

* ``cold_fragments`` — the human-visible residual store rendered on the
  残片冷库 console page.
* ``quarantine_drafts`` — isolation drafts for cut07 wrong-gateway
  fragments. A quarantined fragment is held under the *sending* gateway's
  own name and can never be stitched into another gateway's formal message.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from backend.fragrelay import db

QUARANTINE_REASON = "会话错绑网关隔离草稿"


def _insert_residual(
    conn,
    session_key: str,
    seq_no: int,
    payload_b64: str,
    gateway_code: str,
    reason: str,
    ttl_hours: int = 72,
) -> dict[str, Any]:
    expires = (datetime.utcnow() + timedelta(hours=ttl_hours)).isoformat()
    rid = db.execute(
        conn,
        """
        INSERT INTO cold_fragments(session_key, seq_no, payload_b64, reason, gateway_code, expires_at)
        VALUES (?,?,?,?,?,?)
        """,
        (session_key, seq_no, payload_b64, reason, gateway_code, expires),
    )
    row = db.fetch_one(conn, "SELECT * FROM cold_fragments WHERE id=?", (rid,))
    return db.row_to_dict(row) or {}


def store_residual(
    session_key: str,
    seq_no: int,
    payload_b64: str,
    gateway_code: str,
    reason: str,
    ttl_hours: int = 72,
) -> dict[str, Any]:
    with db.transaction() as conn:
        return _insert_residual(conn, session_key, seq_no, payload_b64, gateway_code, reason, ttl_hours)


def list_cold(limit: int = 80) -> list[dict[str, Any]]:
    with db.transaction() as conn:
        rows = db.fetch_all(
            conn,
            """
            SELECT * FROM cold_fragments
            ORDER BY stored_at DESC LIMIT ?
            """,
            (limit,),
        )
        return db.rows_to_dicts(rows)


def purge_expired() -> int:
    with db.transaction() as conn:
        cur = conn.execute("DELETE FROM cold_fragments WHERE expires_at IS NOT NULL AND expires_at < datetime('now')")
        return cur.rowcount


def cold_summary() -> dict[str, Any]:
    with db.transaction() as conn:
        total = db.fetch_one(conn, "SELECT COUNT(*) AS c FROM cold_fragments")
        reasons = db.fetch_all(
            conn,
            "SELECT reason, COUNT(*) AS c FROM cold_fragments GROUP BY reason ORDER BY c DESC",
        )
        quarantined = db.fetch_one(conn, "SELECT COUNT(*) AS c FROM quarantine_drafts WHERE state='quarantined'")
        return {
            "total": int(total["c"]) if total else 0,
            "by_reason": db.rows_to_dicts(reasons),
            "quarantined_drafts": int(quarantined["c"]) if quarantined else 0,
        }


def lookup_session_cold(session_key: str) -> list[dict[str, Any]]:
    with db.transaction() as conn:
        rows = db.fetch_all(
            conn,
            "SELECT * FROM cold_fragments WHERE session_key=? ORDER BY seq_no",
            (session_key,),
        )
        return db.rows_to_dicts(rows)


def quarantine_wrong_gateway_fragment(
    session_key: str,
    seq_no: int,
    total_fragments: int,
    payload_b64: str,
    checksum_hex: str,
    origin_gateway_id: int,
    bound_gateway_id: int | None,
    version_tag: str,
    note: str,
) -> dict[str, Any]:
    """Persist a misbound fragment into the sending gateway's own draft.

    Exactly one observable write path is used: a quarantine_drafts row plus
    a matching cold_fragments row tagged with the quarantine reason. Nothing
    is written into fragment_ingress, the bitmap, reassembly_preview or
    formal_messages.
    """
    with db.transaction() as conn:
        gw = db.fetch_one(conn, "SELECT gateway_code FROM mesh_gateways WHERE id=?", (origin_gateway_id,))
        origin_code = gw["gateway_code"] if gw else "UNKNOWN"
        draft_id = db.execute(
            conn,
            """
            INSERT INTO quarantine_drafts(
                session_key, seq_no, total_fragments, payload_b64, checksum_hex,
                origin_gateway_id, bound_gateway_id, version_tag, state, note
            ) VALUES (?,?,?,?,?,?,?,?, 'quarantined', ?)
            """,
            (
                session_key,
                seq_no,
                total_fragments,
                payload_b64,
                checksum_hex,
                origin_gateway_id,
                bound_gateway_id,
                version_tag,
                note,
            ),
        )
        cold = _insert_residual(conn, session_key, seq_no, payload_b64, origin_code, QUARANTINE_REASON)
        sess = db.fetch_one(conn, "SELECT id FROM burst_sessions WHERE session_key=?", (session_key,))
        if sess:
            db.journal_event(
                conn,
                int(sess["id"]),
                "fragment_quarantined_wrong_gateway",
                {
                    "quarantine_id": draft_id,
                    "cold_id": cold.get("id"),
                    "seq_no": seq_no,
                    "origin_gateway_id": origin_gateway_id,
                    "bound_gateway_id": bound_gateway_id,
                },
            )
        return get_quarantine_draft(draft_id) or {"id": draft_id}


def get_quarantine_draft(draft_id: int) -> dict[str, Any] | None:
    with db.transaction() as conn:
        row = db.fetch_one(
            conn,
            """
            SELECT q.*, og.gateway_code AS origin_gateway_code, og.callsign AS origin_callsign,
                   bg.gateway_code AS bound_gateway_code, bg.callsign AS bound_callsign
            FROM quarantine_drafts q
            JOIN mesh_gateways og ON og.id = q.origin_gateway_id
            LEFT JOIN mesh_gateways bg ON bg.id = q.bound_gateway_id
            WHERE q.id=?
            """,
            (draft_id,),
        )
        return db.row_to_dict(row)


def list_quarantine_drafts(limit: int = 80) -> list[dict[str, Any]]:
    with db.transaction() as conn:
        rows = db.fetch_all(
            conn,
            """
            SELECT q.*, og.gateway_code AS origin_gateway_code, og.callsign AS origin_callsign,
                   bg.gateway_code AS bound_gateway_code, bg.callsign AS bound_callsign
            FROM quarantine_drafts q
            JOIN mesh_gateways og ON og.id = q.origin_gateway_id
            LEFT JOIN mesh_gateways bg ON bg.id = q.bound_gateway_id
            ORDER BY q.stored_at DESC LIMIT ?
            """,
            (limit,),
        )
        return db.rows_to_dicts(rows)


def count_quarantined_for_session(conn, session_key: str) -> int:
    row = db.fetch_one(
        conn,
        "SELECT COUNT(*) AS c FROM quarantine_drafts WHERE session_key=? AND state='quarantined'",
        (session_key,),
    )
    return int(row["c"]) if row else 0
