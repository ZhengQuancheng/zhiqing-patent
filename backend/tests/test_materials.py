import io
import socket
import stat
import zipfile
from pathlib import Path

import pytest

from app.config import Settings
from app.materials import _safe_extract_zip, read_material, validate_public_git_url


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return payload.getvalue()


def test_safe_zip_extracts_sources_and_ignores_dependency_trees(tmp_path: Path) -> None:
    destination = tmp_path / "source"
    payload = _zip_bytes(
        {
            "project/README.md": "专利方案".encode(),
            "project/src/main.py": b"print('ok')",
            "project/node_modules/pkg/index.js": b"ignored",
            "project/.git/config": b"ignored",
        }
    )

    _safe_extract_zip(payload, destination)

    assert (destination / "project/README.md").read_text() == "专利方案"
    assert (destination / "project/src/main.py").is_file()
    assert not (destination / "project/node_modules").exists()
    assert not (destination / "project/.git").exists()


@pytest.mark.parametrize(
    "name", ["../escape.txt", "folder/../../escape.txt", "/absolute.txt", "C:/absolute.txt"]
)
def test_safe_zip_rejects_path_traversal(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="非法路径"):
        _safe_extract_zip(_zip_bytes({name: b"escape"}), tmp_path / "source")


def test_safe_zip_rejects_symlinks(tmp_path: Path) -> None:
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        info = zipfile.ZipInfo("link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(info, "target")

    with pytest.raises(ValueError, match="符号链接"):
        _safe_extract_zip(payload.getvalue(), tmp_path / "source")


def test_material_reader_cannot_escape_project(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("PATENT_DATA_DIR", str(tmp_path / "data"))
    with pytest.raises(ValueError, match="越界"):
        read_material("00000000-0000-0000-0000-000000000001", "../../secret.txt")


def _resolve_to(monkeypatch, address: str) -> None:
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda _host, port: [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port))],
    )


def test_git_url_accepts_github_behind_proxy_fake_ip_dns(monkeypatch) -> None:
    _resolve_to(monkeypatch, "198.18.0.179")

    assert (
        validate_public_git_url("https://github.com/octocat/Hello-World.git")
        == "https://github.com/octocat/Hello-World.git"
    )


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.8", "192.168.1.2", "169.254.1.1"])
def test_git_url_still_rejects_private_networks(monkeypatch, address: str) -> None:
    _resolve_to(monkeypatch, address)

    with pytest.raises(ValueError, match="本机或内网"):
        validate_public_git_url("https://github.com/octocat/Hello-World.git")


def test_git_url_rejects_unknown_host_behind_fake_ip_dns(monkeypatch) -> None:
    _resolve_to(monkeypatch, "198.18.0.88")

    with pytest.raises(ValueError, match="Fake-IP"):
        validate_public_git_url("https://git.example.test/team/repo.git")


def test_git_url_accepts_explicit_fake_ip_host(monkeypatch) -> None:
    _resolve_to(monkeypatch, "198.18.0.88")
    monkeypatch.setattr(
        "app.materials.get_settings",
        lambda: Settings(git_fake_ip_hosts="git.example.test"),
    )

    assert (
        validate_public_git_url("https://git.example.test/team/repo.git")
        == "https://git.example.test/team/repo.git"
    )
