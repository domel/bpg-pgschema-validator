from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .bpg_loader import load_bpg
from .errors import BpgPgsValidatorError, CliError, DataInputError, SchemaInputError
from .pgs_parser import parse_pgschema_file
from .report import build_error_report
from .validator import validate_graph


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bpg-pgs-validator",
        description="Validate BPG data against a PG-Schema schema file.",
    )
    parser.add_argument("--schema", required=True, help="Path to the PG-Schema file.")
    parser.add_argument(
        "--data",
        required=True,
        help="Path to a BPG directory with nodes.parquet and edges.parquet, or a .bpg file.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format: text or json.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        schema_path = validate_schema_path(Path(args.schema))
        data_path = detect_data_input(Path(args.data))
        schema = parse_pgschema_file(schema_path)
        graph = load_bpg(data_path)
        result = validate_graph(graph, schema)
    except BpgPgsValidatorError as exc:
        _write_error(exc, output_format=args.format)
        return 2
    except Exception as exc:  # pragma: no cover - defensive CLI boundary
        _write_error(
            CliError(f"Unexpected internal error: {type(exc).__name__}: {exc}"),
            output_format=args.format,
        )
        return 2

    if args.format == "json":
        print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
    else:
        print(result.render_text())
    return 0 if result.valid else 1


def validate_schema_path(path: Path) -> Path:
    if not path.exists():
        raise SchemaInputError(f"schema file does not exist: {path}")
    if not path.is_file():
        raise SchemaInputError(f"schema path is not a file: {path}")
    return path


def detect_data_input(path: Path) -> Path:
    if not path.exists():
        raise DataInputError(f"data path does not exist: {path}")
    if path.is_dir():
        _require_bpg_directory_files(path)
        return path
    if path.is_file() and path.suffix.lower() == ".bpg":
        return path
    if path.is_file():
        raise DataInputError(f"unsupported data file extension: {path.suffix or '<none>'}")
    raise DataInputError(f"unsupported data path: {path}")


def _require_bpg_directory_files(path: Path) -> None:
    missing = [name for name in ("nodes.parquet", "edges.parquet") if not (path / name).is_file()]
    if missing:
        missing_text = ", ".join(missing)
        raise DataInputError(f"BPG directory is missing required file(s): {missing_text}")


def _write_error(exc: BpgPgsValidatorError, *, output_format: str) -> None:
    if output_format == "json":
        print(
            json.dumps(
                build_error_report(exc.code, exc.message).to_dict(),
                indent=2,
                sort_keys=True,
            )
        )
        return
    print(f"Error: {exc.message}", file=sys.stderr)


def fail(message: str, code: int = 2) -> None:
    raise CliError(f"{message}\n(exit code {code})")
