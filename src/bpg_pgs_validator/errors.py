"""Structured user-facing exceptions for the BPG PG-Schema validator."""

from __future__ import annotations


class BpgPgsValidatorError(Exception):
    """Base class for expected errors that should not produce CLI tracebacks."""

    code = "validator_error"

    def __init__(self, message: str, *, path: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.path = path


class CliError(BpgPgsValidatorError):
    code = "cli_error"


class DataInputError(BpgPgsValidatorError):
    code = "data_input_error"


class SchemaInputError(BpgPgsValidatorError):
    code = "schema_input_error"


class SchemaParseError(BpgPgsValidatorError):
    code = "schema_parse_error"


class UnsupportedFeatureError(BpgPgsValidatorError):
    code = "unsupported_feature"
