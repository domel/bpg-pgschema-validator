from __future__ import annotations

from pathlib import Path

from .errors import SchemaInputError, SchemaParseError
from .parser_tokens import Token
from .pgs_model import (
    EdgeType,
    GraphSchema,
    GraphType,
    LabelExpression,
    LabelPropertySpec,
    NodeType,
    PropertySpec,
)

_KEYWORDS = {
    "CREATE",
    "NODE",
    "EDGE",
    "GRAPH",
    "TYPE",
    "ABSTRACT",
    "STRICT",
    "LOOSE",
    "IMPORTS",
    "OPEN",
    "OPTIONAL",
    "LIST",
}

_SYMBOLS = frozenset("()[]{}:,|&?;<>")
_DASHES = frozenset("-\u00ad\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d")
_ARROW_HEADS = frozenset(">\u27e9\u3009\ufe65\uff1e")


def parse_pgschema_file(path: str | Path) -> GraphSchema:
    schema_path = Path(path)
    try:
        text = schema_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SchemaInputError(f"cannot read schema file {schema_path}: {exc}") from exc
    return parse_pgschema(text, path=str(schema_path))


def parse_pgschema(text: str, *, path: str | None = None) -> GraphSchema:
    """Parse PG-Schema text using the grammar structure from specs_and_grammars."""

    return _PgsParser(text, path=path).parse()


class _PgsTokenizer:
    def __init__(self, text: str, path: str | None) -> None:
        self.text = text
        self.path = path
        self.offset = 0
        self.line = 1
        self.column = 1

    def tokenize(self) -> list[Token]:
        tokens: list[Token] = []
        while True:
            self._skip_ws()
            start = self.offset
            line = self.line
            column = self.column
            ch = self._peek()
            if not ch:
                tokens.append(Token("EOF", "", line, column, start, start))
                return tokens
            if ch in _DASHES:
                next_ch = self.text[self.offset + 1] if self.offset + 1 < len(self.text) else ""
                if (
                    not next_ch
                    or next_ch.isspace()
                    or next_ch in _SYMBOLS
                    or next_ch in _ARROW_HEADS
                ):
                    self._advance()
                    tokens.append(Token("SYM", "-", line, column, start, self.offset))
                    continue
            if ch in _ARROW_HEADS:
                self._advance()
                tokens.append(Token("SYM", ">", line, column, start, self.offset))
                continue
            if ch in _SYMBOLS:
                self._advance()
                tokens.append(Token("SYM", ch, line, column, start, self.offset))
                continue
            if ch.isalnum() or ch in "_-":
                value = self._read_name()
                kind = "KW" if value.upper() in _KEYWORDS else "NAME"
                tokens.append(Token(kind, value, line, column, start, self.offset))
                continue
            self._raise(f"Unexpected character {ch!r}", line, column)

    def _skip_ws(self) -> None:
        while self._peek() and self._peek().isspace():
            self._advance()

    def _read_name(self) -> str:
        start = self.offset
        while self._peek() and (self._peek().isalnum() or self._peek() in "_-"):
            self._advance()
        return self.text[start : self.offset]

    def _peek(self) -> str:
        if self.offset >= len(self.text):
            return ""
        return self.text[self.offset]

    def _advance(self) -> str:
        ch = self._peek()
        self.offset += 1
        if ch == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return ch

    def _raise(self, message: str, line: int, column: int) -> None:
        location = f" at line {line}, column {column}"
        if self.path:
            location = f" in {self.path}{location}"
        raise SchemaParseError(f"{message}{location}", path=self.path)


class _PgsParser:
    def __init__(self, text: str, path: str | None = None) -> None:
        self.path = path
        self.tokens = _PgsTokenizer(text, path).tokenize()
        self.index = 0

    def parse(self) -> GraphSchema:
        statements: list[tuple[str, NodeType | EdgeType | GraphType]] = []
        while self._peek().kind != "EOF":
            if self._match_symbol(";"):
                continue
            self._expect_kw("CREATE")
            statements.append(self._parse_create())
            self._match_symbol(";")

        node_types: dict[str, NodeType] = {}
        edge_types: dict[str, EdgeType] = {}
        graph_types: list[GraphType] = []
        for kind, obj in statements:
            if kind == "node":
                assert isinstance(obj, NodeType)
                node_types[obj.name] = obj
            elif kind == "edge":
                assert isinstance(obj, EdgeType)
                edge_types[obj.name] = obj
            else:
                assert isinstance(obj, GraphType)
                graph_types.append(obj)
                for element in obj.elements:
                    if isinstance(element, NodeType):
                        node_types.setdefault(element.name, element)
                    elif isinstance(element, EdgeType):
                        edge_types.setdefault(element.name, element)
        return GraphSchema(
            node_types=node_types, edge_types=edge_types, graph_types=tuple(graph_types)
        )

    def _parse_create(self) -> tuple[str, NodeType | EdgeType | GraphType]:
        if self._match_kw("NODE"):
            self._expect_kw("TYPE")
            abstract = self._match_kw("ABSTRACT")
            return "node", self._parse_node_type(abstract)
        if self._match_kw("EDGE"):
            self._expect_kw("TYPE")
            abstract = self._match_kw("ABSTRACT")
            return "edge", self._parse_edge_type(abstract)
        if self._match_kw("GRAPH"):
            self._expect_kw("TYPE")
            return "graph", self._parse_graph_type()
        self._error(self._peek(), "Expected NODE, EDGE, or GRAPH after CREATE")

    def _parse_graph_type(self) -> GraphType:
        name = self._expect_name("Expected graph type name").value
        if self._match_kw("STRICT"):
            form = "STRICT"
        elif self._match_kw("LOOSE"):
            form = "LOOSE"
        else:
            self._error(self._peek(), "Expected STRICT or LOOSE graph type form")
        elements = self._parse_graph_type_definition()
        return GraphType(name=name, form=form, elements=tuple(elements))

    def _parse_graph_type_definition(self) -> list[str | NodeType | EdgeType]:
        if self._match_kw("IMPORTS"):
            self._expect_name("Expected imported graph type name")
        self._expect_symbol("{")
        elements: list[str | NodeType | EdgeType] = []
        if not self._match_symbol("}"):
            elements.append(self._parse_element_type())
            while self._match_symbol(","):
                if self._peek().is_symbol("}"):
                    break
                elements.append(self._parse_element_type())
            self._expect_symbol("}")
        return elements

    def _parse_element_type(self) -> str | NodeType | EdgeType:
        token = self._peek()
        if token.is_symbol("("):
            next_token = self._peek_ahead(1)
            if self._is_name_token(next_token, allow_open=False):
                return self._parse_node_type(False)
            return self._parse_edge_type(False)
        if self._is_name_token(token):
            return self._next().value
        self._error(token, "Expected graph element type")

    def _parse_node_type(self, abstract: bool) -> NodeType:
        self._expect_symbol("(")
        name = self._expect_name("Expected node type name", allow_open=False).value
        spec = self._parse_label_property_spec()
        self._expect_symbol(")")
        return NodeType(name=name, spec=spec, abstract=abstract)

    def _parse_edge_type(self, abstract: bool) -> EdgeType:
        source = self._parse_endpoint_type()
        self._expect_symbol("-")
        name, spec = self._parse_middle_type()
        self._expect_symbol("-")
        self._expect_symbol(">")
        target = self._parse_endpoint_type()
        resolved_name = name or _label_spec_primary(spec.labels) or "EdgeType"
        return EdgeType(
            name=resolved_name,
            spec=spec,
            source=source,
            target=target,
            abstract=abstract,
        )

    def _parse_endpoint_type(self) -> LabelPropertySpec:
        self._expect_symbol("(")
        spec = self._parse_label_property_spec()
        self._expect_symbol(")")
        return spec

    def _parse_middle_type(self) -> tuple[str | None, LabelPropertySpec]:
        self._expect_symbol("[")
        name = None
        if self._is_name_token(self._peek(), allow_open=False):
            name = self._next().value
        spec = self._parse_label_property_spec()
        self._expect_symbol("]")
        return name, spec

    def _parse_label_property_spec(self) -> LabelPropertySpec:
        labels: LabelExpression = None
        label_open = False
        properties: list[PropertySpec] = []
        property_open = False
        label_spec_present = False
        property_spec_present = False

        if self._match_symbol(":"):
            label_spec_present = True
            labels = self._parse_label_spec()
        if self._match_kw("OPEN"):
            label_open = True
        if self._match_symbol("{"):
            property_spec_present = True
            if self._match_symbol("}"):
                return LabelPropertySpec(
                    labels=labels,
                    label_open=label_open,
                    properties=tuple(properties),
                    property_open=property_open,
                    label_spec_present=label_spec_present,
                    property_spec_present=property_spec_present,
                )
            if self._is_kw(self._peek(), "OPEN") and self._peek_ahead(1).is_symbol("}"):
                self._next()
                property_open = True
                self._expect_symbol("}")
                return LabelPropertySpec(
                    labels=labels,
                    label_open=label_open,
                    properties=tuple(properties),
                    property_open=property_open,
                    label_spec_present=label_spec_present,
                    property_spec_present=property_spec_present,
                )
            properties = self._parse_properties()
            if self._match_symbol(","):
                if self._match_kw("OPEN"):
                    property_open = True
                else:
                    self._error(self._peek(), "Expected OPEN after trailing property comma")
            self._expect_symbol("}")
        return LabelPropertySpec(
            labels=labels,
            label_open=label_open,
            properties=tuple(properties),
            property_open=property_open,
            label_spec_present=label_spec_present,
            property_spec_present=property_spec_present,
        )

    def _parse_properties(self) -> list[PropertySpec]:
        properties = [self._parse_property()]
        while self._peek().is_symbol(","):
            if self._is_kw(self._peek_ahead(1), "OPEN") and self._peek_ahead(2).is_symbol("}"):
                break
            self._expect_symbol(",")
            properties.append(self._parse_property())
        return properties

    def _parse_property(self) -> PropertySpec:
        optional = self._match_kw("OPTIONAL")
        key = self._expect_name("Expected property key").value
        type_name = self._parse_property_type()
        return PropertySpec(name=key, type_name=type_name, optional=optional)

    def _parse_property_type(self) -> str:
        type_name = self._expect_name("Expected property type").value
        if type_name.upper() == "LIST" and self._match_symbol("<"):
            inner = self._expect_name("Expected LIST item type", allow_open=False).value
            self._expect_symbol(">")
            return f"LIST<{inner}>"
        return type_name

    def _parse_label_spec(self) -> LabelExpression:
        return self._parse_label_or()

    def _parse_label_or(self) -> LabelExpression:
        node = self._parse_label_and()
        while self._match_symbol("|"):
            right = self._parse_label_and()
            node = ("or", node, right)
        return node

    def _parse_label_and(self) -> LabelExpression:
        node = self._parse_label_postfix()
        while self._match_symbol("&"):
            right = self._parse_label_postfix()
            node = ("and", node, right)
        return node

    def _parse_label_postfix(self) -> LabelExpression:
        node = self._parse_label_atom()
        if self._match_symbol("?"):
            return ("optional", node)
        return node

    def _parse_label_atom(self) -> LabelExpression:
        if self._match_symbol(":"):
            return self._expect_name("Expected label after ':'").value
        if self._match_symbol("("):
            inner = self._parse_label_spec()
            self._expect_symbol(")")
            return inner
        if self._match_symbol("["):
            inner = self._parse_label_spec()
            self._expect_symbol("]")
            return inner
        token = self._peek()
        if self._is_name_token(token):
            return self._next().value
        self._error(token, "Expected label expression")

    def _peek(self) -> Token:
        return self.tokens[self.index]

    def _peek_ahead(self, offset: int) -> Token:
        index = self.index + offset
        if index >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[index]

    def _next(self) -> Token:
        token = self.tokens[self.index]
        self.index += 1
        return token

    def _match_symbol(self, value: str) -> bool:
        if self._peek().is_symbol(value):
            self._next()
            return True
        return False

    def _expect_symbol(self, value: str) -> Token:
        token = self._peek()
        if token.is_symbol(value):
            return self._next()
        self._error(token, f"Expected symbol {value!r}")

    def _match_kw(self, value: str) -> bool:
        if self._is_kw(self._peek(), value):
            self._next()
            return True
        return False

    def _expect_kw(self, value: str) -> Token:
        token = self._peek()
        if self._is_kw(token, value):
            return self._next()
        self._error(token, f"Expected keyword {value}")

    def _expect_name(
        self,
        message: str,
        *,
        allow_open: bool = True,
        allow_optional: bool = True,
    ) -> Token:
        token = self._peek()
        if self._is_name_token(token, allow_open=allow_open, allow_optional=allow_optional):
            return self._next()
        self._error(token, message)

    def _is_name_token(
        self,
        token: Token,
        *,
        allow_open: bool = True,
        allow_optional: bool = True,
    ) -> bool:
        if token.kind == "NAME":
            return True
        if token.kind != "KW":
            return False
        upper = token.value.upper()
        if upper == "OPEN" and not allow_open:
            return False
        return not (upper == "OPTIONAL" and not allow_optional)

    def _is_kw(self, token: Token, value: str) -> bool:
        return token.kind == "KW" and token.value.upper() == value.upper()

    def _error(self, token: Token, message: str) -> None:
        location = f"line {token.line}, column {token.column}"
        if self.path:
            location = f"{self.path}: {location}"
        raise SchemaParseError(f"{message} ({location})", path=self.path)


def _label_spec_primary(labels: LabelExpression) -> str | None:
    if labels is None:
        return None
    if isinstance(labels, str):
        return labels
    if isinstance(labels, tuple):
        kind = labels[0]
        if kind in {"and", "or"}:
            return _label_spec_primary(labels[1]) or _label_spec_primary(labels[2])
        if kind == "optional":
            return _label_spec_primary(labels[1])
    return None
