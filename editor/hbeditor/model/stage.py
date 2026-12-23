"""Lossless stage text with stable editor record IDs and typed projections."""
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from functools import cached_property
import re
from uuid import uuid4

from .schema import GROUPS, Field, Value, command_fields

TOKEN = re.compile(r"[^ \t\v\f\r\n;]+")


@dataclass(frozen=True)
class Record:
    id: str
    raw: str

    @cached_property
    def tokens(self) -> tuple[str, ...]:
        return () if self.is_footer else tuple(TOKEN.findall(self.raw.partition(";")[0]))

    @property
    def is_footer(self) -> bool:
        return self.raw.strip(" \t\r\n") == "\xff"

    @property
    def command(self) -> str:
        return self.tokens[0].lower() if self.tokens else ""

    @property
    def label(self) -> str:
        return self.tokens[1] if len(self.tokens) > 1 else self.command

    @property
    def group(self) -> str:
        return GROUPS.get(self.command, "Other commands")

    def parameters(self) -> tuple[tuple[Field, int, tuple[str, ...]], ...]:
        args = self.tokens[1:]
        offset = 0
        result = []
        for field in command_fields(self.command):
            if offset >= len(args):
                break
            result.append((field, offset, args[offset:offset + field.width]))
            offset += field.width
        for index in range(offset, len(args)):
            result.append((Field(f"Argument {index + 1}"), index, args[index:index + 1]))
        return tuple(result)

    def with_value(self, field: Field, offset: int, value: Value) -> "Record":
        matches = list(TOKEN.finditer(self.raw.partition(";")[0]))[1:]
        tokens = field.encode(value)
        selected = matches[offset:offset + field.width]
        if len(tokens) != len(selected):
            raise ValueError(f"Edit incomplete {field.name} in the script")
        raw = self.raw
        for match, token in reversed(list(zip(selected, tokens))):
            raw = raw[:match.start()] + token + raw[match.end():]
        return replace(self, raw=raw)


def is_script(text: str) -> bool:
    """Whether every command in `text` is one the game (or the demo) knows, so it can be pasted into a script."""
    from .schema import SCHEMA
    try:
        from hbtools.scene import _SIGNATURES
    except ImportError:
        _SIGNATURES = {}
    records = Stage.parse(text).records
    return bool(records) and all(r.command in _SIGNATURES or r.command in SCHEMA for r in records)


@dataclass(frozen=True)
class Diagnostic:
    line: int  # one-based, zero for a document-wide diagnostic
    message: str
    severity: str = "error"
    node_name: str | None = None


@dataclass(frozen=True)
class Stage:
    lines: tuple[Record, ...]
    scene_index: int = 1

    @classmethod
    def parse(cls, text: str, scene_index: int = 1, previous: "Stage | None" = None) -> "Stage":
        parts = text.split("\n")
        lines = [part + "\n" for part in parts[:-1]]
        if parts[-1]:
            lines.append(parts[-1])
        ids: dict[str, deque[Record]] = defaultdict(deque)
        if previous:
            for record in previous.lines:
                ids[record.raw].append(record)
        matched = [ids[raw].popleft() if ids[raw] else None for raw in lines]
        unused = {record.id for queue in ids.values() for record in queue}
        for index, raw in enumerate(lines):
            if matched[index] is not None:
                continue
            old = previous.lines[index] if previous and index < len(previous.lines) else None
            new = Record(uuid4().hex, raw)
            if old and old.id in unused and old.command == new.command:
                new = replace(new, id=old.id)
                unused.remove(old.id)
            matched[index] = new
        return cls(tuple(matched), scene_index)

    @cached_property
    def text(self) -> str:
        return "".join(record.raw for record in self.lines)

    @cached_property
    def records(self) -> tuple[Record, ...]:
        return tuple(record for record in self.lines if record.command)

    def get(self, record_id: str) -> Record | None:
        return next((record for record in self.lines if record.id == record_id), None)

    def update(self, records: dict[str, Record]) -> "Stage":
        return replace(self, lines=tuple(records.get(line.id, line) for line in self.lines))

    def remove(self, ids: set[str]) -> "Stage":
        return replace(self, lines=tuple(line for line in self.lines if line.id not in ids))

    def append(self, records: tuple[Record, ...]) -> "Stage":
        if not records:
            return self
        footer = self.lines[-1:] if self.lines and self.lines[-1].is_footer else ()
        lines = self.lines[:-1] if footer else self.lines
        newline = "\r\n" if "\r\n" in self.text else "\n"
        if lines and not lines[-1].raw.endswith(("\r", "\n")):
            lines = lines[:-1] + (replace(lines[-1], raw=lines[-1].raw + newline),)
        added = tuple(replace(record, raw=record.raw.rstrip("\r\n") + newline)
                      for record in records)
        return replace(self, lines=lines + added + footer)

    def scene_for(self, record: Record) -> int:
        for field, _, tokens in record.parameters():
            if field.name == "Scene":
                try:
                    value = int(tokens[0])
                    return self.scene_index if value < 0 else value
                except ValueError:
                    break
        return self.scene_index
