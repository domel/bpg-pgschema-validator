from __future__ import annotations

from dataclasses import dataclass, field

from .errors import UnsupportedFeatureError
from .pgs_model import (
    EdgeType,
    GraphSchema,
    LabelExpression,
    LabelPropertySpec,
    PropertySpec,
    TypeReference,
)

SUPPORTED_SCALAR_TYPES = frozenset({"INT", "FLOAT", "BOOLEAN", "DATE", "DATETIME", "STRING"})


@dataclass(frozen=True)
class RecordSpec:
    required: dict[str, str] = field(default_factory=dict)
    optional: dict[str, str] = field(default_factory=dict)
    open: bool = False


@dataclass(frozen=True)
class BaseOption:
    type_name: str
    labels: frozenset[str]
    record: RecordSpec
    label_open: bool = False


@dataclass(frozen=True)
class EdgeOption:
    type_name: str
    source: BaseOption
    edge: BaseOption
    target: BaseOption


def canonical_scalar_type(type_name: str) -> str:
    upper = type_name.strip().upper()
    if upper in {"INT", "INT32", "INT64", "INTEGER", "LONG"}:
        return "INT"
    if upper in {"DOUBLE", "FLOAT", "DECIMAL"}:
        return "FLOAT"
    if upper in {"BOOLEAN", "BOOL"}:
        return "BOOLEAN"
    if upper in {"DATETIME", "TIMESTAMP"}:
        return "DATETIME"
    if upper == "DATE":
        return "DATE"
    if upper in {"STRING", "STR"}:
        return "STRING"
    return upper


def list_inner_type(type_name: str) -> str | None:
    text = type_name.strip()
    if not text.upper().startswith("LIST<") or not text.endswith(">"):
        return None
    inner = text[5:-1].strip()
    if not inner:
        return None
    return canonical_scalar_type(inner)


def canonical_property_type(type_name: str) -> str:
    inner = list_inner_type(type_name)
    if inner is not None:
        return f"LIST<{inner}>"
    return canonical_scalar_type(type_name)


def property_type_supported(type_name: str) -> bool:
    inner = list_inner_type(type_name)
    if inner is not None:
        return inner in SUPPORTED_SCALAR_TYPES
    return canonical_scalar_type(type_name) in SUPPORTED_SCALAR_TYPES


def labels_conform(labels: set[str], option: BaseOption) -> bool:
    if option.label_open:
        return set(option.labels).issubset(labels)
    return labels == set(option.labels)


class SchemaSemantics:
    """Evaluate PG-Schema label/property expressions into validation options."""

    def __init__(self, schema: GraphSchema) -> None:
        self.schema = schema
        self._node_cache: dict[str, list[BaseOption]] = {}
        self._edge_cache: dict[str, list[EdgeOption]] = {}
        self._node_stack: set[str] = set()
        self._edge_stack: set[str] = set()

    def eval_node_type(self, name: str) -> list[BaseOption]:
        if name in self._node_cache:
            return self._node_cache[name]
        if name in self._node_stack:
            raise UnsupportedFeatureError(f"Cyclic node type reference: {name}")
        node_type = self.schema.node_types.get(name)
        if node_type is None:
            return [BaseOption(name, frozenset({name}), RecordSpec(), False)]
        self._node_stack.add(name)
        options = self._eval_label_property_spec(
            node_type.spec,
            is_node=True,
            current_type=name,
            option_type=name,
        )
        self._node_stack.remove(name)
        self._node_cache[name] = options
        return options

    def eval_edge_type(self, name: str) -> list[EdgeOption]:
        if name in self._edge_cache:
            return self._edge_cache[name]
        if name in self._edge_stack:
            raise UnsupportedFeatureError(f"Cyclic edge type reference: {name}")
        edge_type = self.schema.edge_types.get(name)
        if edge_type is None:
            empty = BaseOption(name, frozenset(), RecordSpec(), False)
            edge = BaseOption(name, frozenset({name}), RecordSpec(), False)
            return [EdgeOption(name, empty, edge, empty)]
        self._edge_stack.add(name)
        source_options = self._eval_label_property_spec(
            edge_type.source,
            is_node=True,
            option_type=name,
        )
        target_options = self._eval_label_property_spec(
            edge_type.target,
            is_node=True,
            option_type=name,
        )
        edge_options = self._eval_edge_label_property_spec(edge_type, current_type=name)
        combined: list[EdgeOption] = []
        for source in source_options:
            for target in target_options:
                for edge_option in edge_options:
                    new_source = _combine_base_options(name, source, edge_option.source)
                    new_target = _combine_base_options(name, target, edge_option.target)
                    if new_source is None or new_target is None:
                        continue
                    combined.append(EdgeOption(name, new_source, edge_option.edge, new_target))
        self._edge_stack.remove(name)
        self._edge_cache[name] = combined
        return combined

    def _eval_label_property_spec(
        self,
        spec: LabelPropertySpec | None,
        *,
        is_node: bool,
        option_type: str,
        current_type: str | None = None,
    ) -> list[BaseOption]:
        if spec is None:
            return [BaseOption(option_type, frozenset(), RecordSpec(open=True), True)]
        effective_label_open = spec.label_open or not spec.label_spec_present
        effective_property_open = spec.property_open or not spec.property_spec_present
        label_options = self._eval_label_expression(
            spec.labels,
            is_node=is_node,
            current_type=current_type,
            option_type=option_type,
        )
        record = _record_spec_from_properties(spec.properties, effective_property_open)
        out: list[BaseOption] = []
        for option in label_options:
            combined_record = _combine_record_specs(option.record, record)
            if combined_record is None:
                continue
            out.append(
                BaseOption(
                    option_type,
                    option.labels,
                    combined_record,
                    option.label_open or effective_label_open,
                )
            )
        return out

    def _eval_label_expression(
        self,
        labels: LabelExpression,
        *,
        is_node: bool,
        option_type: str,
        current_type: str | None = None,
    ) -> list[BaseOption]:
        empty = BaseOption(option_type, frozenset(), RecordSpec(), False)
        if labels is None:
            return [empty]
        if isinstance(labels, TypeReference):
            if is_node:
                if labels.name not in self.schema.node_types:
                    raise UnsupportedFeatureError(f"Unknown node type reference: {labels.name}")
                return self.eval_node_type(labels.name)
            if labels.name not in self.schema.edge_types:
                raise UnsupportedFeatureError(f"Unknown edge type reference: {labels.name}")
            return [BaseOption(option_type, frozenset({labels.name}), RecordSpec(), False)]
        if isinstance(labels, str):
            if is_node and labels in self.schema.node_types and labels != current_type:
                return self.eval_node_type(labels)
            return [BaseOption(option_type, frozenset({labels}), RecordSpec(), False)]
        kind = labels[0]
        if kind == "or":
            return [
                *self._eval_label_expression(
                    labels[1],
                    is_node=is_node,
                    current_type=current_type,
                    option_type=option_type,
                ),
                *self._eval_label_expression(
                    labels[2],
                    is_node=is_node,
                    current_type=current_type,
                    option_type=option_type,
                ),
            ]
        if kind == "and":
            out: list[BaseOption] = []
            left_options = self._eval_label_expression(
                labels[1],
                is_node=is_node,
                current_type=current_type,
                option_type=option_type,
            )
            right_options = self._eval_label_expression(
                labels[2],
                is_node=is_node,
                current_type=current_type,
                option_type=option_type,
            )
            for left in left_options:
                for right in right_options:
                    combined = _combine_base_options(option_type, left, right)
                    if combined is not None:
                        out.append(combined)
            return out
        if kind == "optional":
            return [
                empty,
                *self._eval_label_expression(
                    labels[1],
                    is_node=is_node,
                    current_type=current_type,
                    option_type=option_type,
                ),
            ]
        return [empty]

    def _eval_edge_label_property_spec(
        self,
        edge_type: EdgeType,
        *,
        current_type: str,
    ) -> list[EdgeOption]:
        edge_options = self._eval_edge_label_expression(
            edge_type.spec.labels,
            option_type=edge_type.name,
            current_type=current_type,
        )
        record = _record_spec_from_properties(
            edge_type.spec.properties, edge_type.spec.property_open
        )
        out: list[EdgeOption] = []
        for option in edge_options:
            combined_record = _combine_record_specs(option.edge.record, record)
            if combined_record is None:
                continue
            edge = BaseOption(
                edge_type.name,
                option.edge.labels,
                combined_record,
                option.edge.label_open or edge_type.spec.label_open,
            )
            out.append(EdgeOption(edge_type.name, option.source, edge, option.target))
        return out

    def _eval_edge_label_expression(
        self,
        labels: LabelExpression,
        *,
        option_type: str,
        current_type: str | None = None,
    ) -> list[EdgeOption]:
        empty = BaseOption(option_type, frozenset(), RecordSpec(), False)
        if labels is None:
            return [EdgeOption(option_type, empty, empty, empty)]
        if isinstance(labels, TypeReference):
            if labels.name not in self.schema.edge_types:
                raise UnsupportedFeatureError(f"Unknown edge type reference: {labels.name}")
            return self.eval_edge_type(labels.name)
        if isinstance(labels, str):
            if labels in self.schema.edge_types and labels != current_type:
                return self.eval_edge_type(labels)
            edge = BaseOption(option_type, frozenset({labels}), RecordSpec(), False)
            return [EdgeOption(option_type, empty, edge, empty)]
        kind = labels[0]
        if kind == "or":
            return [
                *self._eval_edge_label_expression(
                    labels[1],
                    option_type=option_type,
                    current_type=current_type,
                ),
                *self._eval_edge_label_expression(
                    labels[2],
                    option_type=option_type,
                    current_type=current_type,
                ),
            ]
        if kind == "and":
            out: list[EdgeOption] = []
            left_options = self._eval_edge_label_expression(
                labels[1],
                option_type=option_type,
                current_type=current_type,
            )
            right_options = self._eval_edge_label_expression(
                labels[2],
                option_type=option_type,
                current_type=current_type,
            )
            for left in left_options:
                for right in right_options:
                    source = _combine_base_options(option_type, left.source, right.source)
                    edge = _combine_base_options(option_type, left.edge, right.edge)
                    target = _combine_base_options(option_type, left.target, right.target)
                    if source is None or edge is None or target is None:
                        continue
                    out.append(EdgeOption(option_type, source, edge, target))
            return out
        if kind == "optional":
            return [
                EdgeOption(option_type, empty, empty, empty),
                *self._eval_edge_label_expression(
                    labels[1],
                    option_type=option_type,
                    current_type=current_type,
                ),
            ]
        return [EdgeOption(option_type, empty, empty, empty)]


def _record_spec_from_properties(properties: tuple[PropertySpec, ...], open: bool) -> RecordSpec:
    required: dict[str, str] = {}
    optional: dict[str, str] = {}
    for prop in properties:
        prop_type = canonical_property_type(prop.type_name)
        if prop.optional:
            optional[prop.name] = prop_type
        else:
            required[prop.name] = prop_type
    return RecordSpec(required=required, optional=optional, open=open)


def _combine_record_specs(left: RecordSpec, right: RecordSpec) -> RecordSpec | None:
    required: dict[str, str] = {}
    optional: dict[str, str] = {}
    keys = set(left.required) | set(left.optional) | set(right.required) | set(right.optional)
    for key in keys:
        left_type = left.required.get(key) or left.optional.get(key)
        right_type = right.required.get(key) or right.optional.get(key)
        if left_type and right_type and left_type != right_type:
            return None
        prop_type = left_type or right_type
        if prop_type is None:
            continue
        if key in left.required or key in right.required:
            required[key] = prop_type
        else:
            optional[key] = prop_type
    return RecordSpec(required=required, optional=optional, open=left.open or right.open)


def _combine_base_options(type_name: str, left: BaseOption, right: BaseOption) -> BaseOption | None:
    record = _combine_record_specs(left.record, right.record)
    if record is None:
        return None
    return BaseOption(
        type_name=type_name,
        labels=left.labels | right.labels,
        record=record,
        label_open=left.label_open or right.label_open,
    )
