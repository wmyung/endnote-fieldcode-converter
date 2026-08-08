from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Annotated

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from . import __version__
from .compiler import compile_style
from .ens.inspector import default_style_directories, rank_seed_styles
from .ens.style import EnsStyleDocument
from .extractor import extract_style_spec
from .ingest import ingest_file, ingest_text, ingest_url
from .models import (
    CompileMode,
    CompileRequest,
    ExtractRequest,
    JournalStyleSpec,
    LLMConfig,
    LLMProvider,
    ManualOverrideSet,
    SourceDocument,
)
from .overrides import apply_overrides
from .preview import write_preview
from .validator import validate_style_spec

app = typer.Typer(
    name="ensf",
    help="Local-LLM assisted EndNote output-style builder.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise typer.BadParameter(f"Could not read JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise typer.BadParameter(f"JSON root must be an object: {path}")
    return value


def _write_json(path: Path | None, value: dict) -> None:
    text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        console.print(f"[green]Wrote[/green] {path}")
    else:
        console.print_json(text)


@app.command()
def version() -> None:
    """Print the installed version."""
    console.print(__version__)


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Bind address; keep 127.0.0.1 for local-only use")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8765,
    browser: Annotated[bool, typer.Option("--browser/--no-browser")] = True,
    reload: Annotated[bool, typer.Option(help="Development auto-reload")] = False,
) -> None:
    """Start the local web interface."""
    url = f"http://{host}:{port}"
    if browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    console.print(f"EndNote Style Factory: [bold]{url}[/bold]")
    uvicorn.run("endnote_style_factory.api:app", host=host, port=port, reload=reload)


@app.command("ingest")
def ingest_command(
    source: Annotated[str, typer.Argument(help="Public URL, local file, or '-' for stdin")],
    output: Annotated[Path | None, typer.Option("--output", "-o")] = None,
    html: Annotated[bool, typer.Option(help="Treat stdin as HTML")] = False,
) -> None:
    """Read a journal guideline into a numbered, hash-pinned source document."""
    if source == "-":
        document = ingest_text(sys.stdin.read(), is_html=html)
    elif source.startswith(("http://", "https://")):
        document = ingest_url(source)
    else:
        document = ingest_file(Path(source))
    _write_json(output, document.model_dump(mode="json"))


@app.command("extract")
def extract_command(
    source_json: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("journal-style-spec.json"),
    provider: Annotated[LLMProvider, typer.Option(case_sensitive=False)] = LLMProvider.OLLAMA,
    base_url: Annotated[str, typer.Option()] = "http://127.0.0.1:11434",
    model: Annotated[str, typer.Option()] = "",
    api_key: Annotated[str | None, typer.Option(envvar="ENSF_LLM_API_KEY")] = None,
    allow_remote_endpoint: Annotated[
        bool,
        typer.Option(
            "--allow-remote-endpoint",
            help="Permit a public/non-local LLM endpoint; source text may leave this machine",
        ),
    ] = False,
    strict: Annotated[bool, typer.Option("--strict/--no-strict")] = True,
    max_context_chars: Annotated[int, typer.Option(min=4000, max=500000)] = 48000,
) -> None:
    """Use a local LLM to extract an evidence-backed style specification."""
    document = SourceDocument.model_validate(_read_json(source_json))
    config = LLMConfig(
        provider=provider,
        base_url=base_url,
        model=model,
        api_key=api_key,
        max_context_chars=max_context_chars,
        allow_remote_endpoint=allow_remote_endpoint,
    )
    spec = extract_style_spec(ExtractRequest(document=document, llm=config, strict=strict))
    _write_json(output, spec.model_dump(mode="json"))


@app.command("validate")
def validate_command(
    spec_json: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Path | None, typer.Option("--output", "-o")] = None,
    strict: Annotated[bool, typer.Option("--strict/--no-strict")] = True,
    preview: Annotated[Path | None, typer.Option(help="Optional HTML preview path")] = None,
) -> None:
    """Validate schema, provenance, templates, punctuation, and supplied examples."""
    spec = JournalStyleSpec.model_validate(_read_json(spec_json))
    report = validate_style_spec(spec, strict=strict)
    if preview:
        write_preview(preview, spec, report)
    _write_json(output, report.model_dump(mode="json"))
    raise typer.Exit(code=0 if report.passed else 2)


@app.command("inspect-ens")
def inspect_ens(
    seed: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Path | None, typer.Option("--output", "-o")] = None,
) -> None:
    """Inspect a seed style and verify a byte-exact parse/serialize round-trip."""
    inspection = EnsStyleDocument.from_file(seed).inspect()
    _write_json(output, inspection.__dict__)


@app.command("scan-seeds")
def scan_seeds(
    spec_json: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    paths: Annotated[list[Path] | None, typer.Option("--path", help="Additional style directories")] = None,
    limit: Annotated[int, typer.Option(min=1, max=100)] = 25,
) -> None:
    """Rank installed EndNote styles as seed candidates."""
    spec = JournalStyleSpec.model_validate(_read_json(spec_json))
    candidates = rank_seed_styles(spec, paths, limit=limit)
    table = Table("Score", "Path", "Reason")
    for item in candidates:
        table.add_row(f"{item.score:.3f}", item.path, "; ".join(item.reasons))
    console.print(table)
    if not candidates:
        console.print("No compatible .ens files were found in the selected directories.")


@app.command("compile")
def compile_command(
    spec_json: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output_dir: Annotated[Path, typer.Option("--output-dir", "-o")] = Path("endnote-style-output"),
    seed: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
    mode: Annotated[CompileMode, typer.Option(case_sensitive=False)] = CompileMode.STRICT_NATIVE,
    endnote_executable: Annotated[str | None, typer.Option()] = None,
) -> None:
    """Create a blueprint, draft .ens, or EndNote-native verified style."""
    spec = JournalStyleSpec.model_validate(_read_json(spec_json))
    request = CompileRequest(
        spec=spec,
        seed_ens_path=str(seed) if seed else None,
        output_dir=str(output_dir),
        mode=mode,
        finalize_with_endnote=mode == CompileMode.STRICT_NATIVE,
        endnote_executable=endnote_executable,
    )
    result = compile_style(request)
    console.print_json(json.dumps(result.model_dump(mode="json"), ensure_ascii=False))
    raise typer.Exit(code=0 if result.success else 2)


@app.command("apply-overrides")
def apply_overrides_command(
    spec_json: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    overrides_json: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("journal-style-spec.overridden.json"),
) -> None:
    """Apply hash-pinned, auditable manual corrections to a style specification."""
    spec = JournalStyleSpec.model_validate(_read_json(spec_json))
    mapping = ManualOverrideSet.model_validate(_read_json(overrides_json))
    updated = apply_overrides(spec, mapping)
    _write_json(output, updated.model_dump(mode="json"))


@app.command("schema")
def schema_command(
    output: Annotated[Path, typer.Option("--output", "-o")] = Path("journal-style-spec.schema.json"),
) -> None:
    """Write the machine-readable JournalStyleSpec JSON Schema."""
    _write_json(output, JournalStyleSpec.model_json_schema())


@app.command("doctor")
def doctor() -> None:
    """Report local prerequisites without sending data to the internet."""
    table = Table("Check", "Result")
    table.add_row("Python", platform.python_version())
    table.add_row("Platform", f"{platform.system()} {platform.release()}")
    for executable in ("ollama", "lms", "llama-server"):
        found = subprocess.run(
            ["where" if platform.system() == "Windows" else "which", executable],
            capture_output=True,
            text=True,
            check=False,
        )
        table.add_row(executable, found.stdout.strip() or "not found")
    directories = [str(path) for path in default_style_directories() if path.is_dir()]
    table.add_row("EndNote style directories", "\n".join(directories) or "not found")
    table.add_row("Native finalizer", "supported" if platform.system() in {"Darwin", "Windows"} else "not supported on this OS")
    table.add_row("Local-only bind", "yes (serve default: 127.0.0.1)")
    console.print(table)


if __name__ == "__main__":
    app()
