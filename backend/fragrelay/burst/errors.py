"""Domain errors raised by the burst ingest mainline."""

from __future__ import annotations


class GatewayBindError(ValueError):
    """Raised when a fragment's gateway does not match the session binding.

    The fragment must never be written into the bound session's ingress,
    bitmap, preview or formal message. It is quarantined in the sending
    gateway's own cold-store isolation draft instead.
    """

    def __init__(
        self,
        session_key: str,
        bound_gateway_id: int | None,
        origin_gateway_id: int,
        bound_gateway_code: str,
        fragment_gateway_code: str,
    ):
        self.session_key = session_key
        self.bound_gateway_id = bound_gateway_id
        self.origin_gateway_id = origin_gateway_id
        self.bound_gateway_code = bound_gateway_code
        self.fragment_gateway_code = fragment_gateway_code
        super().__init__(
            f"会话 {session_key} 已绑定网关 {bound_gateway_code}，"
            f"网关 {fragment_gateway_code} 的分片禁止拼入他源报文"
        )
