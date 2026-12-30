"""Read and write KDE-style INI files used by KineticWE."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IniSection:
    name: str
    body: list[str] = field(default_factory=list)

    @property
    def entries(self) -> list[tuple[str, str]]:
        found: list[tuple[str, str]] = []
        for line in self.body:
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith(";") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            found.append((key, value))
        return found

    def get(self, key: str) -> str | None:
        for current, value in self.entries:
            if current == key:
                return value
        return None

    def set(self, key: str, value: str) -> None:
        for index, line in enumerate(self.body):
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith(";") or "=" not in line:
                continue
            current, _ = line.split("=", 1)
            if current == key:
                self.body[index] = f"{key}={value}"
                return
        insert_at = len(self.body)
        while insert_at > 0 and self.body[insert_at - 1].strip() == "":
            insert_at -= 1
        self.body.insert(insert_at, f"{key}={value}")

    def keys(self) -> list[str]:
        return [key for key, _ in self.entries]


@dataclass
class IniDocument:
    preamble: list[str] = field(default_factory=list)
    sections: list[IniSection] = field(default_factory=list)

    def section(self, name: str) -> IniSection | None:
        for section in self.sections:
            if section.name == name:
                return section
        return None

    def ensure(self, name: str) -> IniSection:
        found = self.section(name)
        if found is not None:
            return found
        section = IniSection(name=name)
        self.sections.append(section)
        return section

    def remove(self, name: str) -> None:
        self.sections = [section for section in self.sections if section.name != name]


def parse_ini(text: str) -> IniDocument:
    document = IniDocument()
    current: IniSection | None = None

    for raw in text.splitlines():
        stripped = raw.strip()
        if stripped.startswith("[") and stripped.endswith("]") and "=" not in stripped:
            current = IniSection(name=stripped[1:-1])
            document.sections.append(current)
            continue
        if current is None:
            document.preamble.append(raw)
        else:
            current.body.append(raw)
    return document


def dump_ini(document: IniDocument) -> str:
    lines: list[str] = list(document.preamble)
    for section in document.sections:
        lines.append(f"[{section.name}]")
        lines.extend(section.body)
    text = "\n".join(lines)
    if text and not text.endswith("\n"):
        text += "\n"
    return text
