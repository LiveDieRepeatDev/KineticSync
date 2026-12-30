"""Read and write the TOML subset used by Noctalia settings."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any


def load_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a TOML table")
    return data


def dump_toml(data: dict[str, Any]) -> str:
    lines: list[str] = []
    _write_table(lines, data, prefix=())
    text = "\n".join(lines).rstrip()
    return text + ("\n" if text else "")


def write_toml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_toml(data), encoding="utf-8")


def _write_table(lines: list[str], data: dict[str, Any], prefix: tuple[str, ...]) -> None:
    scalars: list[tuple[str, Any]] = []
    tables: list[tuple[str, dict[str, Any]]] = []
    arrays: list[tuple[str, list[dict[str, Any]]]] = []

    for key, value in data.items():
        if isinstance(value, dict):
            tables.append((key, value))
        elif _is_table_array(value):
            arrays.append((key, value))
        else:
            scalars.append((key, value))

    if prefix and (scalars or not tables and not arrays):
        if lines and lines[-1] != "":
            lines.append("")
        lines.append(f"[{_table_path(prefix)}]")

    for key, value in scalars:
        lines.append(f"{_key(key)} = {_value(value)}")

    for key, value in tables:
        _write_table(lines, value, prefix + (key,))

    for key, items in arrays:
        for item in items:
            if lines and lines[-1] != "":
                lines.append("")
            lines.append(f"[[{_table_path(prefix + (key,))}]]")
            nested_tables: list[tuple[str, dict[str, Any]]] = []
            nested_arrays: list[tuple[str, list[dict[str, Any]]]] = []
            for child_key, child_value in item.items():
                if isinstance(child_value, dict):
                    nested_tables.append((child_key, child_value))
                elif _is_table_array(child_value):
                    nested_arrays.append((child_key, child_value))
                else:
                    lines.append(f"{_key(child_key)} = {_value(child_value)}")
            for child_key, child_value in nested_tables:
                _write_table(lines, child_value, prefix + (key, child_key))
            for child_key, child_items in nested_arrays:
                for child_item in child_items:
                    if lines and lines[-1] != "":
                        lines.append("")
                    lines.append(f"[[{_table_path(prefix + (key, child_key))}]]")
                    for nested_key, nested_value in child_item.items():
                        if isinstance(nested_value, (dict, list)) and not _is_primitive_list(nested_value):
                            raise ValueError("unsupported nested TOML array")
                        lines.append(f"{_key(nested_key)} = {_value(nested_value)}")


def _is_table_array(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(isinstance(item, dict) for item in value)


def _is_primitive_list(value: Any) -> bool:
    return isinstance(value, list) and all(not isinstance(item, (dict, list)) for item in value)


def _table_path(prefix: tuple[str, ...]) -> str:
    return ".".join(_key(part) for part in prefix)


def _key(key: str) -> str:
    if key and all(char.isalnum() or char in "_-" for char in key):
        return key
    return '"' + key.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        escaped = (
            value.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\t", "\\t")
        )
        return f'"{escaped}"'
    if isinstance(value, list):
        return "[" + ", ".join(_value(item) for item in value) + "]"
    raise ValueError(f"unsupported TOML value: {value!r}")
