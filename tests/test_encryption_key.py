"""Encryption key generation and compatibility tests."""
from __future__ import annotations

import base64
import subprocess
from pathlib import Path

import pytest

from app import security

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "deploy" / "scripts" / "generate-secrets.sh"


def _parse_kv(text: str) -> dict[str, str]:
    values = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value.strip()
    return values


def test_generate_secrets_emits_base64_32_byte_encryption_key():
    result = subprocess.run(["bash", str(SCRIPT), "--stdout"], capture_output=True, text=True, check=True)
    values = _parse_kv(result.stdout)
    raw = base64.b64decode(values["STUDIO_ENCRYPTION_KEY"], validate=True)
    assert len(raw) == 32
    assert values["N8N_WEBHOOK_SECRET"] and values["N8N_CALLBACK_SECRET"]
    assert "STUDIO_ENCRYPTION_KEY=" in result.stdout
    # secrets must not be printed to stderr/log lines
    assert result.stderr.strip() == ""


def test_generate_secrets_reuse_preserves_existing_encryption_key(tmp_path: Path):
    path = tmp_path / "secrets.env"
    existing_key = "ab" * 32  # legacy hex key that already encrypts stored data
    path.write_text(
        "\n".join([
            f"STUDIO_SECRET_KEY={'cd' * 32}",
            f"STUDIO_ENCRYPTION_KEY={existing_key}",
            f"STUDIO_ADMIN_PASSWORD={'aa' * 24}",
            f"STUDIO_MANAGER_PASSWORD={'bb' * 24}",
            f"POSTGRES_PASSWORD={'cc' * 24}",
            f"N8N_ENCRYPTION_KEY={'dd' * 32}",
            f"RENDERER_TOKEN={'ee' * 32}",
        ]) + "\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["bash", str(SCRIPT), "--output", str(path), "--reuse"],
        capture_output=True, text=True, check=True,
    )
    values = _parse_kv(path.read_text(encoding="utf-8"))
    assert values["STUDIO_ENCRYPTION_KEY"] == existing_key
    assert values["N8N_WEBHOOK_SECRET"] and values["N8N_CALLBACK_SECRET"]
    assert "STUDIO_ENCRYPTION_KEY=" not in result.stdout + result.stderr


def test_encryption_accepts_base64_and_legacy_hex_keys(monkeypatch):
    monkeypatch.setattr(security, "ENCRYPTION_KEY", base64.b64encode(b"k" * 32).decode())
    envelope = security.encrypt_secret("secret-value")
    assert security.decrypt_secret(envelope) == "secret-value"

    monkeypatch.setattr(security, "ENCRYPTION_KEY", "ab" * 32)
    envelope = security.encrypt_secret("legacy-value")
    assert security.decrypt_secret(envelope) == "legacy-value"


def test_encryption_rejects_invalid_key(monkeypatch):
    monkeypatch.setattr(security, "ENCRYPTION_KEY", "not-a-valid-key")
    with pytest.raises(RuntimeError):
        security.encrypt_secret("x")
