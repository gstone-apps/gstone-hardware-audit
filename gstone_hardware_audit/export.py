# gStone Hardware Audit — household hardware inventory for insurance records.
# Copyright (C) 2026 Wayne Fletcher (gStone)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""CSV and printable HTML / PDF reports."""

from __future__ import annotations

import csv
import html
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from gstone_hardware_audit.inventory import (
    clean_text,
    flatten_tree,
    format_money,
    format_uk_date,
    parse_value,
    summary_counts,
    total_value,
    tree_groups,
)
from gstone_hardware_audit.storage import atomic_write_bytes

CSV_COLUMNS = (
    "machine",
    "category",
    "make",
    "model",
    "serial",
    "details",
    "room",
    "purchase_date",
    "value",
    "currency",
    "notes",
    "last_scanned",
)

CSV_HEADERS = (
    "Machine",
    "Category",
    "Make",
    "Model",
    "Serial Number",
    "Details",
    "Room",
    "Purchase Date",
    "Value",
    "Currency",
    "Notes",
    "Last Scanned",
)

FORMULA_PREFIXES = ("=", "+", "-", "@")
UNSAFE_FILENAME = re.compile(r'[\\/:*?"<>|]+')
DEFAULT_PDF_TITLE = "gStone Hardware Audit"
DEFAULT_PDF_FILENAME = "hardware-audit.pdf"


def csv_safe(value: object) -> str:
    text = "" if value is None else str(value)
    stripped = text.lstrip()
    if stripped.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def item_csv_row(item: dict[str, Any]) -> list[str]:
    row = []
    internal = item.get("placement") == "internal"
    for column in CSV_COLUMNS:
        value = item.get(column)
        if column == "value":
            amount = parse_value(value)
            text = "" if amount is None else (str(int(amount)) if amount == int(amount) else f"{amount:.2f}")
        elif column == "last_scanned":
            text = format_uk_date(value) or format_uk_date(item.get("last_seen"))
        elif column == "model" and internal:
            text = f"  {clean_text(value)}"
        else:
            text = clean_text(value)
        row.append(csv_safe(text))
    return row


def build_csv(items: Iterable[dict[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_HEADERS)
    for item in flatten_tree(list(items)):
        writer.writerow(item_csv_row(item))
    return buffer.getvalue()


def export_csv(path: Path, items: Iterable[dict[str, Any]]) -> None:
    atomic_write_bytes(path, build_csv(items).encode("utf-8"), mode=0o600)


def _html_cell(value: object) -> str:
    return html.escape("" if value is None else str(value))


def _html_row(item: dict[str, Any], internal: bool) -> str:
    value = parse_value(item.get("value"))
    value_text = "" if value is None else format_money(value, clean_text(item.get("currency")) or "£")
    make_model = " ".join(part for part in (clean_text(item.get("make")), clean_text(item.get("model"))) if part)
    css = "internal" if internal else "primary"
    scanned = format_uk_date(item.get("last_scanned")) or format_uk_date(item.get("last_seen"))
    return (
        f'<tr class="{css}">'
        f"<td>{_html_cell(item.get('machine'))}</td>"
        f"<td>{_html_cell(item.get('category'))}</td>"
        f"<td>{_html_cell(make_model)}</td>"
        f"<td>{_html_cell(item.get('serial'))}</td>"
        f"<td>{_html_cell(item.get('room'))}</td>"
        f"<td>{_html_cell(value_text)}</td>"
        f"<td>{_html_cell(scanned)}</td>"
        f"<td>{_html_cell(item.get('notes'))}</td>"
        "</tr>"
    )


def _machine_heading(item: dict[str, Any]) -> str:
    machine = clean_text(item.get("machine"))
    if not machine or machine.casefold() == "manual":
        return "Household items"
    return machine


def pdf_report_title(machine: object = "") -> str:
    name = clean_text(machine)
    if not name:
        return DEFAULT_PDF_TITLE
    return f"{DEFAULT_PDF_TITLE} — {name}"


def pdf_filename(machine: object = "") -> str:
    name = clean_text(machine)
    if not name:
        return DEFAULT_PDF_FILENAME
    safe = UNSAFE_FILENAME.sub("-", name).strip(" .")
    safe = re.sub(r"\s+", "-", safe) or "machine"
    return f"hardware-audit-{safe}.pdf"


def build_html_report(
    items: list[dict[str, Any]],
    generated: str | None = None,
    title: str | None = None,
) -> str:
    when = generated or datetime.now().strftime("%d %B %Y %H:%M")
    amount, currency = total_value(items)
    primary_count, internal_count = summary_counts(items)
    rows = []
    last_machine = None
    for parent, kids in tree_groups(items):
        heading = _machine_heading(parent)
        if heading != last_machine:
            rows.append(
                f'<tr class="group"><td colspan="8">{_html_cell(heading)}</td></tr>'
            )
            last_machine = heading
        rows.append(_html_row(parent, internal=False))
        for child in kids:
            rows.append(_html_row(child, internal=True))
    table_body = "\n".join(rows) or '<tr><td colspan="8">No items recorded.</td></tr>'
    total_line = format_money(amount, currency) if amount else "—"
    item_noun = "item" if primary_count == 1 else "items"
    title = clean_text(title) or DEFAULT_PDF_TITLE
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{_html_cell(title)}</title>
<style>
  body {{ font-family: "Noto Sans", "DejaVu Sans", sans-serif; color: #111; background: #fff; margin: 16px; }}
  h1 {{ font-size: 20pt; margin: 0 0 8px 0; }}
  p.meta {{ font-size: 11pt; margin: 4px 0; }}
  table {{ border-collapse: collapse; table-layout: fixed; width: 100%; margin-top: 12px; font-size: 9pt; }}
  th, td {{ border: 1px solid #222; padding: 5px 6px; text-align: left; vertical-align: top; word-wrap: break-word; }}
  th {{ background: #eee; font-size: 9pt; }}
  tr.primary td {{ font-weight: 600; }}
  tr.internal td {{ font-weight: 400; font-size: 8.5pt; color: #333; padding-left: 12px; }}
  tr.group td {{ background: #f3f3f3; font-weight: 700; font-size: 11pt; border-top: 2px solid #222; }}
  @media print {{
    body {{ margin: 12mm; }}
    th {{ background: #ddd; }}
  }}
</style>
</head>
<body>
<h1>{_html_cell(title)}</h1>
<p class="meta">Date generated: {_html_cell(when)}</p>
<p class="meta">Total items: {primary_count} {item_noun} ({internal_count} internal parts)</p>
<p class="meta">Total estimated value: {_html_cell(total_line)}</p>
<table>
<colgroup>
<col style="width: 14%">
<col style="width: 13%">
<col style="width: 18%">
<col style="width: 16%">
<col style="width: 11%">
<col style="width: 8%">
<col style="width: 10%">
<col style="width: 10%">
</colgroup>
<thead>
<tr>
<th>Machine</th>
<th>Category</th>
<th>Make / Model</th>
<th>Serial Number</th>
<th>Room</th>
<th>Value</th>
<th>Last Scanned</th>
<th>Notes</th>
</tr>
</thead>
<tbody>
{table_body}
</tbody>
</table>
</body>
</html>
"""


def export_html(path: Path, items: list[dict[str, Any]]) -> None:
    atomic_write_bytes(path, build_html_report(items).encode("utf-8"), mode=0o600)


def export_pdf(path: Path, items: list[dict[str, Any]], title: str | None = None) -> None:
    from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
    from PySide6.QtPrintSupport import QPrinter

    document = QTextDocument()
    document.setHtml(build_html_report(items, title=title))
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setPageOrientation(QPageLayout.Orientation.Landscape)
    document.print_(printer)
    try:
        path.chmod(0o600)
    except OSError:
        pass
