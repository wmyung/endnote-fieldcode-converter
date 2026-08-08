$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
if (Test-Path ".venv\Scripts\python.exe") {
  $Python = ".venv\Scripts\python.exe"
} else {
  $Python = "python"
}
& $Python -m endnote_style_factory serve
