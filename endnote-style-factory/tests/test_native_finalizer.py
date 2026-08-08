from __future__ import annotations

from endnote_style_factory.ens.finalize import (
    _find_windows_executable,
    _mac_application,
    finalize_with_endnote,
)


def test_explicit_windows_executable_must_be_endnote(tmp_path):
    endnote = tmp_path / "EndNote 2025.exe"
    other = tmp_path / "notepad.exe"
    endnote.write_bytes(b"")
    other.write_bytes(b"")
    assert _find_windows_executable(str(endnote)) == endnote.resolve()
    assert _find_windows_executable(str(other)) is None


def test_explicit_macos_application_must_be_endnote(tmp_path):
    endnote = tmp_path / "EndNote 2025.app"
    other = tmp_path / "Other.app"
    endnote.mkdir()
    other.mkdir()
    assert _mac_application(str(endnote)) == str(endnote.resolve())
    assert _mac_application(str(other)) is None
    assert _mac_application("EndNote 21") == "EndNote 21"
    assert _mac_application("TextEdit") is None


def test_environment_variable_cannot_bypass_native_verification(tmp_path, monkeypatch):
    style = tmp_path / "draft.ens"
    style.write_bytes(b"not relevant to platform gate")
    monkeypatch.setenv("ENSF_NATIVE_FINALIZER", "mock-success")
    monkeypatch.setattr("endnote_style_factory.ens.finalize.platform.system", lambda: "Linux")
    result = finalize_with_endnote(style)
    assert result.attempted is True
    assert result.verified is False
    assert result.application is None


def test_window_title_matching_is_exact_to_requested_style():
    from endnote_style_factory.ens.finalize import _window_title_matches

    aliases = ["Journal-Style.draft", "Journal Style"]
    assert _window_title_matches("Journal Style - EndNote Style Editor", aliases)
    assert not _window_title_matches("My EndNote Library", aliases)
