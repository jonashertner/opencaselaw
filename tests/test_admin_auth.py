"""Admin/dev token checks and Stripe webhook signature parsing (2026-11-30)."""
import hashlib
import hmac
import time
from types import SimpleNamespace

import mcp_server
import stripe_billing


def _req(headers=None, cookies=None, query=None):
    return SimpleNamespace(
        headers={k.lower(): v for k, v in (headers or {}).items()},
        cookies=cookies or {},
        query_params=query or {},
    )


def test_token_matches_requires_both_nonempty():
    assert mcp_server._token_matches("abc", "abc")
    assert not mcp_server._token_matches("abc", "abd")
    assert not mcp_server._token_matches("", "")
    assert not mcp_server._token_matches("", "abc")
    assert not mcp_server._token_matches("abc", "")
    assert not mcp_server._token_matches("abc", None)


def test_dev_request_authorized_sources():
    ok = mcp_server._dev_request_authorized
    assert ok(_req(headers={"X-Dev-Token": "s3cret"}), "s3cret")
    assert ok(_req(headers={"Authorization": "Bearer s3cret"}), "s3cret")
    assert ok(_req(cookies={"ocl_dev": "s3cret"}), "s3cret")
    assert ok(_req(query={"token": "s3cret"}), "s3cret")
    assert not ok(_req(query={"token": "s3cret"}), "s3cret", allow_query=False)
    assert not ok(_req(headers={"X-Dev-Token": "wrong"}), "s3cret")
    # An unset server token never authorizes, even against an empty header.
    assert not ok(_req(headers={"X-Dev-Token": ""}), "")


def _sign(secret, ts, payload):
    return hmac.new(secret.encode(), f"{ts}.".encode() + payload,
                    hashlib.sha256).hexdigest()


def test_stripe_signature_accepts_any_v1_during_rotation(monkeypatch):
    monkeypatch.setattr(stripe_billing, "STRIPE_WEBHOOK_SECRET", "whsec_new")
    payload = b'{"id":"evt_1"}'
    ts = str(int(time.time()))
    good = _sign("whsec_new", ts, payload)
    other = _sign("whsec_old", ts, payload)
    verify = stripe_billing._verify_stripe_signature
    # Matching signature first, then another one: the old dict parse kept
    # only the last v1 and rejected this.
    assert verify(payload, f"t={ts},v1={good},v1={other}")
    assert verify(payload, f"t={ts},v1={other},v1={good}")
    assert not verify(payload, f"t={ts},v1={other}")
    assert not verify(payload, f"t={ts}")
    stale = str(int(time.time()) - 3600)
    assert not verify(payload, f"t={stale},v1={_sign('whsec_new', stale, payload)}")
