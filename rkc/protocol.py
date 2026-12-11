"""Parsing bas niveau des frames Apex : lignes `sujet|verbe|valeur` et grid HTML."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from dataclasses import dataclass, field

from .util import clean_text

_START_RE = re.compile(r"^[A-Za-z0-9_]+\|")
_CELL_RE = re.compile(r"^r(\d+)c(\d+)$")
_ROW_RE = re.compile(r"^r(\d+)$")
_COL_ID_RE = re.compile(r"c(\d+)$")
_ROW_ID_RE = re.compile(r"^r(\d+)$")


@dataclass
class Msg:
    subject: str
    key: str
    value: str


def parse_frame(text: str) -> list[Msg]:
    """Découpe une frame en messages. Les lignes qui ne ressemblent pas à `sujet|...`
    (HTML multi-lignes du grid par exemple) sont rattachées à la valeur précédente."""
    out: list[Msg] = []
    for line in text.replace("\r", "").split("\n"):
        if not line:
            continue
        if _START_RE.match(line) or not out:
            parts = line.split("|", 2)
            if len(parts) < 2:
                continue
            out.append(Msg(parts[0], parts[1], parts[2] if len(parts) > 2 else ""))
        else:
            out[-1].value += "\n" + line
    return out


def parse_subject(subject: str) -> tuple[str, str | None] | None:
    """'r123c4' -> ('123', '4') ; 'r123' -> ('123', None) ; autre -> None."""
    m = _CELL_RE.match(subject)
    if m:
        return m.group(1), m.group(2)
    m = _ROW_RE.match(subject)
    if m:
        return m.group(1), None
    return None


@dataclass
class GridRow:
    row: str
    cells: dict[str, str] = field(default_factory=dict)  # col id ('4') -> texte


@dataclass
class Grid:
    columns: dict[str, str] = field(default_factory=dict)  # col id -> data-type
    rows: list[GridRow] = field(default_factory=list)


class _GridHTML(HTMLParser):
    """Extrait lignes/cellules d'un <tbody> sans dépendance externe (tolère HTML mal fermé)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[dict] = []
        self._row: dict | None = None
        self._cell: dict | None = None

    def _close_cell(self) -> None:
        if self._cell is not None and self._row is not None:
            self._cell["text"] = clean_text(" ".join(self._cell["text"]))
            self._row["cells"].append(self._cell)
        self._cell = None

    def _close_row(self) -> None:
        self._close_cell()
        if self._row is not None:
            self.rows.append(self._row)
        self._row = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._close_row()
            self._row = {"id": a.get("data-id") or "", "class": a.get("class") or "", "cells": []}
        elif tag in ("td", "th"):
            if self._row is None:
                self._row = {"id": "", "class": "", "cells": []}
            self._close_cell()
            self._cell = {"id": a.get("data-id") or "", "type": a.get("data-type"),
                          "child_ids": [], "text": []}
        elif self._cell is not None and a.get("data-id"):
            self._cell["child_ids"].append(a["data-id"])

    def handle_endtag(self, tag):
        if tag == "tr":
            self._close_row()
        elif tag in ("td", "th"):
            self._close_cell()

    def handle_data(self, data):
        if self._cell is not None:
            self._cell["text"].append(data)

    def finish(self) -> list[dict]:
        self._close_row()
        return self.rows


def parse_grid(html_text: str) -> Grid:
    """Parse le <tbody> du grid. La map colonne -> data-type vient de la ligne d'en-tête."""
    grid = Grid()
    parser = _GridHTML()
    parser.feed(html_text)
    parser.close()
    header_ids: list[str] = []
    for r in parser.finish():
        is_head = r["id"] == "r0" or "head" in r["class"].split()
        if is_head:
            for idx, c in enumerate(r["cells"]):
                m = _COL_ID_RE.search(c["id"])
                col = m.group(1) if m else str(idx)
                header_ids.append(col)
                if c["type"]:
                    grid.columns[col] = c["type"]
            continue
        m = _ROW_ID_RE.match(r["id"])
        if not m:
            continue
        row = GridRow(m.group(1))
        for idx, c in enumerate(r["cells"]):
            col = None
            m2 = _COL_ID_RE.search(c["id"])
            if m2:
                col = m2.group(1)
            else:  # `no` : le data-id est sur un div enfant
                for cid in c["child_ids"]:
                    m3 = _COL_ID_RE.search(cid)
                    if m3:
                        col = m3.group(1)
                        break
            if col is None and idx < len(header_ids):
                col = header_ids[idx]
            if col is not None:
                row.cells[col] = c["text"]
        grid.rows.append(row)
    return grid
