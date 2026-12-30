"""Validate private release boundaries and generated versions."""

import json

import pytest

from ehx_worker import ENGINE_VERSION
from tools.check_app_manifest import verify_manifest
from tools.check_packages import verify_archive
from tools.package_dev import APP_SLUG, archive, release_plan


def test_release_layouts_share_core_and_ship_without_operational_credentials():
    files, metadata = release_plan()
    native = next(entries for name, entries in files.items() if name.endswith("-ha-integration.zip"))
    app = next(entries for name, entries in files.items() if name.endswith("-haos-app.zip"))
    remote = next(entries for name, entries in files.items() if name.endswith("-lan-source.zip"))
    marketplace = next(entries for name, entries in files.items() if name.endswith("-marketplace-layout.zip"))
    config = json.loads(app[f"{APP_SLUG}/config.json"])
    verify_manifest(config)
    assert config["version"] == metadata["components"]["engine"] == ENGINE_VERSION
    assert config["slug"] == APP_SLUG
    assert not config["options"]["enable_private_tls"]
    assert not metadata["publication_authorized"]
    assert set(marketplace) == {*native, "README.md", "hacs.json"}
    assert all(not name.endswith((".pem", ".key", ".token")) for entries in files.values() for name in entries)
    core = "custom_components/effihavex_ai/ehx_core/"
    assert any(name.startswith(core) for name in native)
    for name in native:
        if name.startswith(core):
            assert native[name] == app[f"{APP_SLUG}/{name}"] == remote[name]
        else:
            assert f"{APP_SLUG}/{name}" not in app
            assert name not in remote


def test_archive_rejects_missing_extra_and_stale_entries_before_extraction(tmp_path):
    path = tmp_path / "release.zip"
    destination = tmp_path / "extract"
    entries = {"pkg/a.py": b"a", "pkg/b.py": b"b"}
    for bad in ({"pkg/a.py": b"a"}, {**entries, "../escape": b"x"}, {**entries, "pkg/a.py": b"x"}):
        archive(path, bad)
        with pytest.raises(ValueError):
            verify_archive(path, destination, entries)
        assert not destination.exists()
    archive(path, entries)
    assert verify_archive(path, destination, entries) == 2
    assert (destination / "pkg/a.py").read_bytes() == b"a"


def test_app_container_hardening_and_arch_support():
    files, _ = release_plan()
    app = next(entries for name, entries in files.items() if name.endswith("-haos-app.zip"))
    config = json.loads(app[f"{APP_SLUG}/config.json"])
    assert "amd64" in config["arch"] and "aarch64" in config["arch"]
    assert config["options"]["enable_private_tls"] is False
    dockerfile = app[f"{APP_SLUG}/Dockerfile"].decode("utf-8")
    assert "USER 65532:65532" in dockerfile
    assert "INSTALL_OPTIMIZER" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    run_py = app[f"{APP_SLUG}/run.py"].decode("utf-8")
    assert "PATH" in run_py and "EHX_WORKER_TOKEN_FILE" in run_py
