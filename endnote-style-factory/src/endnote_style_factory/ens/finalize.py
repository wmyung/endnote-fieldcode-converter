from __future__ import annotations

import hashlib
import os
import platform
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil


@dataclass(frozen=True)
class NativeVerification:
    attempted: bool
    opened: bool
    resaved: bool
    platform: str
    application: str | None
    message: str
    details: dict

    @property
    def verified(self) -> bool:
        return self.opened and self.resaved

    def to_dict(self) -> dict:
        value = asdict(self)
        value["verified"] = self.verified
        return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _process_names() -> list[str]:
    names: list[str] = []
    for process in psutil.process_iter(["name"]):
        try:
            name = process.info.get("name")
            if name:
                names.append(name)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return names


def _wait_for_endnote(timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any("endnote" in name.casefold() for name in _process_names()):
            return True
        time.sleep(0.4)
    return False




def _draft_window_aliases(path: Path) -> list[str]:
    aliases = [path.stem]
    try:
        from .style import EnsStyleDocument

        title = EnsStyleDocument.from_file(path).title().strip()
        if title:
            aliases.append(title)
    except Exception:
        # Native finalization will still be followed by a full structural parse in the compiler.
        pass
    unique: list[str] = []
    seen: set[str] = set()
    for value in aliases:
        normalized = value.casefold().strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            unique.append(value)
    return unique


def _window_title_matches(title: str, aliases: list[str]) -> bool:
    lowered = title.casefold()
    return any(alias.casefold() in lowered for alias in aliases if alias.strip())


def _wait_for_mtime_change(path: Path, before: int, timeout: float = 12.0) -> tuple[bool, int]:
    deadline = time.monotonic() + timeout
    after = path.stat().st_mtime_ns
    while time.monotonic() < deadline:
        after = path.stat().st_mtime_ns
        if after > before:
            return True, after
        time.sleep(0.35)
    return False, after


def _mac_application(explicit: str | None) -> str | None:
    if explicit:
        candidate = Path(explicit).expanduser()
        if candidate.exists():
            if candidate.suffix.casefold() == ".app" and "endnote" in candidate.name.casefold():
                return str(candidate.resolve())
            return None
        # `open -a` also accepts an installed application display name. Do not allow
        # arbitrary applications through the native-finalization parameter.
        if not any(separator in explicit for separator in ("/", "\\")) and "endnote" in explicit.casefold():
            return explicit
        return None
    for name in ("EndNote 2025", "EndNote 21", "EndNote 20", "EndNote"):
        result = subprocess.run(
            ["mdfind", f"kMDItemKind == Application && kMDItemDisplayName == '{name}'"],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.stdout.strip():
            return name
    return None


def _finalize_macos(path: Path, application: str | None, timeout: float) -> NativeVerification:
    app = _mac_application(application)
    if not app:
        return NativeVerification(True, False, False, "macOS", None, "EndNote application was not found", {})
    before = path.stat().st_mtime_ns
    sha_before = _sha256(path)
    result = subprocess.run(["open", "-a", app, str(path)], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return NativeVerification(
            True,
            False,
            False,
            "macOS",
            app,
            "EndNote could not open the draft style",
            {"stderr": result.stderr.strip()},
        )
    opened = _wait_for_endnote(timeout)
    if not opened:
        return NativeVerification(True, False, False, "macOS", app, "EndNote did not start", {})

    # `open -a ... file` should bring the style editor to the front. Before sending Save,
    # require the foreground EndNote window title to match the draft filename or embedded style title.
    aliases = _draft_window_aliases(path)
    alias_one = aliases[0] if aliases else path.stem
    alias_two = aliases[1] if len(aliases) > 1 else alias_one
    script = r'''
    on run argv
      set aliasOne to item 1 of argv
      set aliasTwo to item 2 of argv
      tell application "System Events"
        set candidates to every process whose name contains "EndNote"
        if (count of candidates) is 0 then error "EndNote process not found"
        set p to item 1 of candidates
        set frontmost of p to true
        delay 1
        set frontName to name of front window of p
        ignoring case
          if frontName does not contain aliasOne and frontName does not contain aliasTwo then error "Foreground EndNote window does not match the requested style"
        end ignoring
        keystroke "s" using command down
      end tell
    end run
    '''
    save_result = subprocess.run(
        ["osascript", "-e", script, alias_one, alias_two],
        capture_output=True,
        text=True,
        check=False,
    )
    if save_result.returncode != 0:
        return NativeVerification(
            True,
            True,
            False,
            "macOS",
            app,
            "EndNote opened the style, but Accessibility automation could not invoke Save",
            {
                "stderr": save_result.stderr.strip(),
                "accessibility_permission_required": True,
                "sha256_before": sha_before,
            },
        )
    changed, after = _wait_for_mtime_change(path, before)
    details = {
        "mtime_before": before,
        "mtime_after": after,
        "sha256_before": sha_before,
        "sha256_after": _sha256(path),
    }
    return NativeVerification(
        True,
        True,
        changed,
        "macOS",
        app,
        "EndNote opened and re-saved the style"
        if changed
        else "Save was invoked, but file modification was not observed",
        details,
    )


def _find_windows_executable(explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit).expanduser()
        if (
            path.is_file()
            and path.suffix.casefold() == ".exe"
            and "endnote" in path.name.casefold()
        ):
            return path.resolve()
        return None
    roots = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")),
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")),
    ]
    names = ["EndNote.exe", "EndNote 2025.exe", "EndNote 21.exe"]
    for root in roots:
        for folder in ("EndNote 2025", "EndNote 21", "EndNote 20", "EndNote"):
            for name in names:
                candidate = root / folder / name
                if candidate.is_file():
                    return candidate
    return None


def _find_endnote_window(aliases: list[str], timeout: float):
    from pywinauto import Desktop

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for window in Desktop(backend="uia").windows():
            try:
                title = window.window_text() or ""
                if not title or not window.is_visible():
                    continue
                process_id = int(window.element_info.process_id)
                process_name = psutil.Process(process_id).name().casefold()
                if "endnote" not in process_name:
                    continue
                if _window_title_matches(title, aliases):
                    return window, title
            except (Exception, psutil.Error, ValueError, TypeError):
                continue
        time.sleep(0.4)
    return None, None


def _finalize_windows(path: Path, executable: str | None, timeout: float) -> NativeVerification:
    exe = _find_windows_executable(executable)
    if exe is None:
        return NativeVerification(True, False, False, "Windows", None, "EndNote executable was not found", {})
    before = path.stat().st_mtime_ns
    sha_before = _sha256(path)
    try:
        process = subprocess.Popen([str(exe), str(path)])
    except OSError as exc:
        return NativeVerification(True, False, False, "Windows", str(exe), f"Could not start EndNote: {exc}", {})
    try:
        window, title = _find_endnote_window(_draft_window_aliases(path), timeout)
        if window is None:
            return NativeVerification(
                True,
                _wait_for_endnote(1.0),
                False,
                "Windows",
                str(exe),
                "EndNote started, but a usable Style Editor window was not found",
                {"launcher_pid": process.pid, "sha256_before": sha_before},
            )
        window.set_focus()
        window.type_keys("^s", set_foreground=True)
        changed, after = _wait_for_mtime_change(path, before)
        details = {
            "launcher_pid": process.pid,
            "window_title": title,
            "mtime_before": before,
            "mtime_after": after,
            "sha256_before": sha_before,
            "sha256_after": _sha256(path),
        }
        return NativeVerification(
            True,
            True,
            changed,
            "Windows",
            str(exe),
            "EndNote opened and re-saved the style"
            if changed
            else "Save was invoked, but file modification was not observed",
            details,
        )
    except ImportError:
        return NativeVerification(
            True,
            _wait_for_endnote(1.0),
            False,
            "Windows",
            str(exe),
            "EndNote started, but pywinauto is not installed; install the windows extra",
            {"launcher_pid": process.pid},
        )
    except Exception as exc:  # pywinauto raises backend-specific exceptions.
        return NativeVerification(
            True,
            _wait_for_endnote(1.0),
            False,
            "Windows",
            str(exe),
            f"EndNote native verification failed: {exc}",
            {"launcher_pid": process.pid},
        )


def finalize_with_endnote(
    draft_path: str | Path,
    *,
    executable: str | None = None,
    timeout: float = 45.0,
) -> NativeVerification:
    path = Path(draft_path).resolve()
    if not path.is_file():
        return NativeVerification(False, False, False, platform.system(), None, "Draft .ens file does not exist", {})
    system = platform.system()
    if system == "Darwin":
        return _finalize_macos(path, executable, timeout)
    if system == "Windows":
        return _finalize_windows(path, executable, timeout)
    return NativeVerification(
        True,
        False,
        False,
        system,
        None,
        "Native EndNote finalization is supported on macOS and Windows only",
        {},
    )
