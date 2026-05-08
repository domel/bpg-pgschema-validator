from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Mapping

from .model import BpgEdge, BpgGraph, BpgNode, PropertyValues
from .pgs_model import EdgeType, GraphSchema, GraphType, NodeType
from .report import ValidationIssue, ValidationReport, ValidationSummary, sort_issues
from .schema_semantics import (
    BaseOption,
    EdgeOption,
    RecordSpec,
    SchemaSemantics,
    canonical_property_type,
    labels_conform,
    property_type_supported,
)


def validate_graph(graph: BpgGraph, schema: GraphSchema) -> ValidationReport:
    graph_type = schema.default_graph_type()
    semantics = SchemaSemantics(schema)
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    node_type_names, edge_type_names = _resolve_graph_elements(schema, graph_type, warnings)
    node_options = _collect_node_options(semantics, node_type_names)
    edge_options = _collect_edge_options(semantics, edge_type_names)

    warnings.extend(_unsupported_property_type_warnings(node_options, edge_options))

    nodes_by_id = {node.id: node for node in graph.nodes}
    for node in graph.nodes:
        errors.extend(_validate_node(node, node_options, strict=graph_type.strict))

    for edge in graph.edges:
        edge_id = _edge_id(edge)
        source = nodes_by_id.get(edge.source)
        target = nodes_by_id.get(edge.target)
        if source is None:
            errors.append(
                _issue(
                    "edge_endpoint_unknown",
                    f"Edge {edge_id} references missing source node {edge.source}.",
                    element_type="edge",
                    element_id=edge_id,
                )
            )
        if target is None:
            errors.append(
                _issue(
                    "edge_endpoint_unknown",
                    f"Edge {edge_id} references missing target node {edge.target}.",
                    element_type="edge",
                    element_id=edge_id,
                )
            )
        if source is None or target is None:
            continue
        errors.extend(_validate_edge(edge, source, target, edge_options, strict=graph_type.strict))

    sorted_errors = sort_issues(errors)
    sorted_warnings = sort_issues(warnings)
    return ValidationReport(
        summary=ValidationSummary(
            nodes_checked=graph.node_count,
            edges_checked=graph.edge_count,
            errors=len(sorted_errors),
            warnings=len(sorted_warnings),
        ),
        errors=sorted_errors,
        warnings=sorted_warnings,
    )


def _resolve_graph_elements(
    schema: GraphSchema,
    graph_type: GraphType,
    warnings: list[ValidationIssue],
) -> tuple[list[str], list[str]]:
    node_type_names: list[str] = []
    edge_type_names: list[str] = []
    for element in graph_type.elements:
        if isinstance(element, NodeType):
            node_type_names.append(element.name)
            continue
        if isinstance(element, EdgeType):
            edge_type_names.append(element.name)
            continue
        if element in schema.node_types:
            node_type_names.append(element)
            continue
        if element in schema.edge_types:
            edge_type_names.append(element)
            continue
        warnings.append(
            _issue(
                "unknown_schema_element",
                f"Graph type {graph_type.name} references unknown element {element}.",
                element_type="schema",
                element_id=element,
            )
        )
    if not graph_type.elements:
        node_type_names.extend(schema.node_types)
        edge_type_names.extend(schema.edge_types)
    return _dedupe(node_type_names), _dedupe(edge_type_names)


def _collect_node_options(semantics: SchemaSemantics, names: Iterable[str]) -> list[BaseOption]:
    options: list[BaseOption] = []
    for name in names:
        options.extend(semantics.eval_node_type(name))
    return options


def _collect_edge_options(semantics: SchemaSemantics, names: Iterable[str]) -> list[EdgeOption]:
    options: list[EdgeOption] = []
    for name in names:
        options.extend(semantics.eval_edge_type(name))
    return options


def _validate_node(
    node: BpgNode,
    options: list[BaseOption],
    *,
    strict: bool,
) -> list[ValidationIssue]:
    if not options:
        if strict:
            return [
                _issue(
                    "node_type_missing",
                    f"Node {node.id} cannot be validated because the graph type has no node types.",
                    element_type="node",
                    element_id=node.id,
                )
            ]
        return []
    candidates = [(_validate_node_against_option(node, option), option) for option in options]
    if any(not issues for issues, _ in candidates):
        return []
    if not strict:
        label_candidates = [
            (issues, option)
            for issues, option in candidates
            if labels_conform(set(node.labels), option)
        ]
        if not label_candidates:
            return []
        candidates = label_candidates
    best_issues, _ = min(
        candidates, key=lambda item: _candidate_rank(item[0], node.labels, item[1])
    )
    return best_issues


def _validate_node_against_option(node: BpgNode, option: BaseOption) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    issues.extend(
        _label_issues(
            "node",
            node.id,
            set(node.labels),
            option,
        )
    )
    issues.extend(
        _record_issues(
            "node",
            node.id,
            node.properties,
            option.record,
            schema_element=option.type_name,
        )
    )
    return issues


def _validate_edge(
    edge: BpgEdge,
    source: BpgNode,
    target: BpgNode,
    options: list[EdgeOption],
    *,
    strict: bool,
) -> list[ValidationIssue]:
    edge_id = _edge_id(edge)
    if not options:
        if strict:
            return [
                _issue(
                    "edge_type_missing",
                    f"Edge {edge_id} cannot be validated because the graph type has no edge types.",
                    element_type="edge",
                    element_id=edge_id,
                )
            ]
        return []
    candidates = [
        (_validate_edge_against_option(edge, source, target, option), option) for option in options
    ]
    if any(not issues for issues, _ in candidates):
        return []
    if not strict:
        label_candidates = [
            (issues, option)
            for issues, option in candidates
            if labels_conform(set(edge.labels), option.edge)
        ]
        if not label_candidates:
            return []
        candidates = label_candidates
    best_issues, _ = min(
        candidates,
        key=lambda item: _candidate_rank(item[0], edge.labels, item[1].edge),
    )
    return best_issues


def _validate_edge_against_option(
    edge: BpgEdge,
    source: BpgNode,
    target: BpgNode,
    option: EdgeOption,
) -> list[ValidationIssue]:
    edge_id = _edge_id(edge)
    issues: list[ValidationIssue] = []
    issues.extend(_label_issues("edge", edge_id, set(edge.labels), option.edge))
    issues.extend(
        _record_issues(
            "edge",
            edge_id,
            edge.properties,
            option.edge.record,
            schema_element=option.type_name,
        )
    )
    if not _base_conforms(source, option.source):
        issues.append(
            _issue(
                "edge_endpoint_mismatch",
                (
                    f"Edge {edge_id} source node {source.id} has labels "
                    f"{_format_labels(source.labels)}, but schema element {option.type_name} "
                    f"expects source labels {_format_labels(sorted(option.source.labels))}."
                ),
                element_type="edge",
                element_id=edge_id,
                schema_element=option.type_name,
            )
        )
    if not _base_conforms(target, option.target):
        issues.append(
            _issue(
                "edge_endpoint_mismatch",
                (
                    f"Edge {edge_id} target node {target.id} has labels "
                    f"{_format_labels(target.labels)}, but schema element {option.type_name} "
                    f"expects target labels {_format_labels(sorted(option.target.labels))}."
                ),
                element_type="edge",
                element_id=edge_id,
                schema_element=option.type_name,
            )
        )
    return issues


def _base_conforms(node: BpgNode, option: BaseOption) -> bool:
    if not labels_conform(set(node.labels), option):
        return False
    return not _record_issues(
        "node",
        node.id,
        node.properties,
        option.record,
        schema_element=option.type_name,
    )


def _label_issues(
    element_type: str,
    element_id: str,
    labels: set[str],
    option: BaseOption,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    expected = set(option.labels)
    for label in sorted(expected - labels):
        issues.append(
            _issue(
                f"{element_type}_label_missing",
                f"Missing required label: {label}",
                element_type=element_type,
                element_id=element_id,
                label=label,
                schema_element=option.type_name,
            )
        )
    if not option.label_open:
        for label in sorted(labels - expected):
            issues.append(
                _issue(
                    f"{element_type}_label_unknown",
                    f"Label is not allowed by schema element {option.type_name}: {label}",
                    element_type=element_type,
                    element_id=element_id,
                    label=label,
                    schema_element=option.type_name,
                )
            )
    return issues


def _record_issues(
    element_type: str,
    element_id: str,
    record: Mapping[str, PropertyValues],
    spec: RecordSpec,
    *,
    schema_element: str,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    for key, type_name in sorted(spec.required.items()):
        if key not in record:
            issues.append(
                _issue(
                    f"{element_type}_property_missing",
                    f"Missing required property: {key}",
                    element_type=element_type,
                    element_id=element_id,
                    property=key,
                    schema_element=schema_element,
                )
            )
            continue
        if not _property_values_conform(record[key], type_name):
            issues.append(
                _property_type_issue(element_type, element_id, key, type_name, schema_element)
            )
    for key, values in sorted(record.items()):
        if key in spec.required:
            continue
        if key in spec.optional:
            type_name = spec.optional[key]
            if not _property_values_conform(values, type_name):
                issues.append(
                    _property_type_issue(element_type, element_id, key, type_name, schema_element)
                )
        elif not spec.open:
            issues.append(
                _issue(
                    f"{element_type}_property_unknown",
                    f"Property is not allowed by schema element {schema_element}: {key}",
                    element_type=element_type,
                    element_id=element_id,
                    property=key,
                    schema_element=schema_element,
                )
            )
    return issues


def _property_type_issue(
    element_type: str,
    element_id: str,
    key: str,
    type_name: str,
    schema_element: str,
) -> ValidationIssue:
    return _issue(
        f"{element_type}_property_type_mismatch",
        (
            f"Property {key} does not conform to expected type "
            f"{canonical_property_type(type_name)} from schema element {schema_element}."
        ),
        element_type=element_type,
        element_id=element_id,
        property=key,
        schema_element=schema_element,
    )


def _property_values_conform(values: PropertyValues, type_name: str) -> bool:
    canonical = canonical_property_type(type_name)
    if canonical.startswith("LIST<") and canonical.endswith(">"):
        inner = canonical[5:-1]
        return all(_scalar_value_conforms(value, inner) for value in values)
    if len(values) != 1:
        return False
    return _scalar_value_conforms(values[0], canonical)


def _scalar_value_conforms(value: object, type_name: str) -> bool:
    canonical = canonical_property_type(type_name)
    if canonical == "INT":
        if isinstance(value, bool):
            return False
        if isinstance(value, int):
            return True
        try:
            int(value)
            return True
        except (TypeError, ValueError):
            return False
    if canonical == "FLOAT":
        if isinstance(value, bool):
            return False
        if isinstance(value, int | float):
            return True
        try:
            float(value)
            return True
        except (TypeError, ValueError):
            return False
    if canonical == "BOOLEAN":
        if isinstance(value, bool):
            return True
        return isinstance(value, str) and value.lower() in {"true", "false"}
    if canonical == "DATE":
        if isinstance(value, dt.date) and not isinstance(value, dt.datetime):
            return True
        if not isinstance(value, str):
            return False
        try:
            dt.date.fromisoformat(value)
            return True
        except ValueError:
            return False
    if canonical == "DATETIME":
        if isinstance(value, dt.datetime):
            return True
        if not isinstance(value, str):
            return False
        try:
            dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
            return True
        except ValueError:
            return False
    if canonical == "STRING":
        return isinstance(value, str)
    return isinstance(value, str)


def _unsupported_property_type_warnings(
    node_options: list[BaseOption],
    edge_options: list[EdgeOption],
) -> list[ValidationIssue]:
    warnings: list[ValidationIssue] = []
    seen: set[tuple[str, str, str]] = set()
    records: list[tuple[str, str, RecordSpec]] = [
        *[(option.type_name, "node", option.record) for option in node_options],
        *[(option.type_name, "edge", option.edge.record) for option in edge_options],
    ]
    for schema_element, element_type, record in records:
        for key, type_name in {**record.required, **record.optional}.items():
            marker = (schema_element, key, type_name)
            if marker in seen or property_type_supported(type_name):
                continue
            seen.add(marker)
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    kind="unsupported_property_type",
                    message=(
                        f"{element_type.capitalize()} schema element {schema_element} property "
                        f"{key} uses unsupported datatype {type_name}; validator treats it as "
                        "STRING."
                    ),
                    element_type="schema",
                    element_id=schema_element,
                    property=key,
                    schema_element=schema_element,
                )
            )
    return warnings


def _candidate_rank(
    issues: list[ValidationIssue],
    actual_labels: tuple[str, ...],
    option: BaseOption,
) -> tuple[int, int, int]:
    overlap = len(set(actual_labels) & set(option.labels))
    return (len(issues), -overlap, len(option.labels))


def _issue(
    kind: str,
    message: str,
    *,
    element_type: str,
    element_id: str | None = None,
    label: str | None = None,
    property: str | None = None,
    schema_element: str | None = None,
) -> ValidationIssue:
    assert element_type in {"node", "edge", "schema", "data"}
    return ValidationIssue(
        severity="error",
        kind=kind,
        message=message,
        element_type=element_type,  # type: ignore[arg-type]
        element_id=element_id,
        label=label,
        property=property,
        schema_element=schema_element,
    )


def _format_labels(labels: Iterable[str]) -> str:
    values = sorted(labels)
    if not values:
        return "{}"
    return "{" + ", ".join(values) + "}"


def _dedupe(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _edge_id(edge: BpgEdge) -> str:
    if edge.id is not None:
        return edge.id
    return f"{edge.source}->{edge.target}"
