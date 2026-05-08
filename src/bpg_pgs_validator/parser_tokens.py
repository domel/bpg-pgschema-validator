from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    line: int
    column: int
    offset: int
    end_offset: int

    def is_symbol(self, value: str) -> bool:
        return self.kind == "SYM" and self.value == value
