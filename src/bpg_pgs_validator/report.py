from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Severity = Literal["error", "warning"]
ElementType = Literal["node", "edge", "schema", "data"]


@dataclass(frozen=True)
class ValidationIssue:
    severity: Severity
    kind: str
    message: str
    element_type: ElementType
    element_id: str | None = None
    label: str | None = None
    property: str | None = None
    schema_element: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "severity": self.severity,
            "kind": self.kind,
            "element_type": self.element_type,
            "element_id": self.element_id,
            "label": self.label,
            "property": self.property,
            "schema_element": self.schema_element,
            "message": self.message,
        }
        return {key: value for key, value in payload.items() if value is not None}


@dataclass(frozen=True)
class ValidationSummary:
    nodes_checked: int = 0
    edges_checked: int = 0
    errors: int = 0
    warnings: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "nodes_checked": self.nodes_checked,
            "edges_checked": self.edges_checked,
            "errors": self.errors,
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class ValidationReport:
    summary: ValidationSummary
    errors: list[ValidationIssue] = field(default_factory=list)
    warnings: list[ValidationIssue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.errors

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "summary": self.summary.to_dict(),
            "errors": [issue.to_dict() for issue in self.errors],
            "warnings": [issue.to_dict() for issue in self.warnings],
        }

    def render_text(self) -> str:
        lines = [
            f"Validation result: {'valid' if self.valid else 'invalid'}",
            f"Nodes checked: {self.summary.nodes_checked}",
            f"Edges checked: {self.summary.edges_checked}",
            f"Errors: {self.summary.errors}",
            f"Warnings: {self.summary.warnings}",
        ]
        issues = [*self.errors, *self.warnings]
        if issues:
            lines.append("")
        for issue in issues:
            lines.extend(_format_issue(issue))
            lines.append("")
        if lines[-1] == "":
            lines.pop()
        return "\n".join(lines)


def build_error_report(kind: str, message: str) -> ValidationReport:
    error = ValidationIssue(
        severity="error",
        kind=kind,
        element_type="data",
        message=f"Error: {message}",
    )
    return ValidationReport(
        summary=ValidationSummary(errors=1),
        errors=[error],
        warnings=[],
    )


def sort_issues(issues: list[ValidationIssue]) -> list[ValidationIssue]:
    return sorted(issues, key=_issue_sort_key)


def _issue_sort_key(issue: ValidationIssue) -> tuple[int, str, str, str, str]:
    element_order = {"node": 0, "edge": 1, "schema": 2, "data": 3}
    return (
        element_order.get(issue.element_type, 9),
        _natural_id(issue.element_id),
        issue.kind,
        issue.property or "",
        issue.label or "",
    )


def _natural_id(value: str | None) -> str:
    if value is None:
        return ""
    if value.isdigit():
        return value.zfill(20)
    return value


def _format_issue(issue: ValidationIssue) -> list[str]:
    target = issue.element_type
    if issue.element_id is not None:
        target += f" id={issue.element_id}"
    if issue.label is not None:
        target += f" label={issue.label}"
    return [
        f"[{issue.severity.upper()}] {target}",
        f"  {issue.message}",
    ]
