"""scripts/updates.py decides what installed apps trust and download."""

import base64
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "updates.py"
if not SCRIPT.is_file():
    pytest.skip("Not in the repository", allow_module_level=True)
spec = importlib.util.spec_from_file_location("updates", SCRIPT)
assert spec is not None
assert spec.loader is not None
updates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updates)

INSTALLERS = ("Tutor.app.tar.gz", "Tutor_1.2.3_amd64.deb", "Tutor_1.2.3_x64-setup.exe")


def minisign(key: bytes, size: int) -> str:
    line = base64.b64encode(b"Ed" + key + bytes(size)).decode()
    return base64.b64encode(f"untrusted comment: test\n{line}\n".encode()).decode()


PUBLIC = minisign(b"8bytekey", 32)


@pytest.fixture
def release(tmp_path: Path) -> Path:
    for name in INSTALLERS:
        (tmp_path / name).touch()
        (tmp_path / f"{name}.sig").write_text(minisign(b"8bytekey", 64))
    return tmp_path


def test_a_release_build_reads_the_newest_release_over_https() -> None:
    updater = updates.config(PUBLIC, test=False)["plugins"]["updater"]
    assert updater["pubkey"] == PUBLIC
    (endpoint,) = updater["endpoints"]
    assert endpoint.startswith("https://")
    assert endpoint.endswith("/latest/download/latest.json")
    assert "dangerousInsecureTransportProtocol" not in updater


def test_a_wrong_key_is_noticed_before_building() -> None:
    with pytest.raises(SystemExit, match="public key"):
        updates.config("not a key", test=False)


def test_the_manifest_covers_every_system(release: Path) -> None:
    key = release / "key.pub"
    key.write_text(PUBLIC + "\n")
    assert updates.main(["manifest", "v1.2.3", str(release), str(key)]) == 0
    manifest = json.loads((release / "latest.json").read_text())
    assert manifest["version"] == "1.2.3"
    assert set(manifest["platforms"]) == {"darwin-aarch64", "linux-x86_64", "windows-x86_64"}
    windows = manifest["platforms"]["windows-x86_64"]
    assert windows["url"].endswith("/releases/download/v1.2.3/Tutor_1.2.3_x64-setup.exe")


def test_a_release_that_apps_would_reject_is_not_made(release: Path) -> None:
    signature = release / f"{INSTALLERS[0]}.sig"
    signature.write_text(minisign(b"otherkey", 64))
    with pytest.raises(SystemExit, match="different key"):
        updates.manifest("v1.2.3", release, PUBLIC)
    signature.unlink()
    with pytest.raises(SystemExit, match="isn't signed"):
        updates.manifest("v1.2.3", release, PUBLIC)
    (release / INSTALLERS[0]).unlink()
    with pytest.raises(SystemExit, match="found 0"):
        updates.manifest("v1.2.3", release, PUBLIC)
