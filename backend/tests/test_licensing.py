import base64
from pathlib import Path

import openpyxl
import pytest
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import rwa_audit.licensing as licensing
from helpers import findings_workspace
from rwa_audit.licensing import issue_licence, normalize_society, verify_licence

FY = "FY 2026-27"


@pytest.fixture()
def keypair():
    priv = Ed25519PrivateKey.generate()
    pem = priv.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    return pem, priv.public_key()


def test_roundtrip_valid(keypair):
    pem, pub = keypair
    key = issue_licence(pem, "Sanvi Apartments", FY)
    assert verify_licence(key, "Sanvi Apartments", FY, pub) == (True, "Licensed")


def test_tampered_payload_rejected(keypair):
    pem, pub = keypair
    payload, sig = issue_licence(pem, "Sanvi Apartments", FY).split(".")
    forged = base64.urlsafe_b64encode(b'{"fy":"FY 2026-27","society":"other","v":1}').decode().rstrip("=")
    ok, reason = verify_licence(f"{forged}.{sig}", "other", FY, pub)
    assert not ok and "signature" in reason.lower()


def test_wrong_society_or_fy_rejected_with_clear_reason(keypair):
    pem, pub = keypair
    key = issue_licence(pem, "Sanvi Apartments", FY)
    for name, fy in (("Another Society", FY), ("Sanvi Apartments", "FY 2027-28")):
        ok, reason = verify_licence(key, name, fy, pub)
        assert not ok and "different society name or financial year" in reason


def test_whitespace_and_newlines_in_key_tolerated(keypair):
    pem, pub = keypair
    key = issue_licence(pem, "Sanvi Apartments", FY)
    messy = "  " + key[:20] + "\n" + key[20:40] + " \r\n" + key[40:] + "\n"
    assert verify_licence(messy, "Sanvi Apartments", FY, pub)[0]


@pytest.mark.parametrize("junk", ["", "   ", "garbage", "a.b", "!!!.???", "." , "x" * 500])
def test_garbage_key_returns_false_without_raising(keypair, junk):
    _, pub = keypair
    ok, reason = verify_licence(junk, "Sanvi Apartments", FY, pub)
    assert ok is False and reason


def test_society_name_case_and_spacing_insensitive(keypair):
    pem, pub = keypair
    key = issue_licence(pem, "  Sanvi   Apartments ", FY)
    assert normalize_society("SANVI apartments") == "sanvi apartments"
    assert verify_licence(key, "sanvi APARTMENTS", FY, pub)[0]


# ---- API: free path stays free, pack is DRAFT until licensed -------------------
def _client(tmp_path):
    return findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])


def test_export_is_draft_without_licence(tmp_path: Path):
    client, soc_id = _client(tmp_path)
    assert client.get(f"/workspaces/{soc_id}/licence").json()["licensed"] is False
    body = client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]}).json()
    assert body["licensed"] is False
    assert body["report_markdown"].lstrip().startswith("> DRAFT — UNLICENSED COPY")
    ws = openpyxl.load_workbook(body["excel_path"])["Sign-off"]
    assert "DRAFT — UNLICENSED COPY" in str(ws["A1"].value)


def test_export_is_clean_with_valid_licence(tmp_path: Path, keypair, monkeypatch):
    pem, pub = keypair
    raw = pub.public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
    monkeypatch.setattr(licensing, "PUBLIC_KEY_B64", base64.b64encode(raw).decode())
    client, soc_id = _client(tmp_path)
    key = issue_licence(pem, "Sanvi", FY)
    assert client.post(f"/workspaces/{soc_id}/licence", json={"key": key}).status_code == 200
    assert client.get(f"/workspaces/{soc_id}/licence").json() == {"licensed": True, "reason": "Licensed"}
    body = client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]}).json()
    assert body["licensed"] is True
    assert "DRAFT" not in body["report_markdown"]
    assert "DRAFT" not in str(openpyxl.load_workbook(body["excel_path"])["Sign-off"]["A1"].value)


def test_post_licence_rejects_bad_key_400(tmp_path: Path):
    client, soc_id = _client(tmp_path)
    res = client.post(f"/workspaces/{soc_id}/licence", json={"key": "nonsense"})
    assert res.status_code == 400 and res.json()["detail"]
    assert client.get(f"/workspaces/{soc_id}/licence").json()["licensed"] is False


def test_env_public_key_override_works_unfrozen_and_ignored_when_frozen(keypair, monkeypatch):
    import sys

    pem, pub = keypair
    raw_b64 = base64.b64encode(pub.public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)).decode()
    key = issue_licence(pem, "Sanvi", FY)
    monkeypatch.setenv("RWA_LICENCE_PUBLIC_KEY_B64", raw_b64)

    assert verify_licence(key, "Sanvi", FY) == (True, "Licensed")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    ok, reason = verify_licence(key, "Sanvi", FY)
    assert ok is False and "signature" in reason.lower()

