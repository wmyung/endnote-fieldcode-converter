@echo off
cd /d "%~dp0\.."
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m endnote_style_factory serve
) else (
  python -m endnote_style_factory serve
)
