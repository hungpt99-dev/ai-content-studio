from __future__ import annotations

import time

from app.services.n8n_runs import sign_callback, verify_callback


def test_callback_signature_roundtrip_and_replay_window():
    secret = "test-callback-secret"
    ts = str(int(time.time()))
    body = b'{"event":"run.started","run_id":"abc"}'
    sig = sign_callback(secret, ts, body)
    assert verify_callback(secret, ts, sig, body)
    assert not verify_callback(secret, str(int(time.time()) - 301), sig, body)
    assert not verify_callback(secret, ts, "sha256=deadbeef", body)
    assert not verify_callback("", ts, sig, body)


def test_callback_signature_covers_timestamp_and_body():
    secret = "test-callback-secret"
    ts = str(int(time.time()))
    body = b'{"event":"run.completed"}'
    sig = sign_callback(secret, ts, body)
    assert not verify_callback(secret, ts, sig, body + b" ")
    assert not verify_callback(secret, str(int(ts) + 1), sig, body)
