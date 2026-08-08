from __future__ import annotations

from endnote_style_factory.workspace import WorkspaceManager


def test_workspace_registry_only_resolves_registered_files(tmp_path):
    manager = WorkspaceManager(tmp_path)
    path = tmp_path / "inside.txt"
    path.write_text("value", encoding="utf-8")
    item = manager.register(path)
    assert manager.resolve(item.token).path == path.resolve()
    assert manager.resolve("../../etc/passwd") is None


def test_workspace_sanitizes_upload_names(tmp_path):
    manager = WorkspaceManager(tmp_path)
    item = manager.store_upload("../../unsafe name.txt", b"x")
    assert item.download_name == "unsafe-name.txt"
    assert item.path.read_bytes() == b"x"
