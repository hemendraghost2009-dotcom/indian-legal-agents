"""Court-ready A4 PDF generator via headless Chrome from structured legal markdown."""

import html
import re
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional

from .krutidev import unicode_to_krutidev

CHROME_BIN = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
FONTS_DIR = Path(__file__).resolve().parent.parent / "fonts"
HTML_TO_PDF_BIN = Path(__file__).resolve().parent.parent / "tools" / "html_to_pdf"


def find_krutidev_ttf() -> Optional[Path]:
    """Return path to a Kruti Dev 010 .ttf/.otf file in fonts/ if present."""
    if not FONTS_DIR.exists():
        return None
    for p in FONTS_DIR.iterdir():
        if p.suffix.lower() in (".ttf", ".otf") and "kruti" in p.name.lower():
            return p
    return None


def _inline_to_html(text: str, use_kd_font: bool = False) -> str:
    """Convert inline **bold** and *italic* into HTML safely."""
    pattern = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")
    parts: List[str] = []
    pos = 0

    def render_segment(seg: str) -> str:
        if not use_kd_font:
            return html.escape(seg)
        # Split English runs vs Hindi runs
        eng_pattern = re.compile(r"([A-Za-z][A-Za-z0-9\-\./&,:() ]*[A-Za-z0-9\)]|[A-Za-z]{2,})")
        out = []
        p = 0
        for m in eng_pattern.finditer(seg):
            if m.start() > p:
                sub = seg[p:m.start()]
                if any("\u0900" <= c <= "\u097F" for c in sub):
                    out.append(f'<span class="kd">{html.escape(unicode_to_krutidev(sub))}</span>')
                else:
                    out.append(html.escape(sub))
            out.append(f'<span class="en">{html.escape(m.group(0))}</span>')
            p = m.end()
        if p < len(seg):
            sub = seg[p:]
            if any("\u0900" <= c <= "\u097F" for c in sub):
                out.append(f'<span class="kd">{html.escape(unicode_to_krutidev(sub))}</span>')
            else:
                out.append(html.escape(sub))
        return "".join(out)

    for m in pattern.finditer(text):
        if m.start() > pos:
            parts.append(render_segment(text[pos:m.start()]))
        chunk = m.group(0)
        if chunk.startswith("**") and chunk.endswith("**"):
            parts.append(f"<strong>{render_segment(chunk[2:-2])}</strong>")
        else:
            parts.append(f"<em>{render_segment(chunk[1:-1])}</em>")
        pos = m.end()
    if pos < len(text):
        parts.append(render_segment(text[pos:]))
    return "".join(parts)


def markdown_to_html(markdown_text: str, font_mode: str = "unicode", doc_title: str = "Legal Draft") -> tuple:
    """Convert structured legal markdown to print-ready HTML and report actual font used."""
    kd_ttf = find_krutidev_ttf() if font_mode == "krutidev10" else None
    use_kd = kd_ttf is not None

    font_face_css = ""
    if kd_ttf is not None:
        font_face_css = f"""
        @font-face {{
            font-family: 'KrutiDev010';
            src: url('file://{kd_ttf.as_posix()}');
        }}
        .kd {{ font-family: 'KrutiDev010', sans-serif; font-size: 14pt; }}
        .en {{ font-family: 'Times New Roman', serif; font-size: 12pt; }}
        """

    lines = markdown_text.replace("\r\n", "\n").split("\n")
    html_blocks: List[str] = []
    i = 0
    n = len(lines)

    while i < n:
        stripped = lines[i].strip()
        if stripped == "---PAGEBREAK---":
            html_blocks.append('<div class="page-break"></div>')
            i += 1
            continue
        if stripped == "---":
            i += 1
            continue

        if stripped.startswith("|") and "|" in stripped[1:]:
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                r = lines[i].strip()
                if re.match(r"^\|[\s:\-\|]+\|$", r):
                    i += 1
                    continue
                cells = [c.strip() for c in r.strip("|").split("|")]
                rows.append(cells)
                i += 1
            if rows:
                t_html = ["<table>"]
                for r_idx, row in enumerate(rows):
                    tag = "th" if r_idx == 0 else "td"
                    t_html.append("<tr>")
                    for cell in row:
                        cell_parts = [p.strip() for p in re.split(r"<br\s*/?>", cell)]
                        cell_rendered = "<br/>".join(_inline_to_html(p, use_kd) for p in cell_parts)
                        t_html.append(f"<{tag}>{cell_rendered}</{tag}>")
                    t_html.append("</tr>")
                t_html.append("</table>")
                html_blocks.append("".join(t_html))
            continue

        if not stripped:
            html_blocks.append('<div class="spacer"></div>')
            i += 1
            continue

        if stripped.startswith("[CENTER]"):
            html_blocks.append(f'<p class="center bold">{_inline_to_html(stripped[8:].strip(), use_kd)}</p>')
            i += 1
            continue
        if stripped.startswith("[RIGHT]"):
            html_blocks.append(f'<p class="right bold">{_inline_to_html(stripped[7:].strip(), use_kd)}</p>')
            i += 1
            continue
        if stripped.startswith("# "):
            html_blocks.append(f'<h1>{_inline_to_html(stripped[2:].strip(), use_kd)}</h1>')
            i += 1
            continue
        if stripped.startswith("## "):
            html_blocks.append(f'<h2>{_inline_to_html(stripped[3:].strip(), use_kd)}</h2>')
            i += 1
            continue
        if stripped.startswith("### "):
            html_blocks.append(f'<h3>{_inline_to_html(stripped[4:].strip(), use_kd)}</h3>')
            i += 1
            continue
        if stripped.startswith("#### "):
            html_blocks.append(f'<h4>{_inline_to_html(stripped[5:].strip(), use_kd)}</h4>')
            i += 1
            continue

        cls = ' class="center bold"' if stripped in ("बनाम", "VS", "v/s") else ""
        html_blocks.append(f"<p{cls}>{_inline_to_html(stripped, use_kd)}</p>")
        i += 1

    full_html = f"""<!DOCTYPE html>
<html lang="hi">
<head>
<meta charset="UTF-8">
<title>{html.escape(doc_title)}</title>
<style>
  @page {{
    size: A4;
    margin: 22mm 18mm 22mm 24mm;
  }}
  {font_face_css}
  body {{
    font-family: 'Kohinoor Devanagari', 'Arial Unicode MS', 'Times New Roman', serif;
    font-size: 12pt;
    line-height: 1.55;
    color: #111;
    margin: 0;
  }}
  h1 {{
    font-size: 14pt;
    text-align: center;
    text-decoration: underline;
    margin: 12px 0 10px 0;
  }}
  h2 {{
    font-size: 13pt;
    text-align: center;
    margin: 10px 0 8px 0;
  }}
  h3 {{
    font-size: 12pt;
    text-align: center;
    text-decoration: underline;
    margin: 10px 0 8px 0;
  }}
  h4 {{
    font-size: 12pt;
    text-decoration: underline;
    margin: 10px 0 6px 0;
  }}
  p {{
    margin: 0 0 8px 0;
    text-align: justify;
  }}
  p.center {{ text-align: center; }}
  p.right {{ text-align: right; }}
  p.bold {{ font-weight: bold; }}
  .spacer {{ height: 6px; }}
  .page-break {{ page-break-before: always; break-before: page; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 10px 0 12px 0;
    font-size: 11pt;
  }}
  th, td {{
    border: 1px solid #222;
    padding: 6px 8px;
    vertical-align: top;
    text-align: left;
  }}
  th {{
    background: #f2f2f2;
    font-weight: bold;
  }}
</style>
</head>
<body>
{''.join(html_blocks)}
</body>
</html>"""
    actual_mode = "krutidev10" if use_kd else "unicode_fallback" if font_mode == "krutidev10" else "unicode"
    return full_html, actual_mode


def markdown_to_pdf(markdown_text: str, output_path: str, font_mode: str = "unicode",
                    doc_title: str = "Legal Draft") -> dict:
    """Render structured legal markdown to A4 PDF using headless Chrome or native Swift fallback."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    html_str, actual_mode = markdown_to_html(markdown_text, font_mode=font_mode, doc_title=doc_title)

    with tempfile.NamedTemporaryFile("w", suffix=".html", encoding="utf-8", delete=False) as tf:
        tf.write(html_str)
        tmp_html = Path(tf.name)

    renderer_used = None
    chrome_err = ""
    try:
        if CHROME_BIN.exists():
            with tempfile.TemporaryDirectory() as chrome_profile:
                cmd = [
                    str(CHROME_BIN),
                    "--headless=new",
                    "--disable-gpu",
                    "--no-sandbox",
                    "--no-pdf-header-footer",
                    f"--user-data-dir={chrome_profile}",
                    f"--print-to-pdf={out.resolve()}",
                    f"file://{tmp_html.resolve()}",
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                if proc.returncode == 0 and out.exists() and out.stat().st_size > 100:
                    renderer_used = "chrome"
                else:
                    chrome_err = proc.stderr.strip()

        if renderer_used is None and HTML_TO_PDF_BIN.exists():
            proc2 = subprocess.run([str(HTML_TO_PDF_BIN), str(tmp_html.resolve()), str(out.resolve())],
                                   capture_output=True, text=True, timeout=60)
            if proc2.returncode == 0 and out.exists() and out.stat().st_size > 100:
                renderer_used = "macos_coretext"
            else:
                raise RuntimeError(f"PDF generation failed (Chrome: {chrome_err}; Native: {proc2.stderr.strip()})")

        if renderer_used is None:
            raise RuntimeError(f"No working PDF renderer available ({chrome_err})")
    finally:
        tmp_html.unlink(missing_ok=True)

    return {"path": str(out), "font_mode_used": actual_mode, "renderer": renderer_used}
