import base64
import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric import ed25519, rsa

import rwa_audit.licensing as licensing
from helpers import findings_workspace

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture()
def issuer(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    return importlib.import_module("issue_licence")


@pytest.fixture()
def signing_key(monkeypatch):
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    public = key.public_key()
    monkeypatch.setattr(
        licensing, "PUBLIC_KEY_B64",
        base64.b64encode(public.public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)).decode(),
    )
    return pem, public


def test_installer_issuer_preserves_unicode_normalization_and_year_binding(issuer, signing_key):
    pem, public = signing_key
    key = issuer.issue_for_installer(pem, "  Stra\u00dfe  Society ", "2026/2027")
    assert licensing.verify_licence(key, "STRASSE society", "FY 2026-27", public)[0]
    assert not licensing.verify_licence(key, "Different society", "FY 2026-27", public)[0]
    assert not licensing.verify_licence(key, "STRASSE society", "FY 2027-28", public)[0]


def test_installer_issuer_rejects_wrong_key_despite_development_override(issuer, monkeypatch):
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    monkeypatch.setenv("RWA_LICENCE_PUBLIC_KEY_B64", base64.b64encode(
        key.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw),
    ).decode())
    with pytest.raises(ValueError, match="does not match.*installer"):
        issuer.issue_for_installer(pem, "Synthetic society", "FY 2026-27")


@pytest.mark.parametrize("society,fy", [
    ("   ", "FY 2026-27"),
    ("Society", "FY 2026-28"),
    ("Society", "2026"),
    ("Society", "FY 9999-10000"),
])
def test_installer_issuer_rejects_invalid_identity_before_signing(issuer, society, fy):
    with pytest.raises(ValueError, match="society|financial year"):
        issuer.issue_for_installer(b"not a key", society, fy)


@pytest.mark.parametrize("kind", ["malformed", "encrypted", "rsa"])
def test_installer_issuer_reports_unusable_private_key(issuer, kind):
    if kind == "malformed":
        pem = b"synthetic-invalid-key-material"
    else:
        key = rsa.generate_private_key(65537, 2048) if kind == "rsa" else ed25519.Ed25519PrivateKey.generate()
        encryption = ser.BestAvailableEncryption(b"synthetic-password") if kind == "encrypted" else ser.NoEncryption()
        pem = key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, encryption)
    with pytest.raises(ValueError, match="unencrypted Ed25519 PEM"):
        issuer.issue_for_installer(pem, "Synthetic society", "FY 2026-27")


def test_cli_missing_key_returns_actionable_error_without_traceback(tmp_path):
    result = subprocess.run([
        sys.executable, str(REPO / "scripts" / "issue_licence.py"),
        "--society", "Synthetic society", "--fy", "FY 2026-27",
        "--key-file", str(tmp_path / "missing.pem"),
    ], capture_output=True, text=True)
    assert result.returncode == 2
    assert "Cannot read" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


def test_cli_repository_key_is_rejected_before_reading():
    result = subprocess.run([
        sys.executable, str(REPO / "scripts" / "issue_licence.py"),
        "--society", "Synthetic society", "--fy", "FY 2026-27",
        "--key-file", str(REPO / "synthetic-key-does-not-exist.pem"),
    ], capture_output=True, text=True)
    assert result.returncode == 2
    assert "inside the repository" in result.stderr
    assert result.stdout == ""


def test_cli_mismatched_key_never_prints_success_or_private_material(tmp_path):
    key = ed25519.Ed25519PrivateKey.generate()
    pem = key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    path = tmp_path / "synthetic.pem"
    path.write_bytes(pem)
    result = subprocess.run([
        sys.executable, str(REPO / "scripts" / "issue_licence.py"),
        "--society", "Synthetic society", "--fy", "FY 2026-27",
        "--key-file", str(path),
    ], capture_output=True, text=True)
    assert result.returncode == 2
    assert "does not match" in result.stderr
    assert result.stdout == ""
    assert pem.decode() not in result.stderr


def test_owner_issued_key_activates_existing_workspace_without_reimport(issuer, signing_key, tmp_path):
    pem, _ = signing_key
    client, society_id = findings_workspace(tmp_path, [
        "2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Synthetic vendor,,",
    ])
    existing = client.get("/workspaces").json()
    before = client.post(f"/workspaces/{society_id}/export", json={"months": ["2026-04"]}).json()
    assert before["licensed"] is False
    key = issuer.issue_for_installer(pem, "Sanvi", "FY 2026-27")
    applied = client.post(f"/workspaces/{society_id}/licence", json={"key": key})
    assert applied.status_code == 200
    assert client.get("/workspaces").json() == existing
    after = client.post(f"/workspaces/{society_id}/export", json={"months": ["2026-04"]}).json()
    assert after["licensed"] is True
    assert "DRAFT" not in after["report_markdown"]
    assert before["excel_path"] == after["excel_path"]


def test_cli_valid_key_roundtrips_in_a_separate_process(signing_key, tmp_path):
    pem, public = signing_key
    path = tmp_path / "synthetic.pem"
    path.write_bytes(pem)
    result = subprocess.run([
        sys.executable, "-c",
        "import os, sys, runpy\n"
        "import rwa_audit.licensing as licensing\n"
        "licensing.PUBLIC_KEY_B64 = os.environ['TEST_ISSUER_PUBLIC_KEY']\n"
        "sys.argv = sys.argv[1:]\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')",
        str(REPO / "scripts" / "issue_licence.py"),
        "--society", "Synthetic society", "--fy", "2026/27", "--key-file", str(path),
    ], capture_output=True, text=True, env={
        **os.environ, "PYTHONPATH": str(REPO / "backend"),
        "TEST_ISSUER_PUBLIC_KEY": licensing.PUBLIC_KEY_B64,
    })
    assert result.returncode == 0
    assert licensing.verify_licence(result.stdout.strip(), "Synthetic society", "FY 2026-27", public)[0]
    assert result.stderr == ""
    assert pem.decode() not in result.stdout


def test_cli_writes_private_output_without_logging_key(issuer, signing_key, tmp_path, monkeypatch, capsys):
    pem, public = signing_key
    private = tmp_path / "original.pem"
    private.write_bytes(pem)
    output = tmp_path / "issued" / "licence.txt"
    monkeypatch.setattr(sys, "argv", [
        "issue_licence.py", "--society", "Synthetic society", "--fy", "FY 2026-27",
        "--key-file", str(private), "--output-file", str(output),
    ])
    assert issuer.main() == 0
    key = output.read_text().strip()
    assert licensing.verify_licence(key, "Synthetic society", "FY 2026-27", public)[0]
    if os.name != "nt":
        assert output.stat().st_mode & 0o777 == 0o600
    captured = capsys.readouterr()
    assert key not in captured.out + captured.err
    assert pem.decode() not in captured.out + captured.err
    assert private.read_bytes() == pem


@pytest.mark.parametrize("destination", ["existing", "repository"])
def test_cli_never_overwrites_output_or_writes_it_into_repository(
    issuer, signing_key, tmp_path, monkeypatch, capsys, destination,
):
    pem, _ = signing_key
    private = tmp_path / "original.pem"
    private.write_bytes(pem)
    fake_repo = tmp_path / "repo"
    monkeypatch.setattr(issuer, "REPO", fake_repo)
    output = tmp_path / "existing.txt" if destination == "existing" else fake_repo / "licence.txt"
    if destination == "existing":
        output.write_text("keep this original")
    monkeypatch.setattr(sys, "argv", [
        "issue_licence.py", "--society", "Synthetic society", "--fy", "FY 2026-27",
        "--key-file", str(private), "--output-file", str(output),
    ])
    assert issuer.main() == 2
    if destination == "existing":
        assert output.read_text() == "keep this original"
        assert "Cannot save" in capsys.readouterr().err
    else:
        assert not output.exists()
        assert "inside the repository" in capsys.readouterr().err


@pytest.fixture()
def workflow_step(monkeypatch, issuer):
    workflow = yaml.safe_load((REPO / ".github/workflows/issue-licence.yml").read_text())
    step = next(step for step in workflow["jobs"]["issue"]["steps"] if "run" in step)
    monkeypatch.chdir(REPO)
    monkeypatch.setattr(sys, "argv", [])
    monkeypatch.delenv("RWA_LICENCE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.delenv("RWA_LICENCE_OUTPUT_DIR", raising=False)
    for name, value in {
        "OWNER_REPOSITORY_PRIVATE": "true", "GITHUB_ACTOR": "synthetic-owner",
        "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REPOSITORY_OWNER": "synthetic-owner", "GITHUB_REF": "refs/heads/main",
        "OWNER_DEFAULT_BRANCH": "main", "GITHUB_RUN_ID": "4242", "GITHUB_RUN_ATTEMPT": "1",
        "ISSUE_SOCIETY": "Synthetic society", "ISSUE_FY": "FY 2026-27",
    }.items():
        monkeypatch.setenv(name, value)
    return compile(step["run"], "issue-licence.yml", "exec")


@pytest.mark.parametrize("name,value", [
    ("OWNER_REPOSITORY_PRIVATE", "false"),
    ("GITHUB_ACTOR", "another-user"),
    ("GITHUB_REF", "refs/heads/unreviewed-branch"),
    ("GITHUB_EVENT_NAME", "push"),
])
def test_workflow_rejects_public_repo_nonowner_and_unreviewed_ref(workflow_step, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(SystemExit, match="private owner repository"):
        exec(workflow_step, {})


@pytest.mark.parametrize("society", ["Synthetic society", "--help"])
def test_workflow_treats_identity_as_data_and_creates_local_licence(
    workflow_step, signing_key, tmp_path, monkeypatch, capsys, society,
):
    pem, public = signing_key
    private = tmp_path / "original.pem"
    private.write_bytes(pem)
    directory = tmp_path / "owner-only"
    monkeypatch.setenv("RWA_LICENCE_PRIVATE_KEY_FILE", str(private))
    monkeypatch.setenv("RWA_LICENCE_OUTPUT_DIR", str(directory))
    monkeypatch.setenv("ISSUE_SOCIETY", society)
    with pytest.raises(SystemExit) as result:
        exec(workflow_step, {})
    assert result.value.code == 0
    key = (directory / "4242-1.txt").read_text().strip()
    assert licensing.verify_licence(key, society, "FY 2026-27", public)[0]
    captured = capsys.readouterr()
    assert key not in captured.out + captured.err
    assert pem.decode() not in captured.out + captured.err
    assert private.read_bytes() == pem


@pytest.mark.parametrize("society", [
    os.environ.get("LICENCE_VALIDATION_SOCIETY") or "Sowaprnika Sanvi Phase1 Owners Association",
])
def test_requested_society_roundtrips_with_synthetic_signer(issuer, signing_key, society):
    pem, public = signing_key
    fy = os.environ.get("LICENCE_VALIDATION_FY") or "FY 2026-27"
    key = issuer.issue_for_installer(pem, society, fy)
    assert licensing.verify_licence(key, society, fy, public) == (True, "Licensed")
    assert not licensing.verify_licence(key, "Different synthetic society", fy, public)[0]
