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

"""FAT32 USB stick check and the large-text prepare-a-stick PDF."""

from __future__ import annotations

import html
import os
import re
import subprocess
from pathlib import Path

GUIDE_DRAFT_NAME = "USB-STICK-GUIDE-DRAFT.md"
GUIDE_ASSET_NAME = "usb-stick-guide.md"
GUIDE_PDF_NAME = "gStone - How to prepare a USB stick.pdf"
FAT32_CANNOT_RUN_MESSAGE = (
    "This stick can't run programs.\n\n"
    "Would you like step-by-step instructions to fix it?"
)
GUIDE_MISSING_MESSAGE = (
    "The step-by-step USB stick instructions could not be found. "
    "Open gStone Hardware Audit and try again."
)
GUIDE_SAVE_FAILED_MESSAGE = (
    "The instructions could not be saved in your Downloads folder. "
    "Check that Downloads is available and try again."
)
GUIDE_SAVED_MESSAGE = (
    "The guide has been saved to your Downloads folder.\n\n"
    "{name}"
)
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_NUMBERED_RE = re.compile(r"^(\d+)\.\s+(.*)$")


class UsbStickGuideError(Exception):
    """Plain-English USB stick guide problem."""


def downloads_dir() -> Path:
    """The user's Downloads folder, from xdg-user-dir when it is available."""
    try:
        result = subprocess.run(
            ["xdg-user-dir", "DOWNLOAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        result = None
    if result is not None and result.returncode == 0:
        raw = (result.stdout or "").strip()
        if raw:
            path = Path(raw)
            if path != Path.home():
                return path
    return Path.home() / "Downloads"


def guide_pdf_path(folder: Path | None = None) -> Path:
    return (folder or downloads_dir()) / GUIDE_PDF_NAME


def _package_dir() -> Path:
    return Path(__file__).resolve().parent


def guide_markdown_candidates() -> list[Path]:
    package = _package_dir()
    paths = [
        package.parent / GUIDE_DRAFT_NAME,
        package / "assets" / GUIDE_ASSET_NAME,
        package / GUIDE_DRAFT_NAME,
    ]
    env = os.environ.get("GSTONE_USB_STICK_GUIDE", "").strip()
    if env:
        paths.insert(0, Path(env))
    appdir = os.environ.get("APPDIR", "").strip()
    if appdir:
        root = Path(appdir)
        paths.extend(
            [
                root / "opt" / "app" / "gstone_hardware_audit" / "assets" / GUIDE_ASSET_NAME,
                root / "opt" / "app" / GUIDE_DRAFT_NAME,
            ]
        )
    return paths


def find_guide_markdown() -> Path:
    for path in guide_markdown_candidates():
        try:
            if path.is_file():
                return path
        except OSError:
            continue
    raise UsbStickGuideError(GUIDE_MISSING_MESSAGE)


def load_guide_markdown(path: Path | None = None) -> str:
    source = Path(path) if path is not None else find_guide_markdown()
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise UsbStickGuideError(GUIDE_MISSING_MESSAGE) from exc
    if not text.strip():
        raise UsbStickGuideError(GUIDE_MISSING_MESSAGE)
    return text


def _inline_html(text: str) -> str:
    escaped = html.escape(text, quote=False)
    escaped = _CODE_RE.sub(r"<code>\1</code>", escaped)
    escaped = _BOLD_RE.sub(r"<b>\1</b>", escaped)
    return escaped


def markdown_to_html(markdown: str) -> str:
    """Turn the USB stick guide into large-text HTML, keeping the wording."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    paragraph: list[str] = []
    list_items: list[str] = []
    list_kind = ""
    in_disclaimer = False
    disclaimer_bits: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if not paragraph:
            return
        text = " ".join(part.strip() for part in paragraph if part.strip())
        paragraph = []
        if not text:
            return
        if text == "**Please read this first**":
            disclaimer_bits.append('<p class="disclaimer-title">Please read this first</p>')
            return
        target = disclaimer_bits if in_disclaimer else blocks
        css = ' class="disclaimer-text"' if in_disclaimer else ""
        target.append(f"<p{css}>{_inline_html(text)}</p>")

    def flush_list() -> None:
        nonlocal list_items, list_kind
        if not list_items:
            return
        tag = "ol" if list_kind == "ol" else "ul"
        css = ' class="disclaimer-text"' if in_disclaimer else ""
        items = "".join(f"<li>{item}</li>" for item in list_items)
        target = disclaimer_bits if in_disclaimer else blocks
        target.append(f"<{tag}{css}>{items}</{tag}>")
        list_items = []
        list_kind = ""

    def close_disclaimer() -> None:
        nonlocal in_disclaimer
        if not in_disclaimer:
            return
        flush_paragraph()
        flush_list()
        blocks.append('<div class="disclaimer">' + "".join(disclaimer_bits) + "</div>")
        disclaimer_bits.clear()
        in_disclaimer = False

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()
        if stripped == "**Please read this first**":
            flush_paragraph()
            flush_list()
            in_disclaimer = True
            disclaimer_bits.append('<p class="disclaimer-title">Please read this first</p>')
            continue
        if stripped == "---":
            flush_paragraph()
            flush_list()
            close_disclaimer()
            blocks.append("<hr>")
            continue
        if not stripped:
            flush_paragraph()
            flush_list()
            continue
        if stripped.startswith("# "):
            flush_paragraph()
            flush_list()
            close_disclaimer()
            blocks.append(f"<h1>{_inline_html(stripped[2:].strip())}</h1>")
            continue
        if stripped.startswith("## "):
            flush_paragraph()
            flush_list()
            close_disclaimer()
            blocks.append(f"<h2>{_inline_html(stripped[3:].strip())}</h2>")
            continue
        numbered = _NUMBERED_RE.match(stripped)
        if numbered:
            flush_paragraph()
            if list_kind and list_kind != "ol":
                flush_list()
            list_kind = "ol"
            list_items.append(_inline_html(numbered.group(2)))
            continue
        if stripped.startswith("- "):
            flush_paragraph()
            if list_kind and list_kind != "ul":
                flush_list()
            list_kind = "ul"
            list_items.append(_inline_html(stripped[2:]))
            continue
        flush_list()
        paragraph.append(stripped)

    flush_paragraph()
    flush_list()
    close_disclaimer()
    body = "\n".join(blocks)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>gStone: How to prepare a USB stick</title>
<style>
  body {{
    font-family: "Noto Sans", "DejaVu Sans", sans-serif;
    color: #111;
    background: #fff;
    font-size: 14pt;
    line-height: 1.4;
    margin: 16px;
  }}
  h1 {{ font-size: 20pt; margin: 0 0 12px 0; }}
  h2 {{ font-size: 16pt; margin: 16px 0 8px 0; }}
  p {{ font-size: 14pt; margin: 7px 0; }}
  li {{ font-size: 14pt; margin: 3px 0; }}
  code {{ font-size: 13pt; }}
  hr {{ border: none; border-top: 1px solid #444; margin: 14px 0; }}
  .disclaimer {{
    border: 2px solid #111;
    padding: 12px 14px;
    margin: 8px 0 16px 0;
    background: #fff4d6;
  }}
  .disclaimer-title {{
    font-size: 17pt;
    font-weight: 700;
    margin: 0 0 8px 0;
  }}
  .disclaimer-text, .disclaimer p, .disclaimer li {{
    font-size: 14pt;
    font-weight: 600;
  }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def build_guide_html(markdown: str | None = None) -> str:
    return markdown_to_html(markdown if markdown is not None else load_guide_markdown())


def export_guide_pdf(path: Path, markdown: str | None = None) -> None:
    from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
    from PySide6.QtPrintSupport import QPrinter

    document = QTextDocument()
    document.setHtml(build_guide_html(markdown))
    printer = QPrinter(QPrinter.PrinterMode.HighResolution)
    printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
    printer.setOutputFileName(str(path))
    printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    printer.setPageOrientation(QPageLayout.Orientation.Portrait)
    document.print_(printer)
    try:
        path.chmod(0o644)
    except OSError:
        pass


def save_guide_pdf_to_downloads(
    *,
    downloads: Path | None = None,
    markdown: str | None = None,
) -> Path:
    folder = Path(downloads) if downloads is not None else downloads_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UsbStickGuideError(GUIDE_SAVE_FAILED_MESSAGE) from exc
    path = guide_pdf_path(folder)
    try:
        export_guide_pdf(path, markdown=markdown)
    except UsbStickGuideError:
        raise
    except Exception as exc:
        raise UsbStickGuideError(GUIDE_SAVE_FAILED_MESSAGE) from exc
    if not path.is_file() or path.stat().st_size <= 0:
        raise UsbStickGuideError(GUIDE_SAVE_FAILED_MESSAGE)
    return path


def open_guide_pdf(path: Path) -> bool:
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve()))))
