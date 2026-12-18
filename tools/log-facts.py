#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright 2026 thebcd69 (BCD)
# BCD Material: additional terms under GPL-3.0 section 7 apply; see LICENSE-BCD.md.
"""Read the opt-in [trace] block appended by BCD's Send Log action.

The parser is deliberately tolerant of ordinary log lines around the block and
of a final, partially-written CSV row.  It only reports data carried by the
trace; it does not infer readings that the device did not provide.
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any

_COLUMNS = ("t", "fps", "ms", "worst", "cpu", "top", "mem", "free",
            "swap", "jit", "th", "lp", "batt")
_FLOATS = {"fps", "ms", "worst", "cpu", "top"}
_INTS = {"t", "mem", "free", "swap", "jit", "th", "lp", "batt"}


def _header_fields(line: str) -> dict[str, str] | None:
    """Parse '[trace] begin v1 key=value ...' without treating CSV commas as separators."""
    marker = "[trace] begin "
    if not line.startswith(marker):
        return None
    body = line[len(marker):].strip()
    fields: dict[str, str] = {}
    parts = body.split()
    if not parts or parts[0] != "v1":
        return None
    fields["version"] = parts[0]
    for part in parts[1:]:
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        if key and value:
            fields[key] = value
    # The begin marker carries the same metadata as the file header, plus rows
    # and optionally dropped.  Require enough identifying information to avoid
    # mistaking an unrelated log line for a trace.
    if "start" not in fields or "date" not in fields or "rows" not in fields:
        return None
    try:
        fields["rows"] = str(max(0, int(fields["rows"])))
    except ValueError:
        return None
    return fields


def _parse_row(line: str) -> dict[str, Any] | None:
    """Parse one complete 13-column CSV sample; ignore malformed/truncated rows."""
    try:
        cells = next(csv.reader([line], strict=True))
    except (csv.Error, StopIteration):
        return None
    if len(cells) != len(_COLUMNS):
        return None
    result: dict[str, Any] = {}
    try:
        for key, raw in zip(_COLUMNS, cells):
            value = raw.strip()
            if value == "":
                result[key] = None
            elif key in _FLOATS:
                number = float(value)
                if not (number == number and abs(number) != float("inf")):
                    return None
                result[key] = number
            elif key in _INTS:
                result[key] = int(value)
            else:
                return None
    except (TypeError, ValueError, OverflowError):
        return None
    if result["t"] is None or result["t"] < 0:
        return None
    return result


def parse_trace(lines: list[str] | tuple[str, ...]) -> tuple[dict[str, str] | None, list[dict[str, Any]]]:
    """Return trace metadata and valid rows from a log's appended trace block.

    Non-trace log lines, the begin/end delimiters, and malformed rows are
    ignored.  Only the first complete trace block is read.
    """
    header: dict[str, str] | None = None
    rows: list[dict[str, Any]] = []
    inside = False
    for raw in lines:
        line = str(raw).rstrip("\r\n")
        if line.startswith("[trace] begin "):
            if header is not None:
                break
            header = _header_fields(line)
            inside = header is not None
            continue
        if not inside:
            continue
        if line == "[trace] end":
            break
        prefix = "[trace] "
        if not line.startswith(prefix):
            continue
        row = _parse_row(line[len(prefix):])
        if row is not None:
            rows.append(row)
    if header is None:
        return None, []
    return header, rows


def trace_words(header: dict[str, str], rows: list[dict[str, Any]]) -> str:
    """Produce a compact human-readable summary of a parsed trace."""
    if not rows:
        return "No performance trace samples."
    last_t = max((r.get("t") or 0) for r in rows)
    minutes = int((last_t / 60.0) + 0.5)
    duration = f"{minutes} min" if minutes >= 2 else f"{last_t} sec"

    fps = [r["fps"] for r in rows if isinstance(r.get("fps"), (int, float)) and r["fps"] > 0]
    memories = [r["mem"] for r in rows if isinstance(r.get("mem"), int)]
    jit = [r["jit"] for r in rows if isinstance(r.get("jit"), int)]
    parts = [duration]
    if fps:
        parts.append(f"fps avg {sum(fps) / len(fps):.0f}")
    if memories:
        parts.append(f"memory peak {max(memories)} MB")
    if jit:
        total = header.get("jit_total")
        if total is not None:
            parts.append(f"JIT pool peak {max(jit)} of {total} MB")
        else:
            parts.append(f"JIT pool peak {max(jit)} MB")
    return "; ".join(parts)


__all__ = ["parse_trace", "trace_words"]
