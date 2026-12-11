"""Pure-Python OOXML (.docx) generator supporting Unicode Hindi, English, and Kruti Dev 010."""

import re
import zipfile
from pathlib import Path
from typing import List, Tuple
from xml.sax.saxutils import escape

from .krutidev import unicode_to_krutidev

CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
</Types>
"""

RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

DOCUMENT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
</Relationships>
"""

STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Mangal"/>
        <w:sz w:val="24"/>
        <w:szCs w:val="24"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:spacing w:after="120" w:line="320" w:lineRule="auto"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
</w:styles>
"""

FOOTER_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:p>
    <w:pPr>
      <w:jc w:val="right"/>
    </w:pPr>
    <w:fldSimple w:instr="PAGE"/>
  </w:p>
</w:ftr>
"""


def _split_inline_formatting(text: str) -> List[Tuple[str, bool, bool]]:
    """Split text into (segment, is_bold, is_italic) tuples for **bold** and *italic*."""
    tokens: List[Tuple[str, bool, bool]] = []
    pattern = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*)")
    pos = 0
    for m in pattern.finditer(text):
        if m.start() > pos:
            tokens.append((text[pos:m.start()], False, False))
        chunk = m.group(0)
        if chunk.startswith("**") and chunk.endswith("**"):
            tokens.append((chunk[2:-2], True, False))
        else:
            tokens.append((chunk[1:-1], False, True))
        pos = m.end()
    if pos < len(text):
        tokens.append((text[pos:], False, False))
    return tokens or [("", False, False)]


def _split_script_runs(text: str) -> List[Tuple[str, bool]]:
    """Split text into (substring, is_hindi) so English acronyms stay in Times New Roman."""
    # Group contiguous English letters/codes separately from Devanagari runs
    pattern = re.compile(r"([\u0900-\u097F][^\x00-\x7F]*|[\u0900-\u097F\s।,“”‘’\(\)\-/,.:0-9]+(?<=[\u0900-\u097F]))")
    # Simpler reliable split: split out ASCII alphabetic runs of >=2 chars or English phrases
    eng_pattern = re.compile(r"([A-Za-z][A-Za-z0-9\-\./&,:() ]*[A-Za-z0-9\)]|[A-Za-z]{2,})")
    runs: List[Tuple[str, bool]] = []
    pos = 0
    for m in eng_pattern.finditer(text):
        if m.start() > pos:
            runs.append((text[pos:m.start()], True))
        runs.append((m.group(0), False))
        pos = m.end()
    if pos < len(text):
        runs.append((text[pos:], True))
    return runs


def _build_run_xml(text: str, font_mode: str, bold: bool = False, italic: bool = False,
                   underline: bool = False, size_half_pts: int = 24) -> str:
    if not text:
        return ""

    def make_r(subtext: str, font_ascii: str, font_cs: str, sz: int) -> str:
        rpr = [f'<w:rFonts w:ascii="{font_ascii}" w:hAnsi="{font_ascii}" w:cs="{font_cs}"/>']
        if bold:
            rpr.append("<w:b/><w:bCs/>")
        if italic:
            rpr.append("<w:i/><w:iCs/>")
        if underline:
            rpr.append('<w:u w:val="single"/>')
        rpr.append(f'<w:sz w:val="{sz}"/><w:szCs w:val="{sz}"/>')
        safe = escape(subtext)
        return f'<w:r><w:rPr>{"".join(rpr)}</w:rPr><w:t xml:space="preserve">{safe}</w:t></w:r>'

    if font_mode == "krutidev10":
        xml_parts = []
        for seg, is_hindi in _split_script_runs(text):
            has_deva = any("\u0900" <= c <= "\u097F" for c in seg)
            if has_deva:
                kd_seg = unicode_to_krutidev(seg)
                # Kruti Dev 010 typically looks best 2pt larger than Times New Roman (14pt vs 12pt)
                kd_sz = size_half_pts + 4
                xml_parts.append(make_r(kd_seg, "Kruti Dev 010", "Kruti Dev 010", kd_sz))
            else:
                xml_parts.append(make_r(seg, "Times New Roman", "Times New Roman", size_half_pts))
        return "".join(xml_parts)
    else:
        return make_r(text, "Times New Roman", "Mangal", size_half_pts)


def _build_paragraph_xml(text: str, font_mode: str, align: str = "both", bold: bool = False,
                         underline: bool = False, size_half_pts: int = 24,
                         space_before: int = 0, space_after: int = 120) -> str:
    ppr = (
        f'<w:pPr><w:spacing w:before="{space_before}" w:after="{space_after}" w:line="320" w:lineRule="auto"/>'
        f'<w:jc w:val="{align}"/></w:pPr>'
    )
    runs = []
    for seg, seg_bold, seg_italic in _split_inline_formatting(text):
        runs.append(
            _build_run_xml(
                seg,
                font_mode=font_mode,
                bold=(bold or seg_bold),
                italic=seg_italic,
                underline=underline,
                size_half_pts=size_half_pts,
            )
        )
    return f"<w:p>{ppr}{''.join(runs)}</w:p>"


def _build_table_xml(rows: List[List[str]], font_mode: str) -> str:
    if not rows:
        return ""
    col_count = max(len(r) for r in rows)
    total_twips = 9360  # ~6.5 inches on A4 with margins
    col_w = total_twips // max(1, col_count)

    tbl_pr = (
        '<w:tblPr>'
        '<w:tblW w:w="9360" w:type="dxa"/>'
        '<w:tblBorders>'
        '<w:top w:val="single" w:sz="6" w:space="0" w:color="222222"/>'
        '<w:left w:val="single" w:sz="6" w:space="0" w:color="222222"/>'
        '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="222222"/>'
        '<w:right w:val="single" w:sz="6" w:space="0" w:color="222222"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="444444"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="444444"/>'
        '</w:tblBorders>'
        '<w:tblCellMar>'
        '<w:top w:w="80" w:type="dxa"/><w:left w:w="100" w:type="dxa"/>'
        '<w:bottom w:w="80" w:type="dxa"/><w:right w:w="100" w:type="dxa"/>'
        '</w:tblCellMar>'
        '</w:tblPr>'
    )
    grid = "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{col_w}"/>' for _ in range(col_count)) + "</w:tblGrid>"

    tr_xml = []
    for r_idx, row in enumerate(rows):
        tcs = []
        for c_idx in range(col_count):
            cell_text = row[c_idx] if c_idx < len(row) else ""
            # Replace <br> with newlines
            cell_lines = [ln.strip() for ln in re.split(r"<br\s*/?>", cell_text)]
            paras = "".join(
                _build_paragraph_xml(
                    ln,
                    font_mode=font_mode,
                    align="left",
                    bold=(r_idx == 0),
                    size_half_pts=22,
                    space_after=40,
                )
                for ln in (cell_lines or [""])
            )
            shd = '<w:shd w:val="clear" w:color="auto" w:fill="F2F2F2"/>' if r_idx == 0 else ""
            tcs.append(
                f'<w:tc><w:tcPr><w:tcW w:w="{col_w}" w:type="dxa"/>{shd}</w:tcPr>{paras}</w:tc>'
            )
        tr_xml.append(f"<w:tr>{''.join(tcs)}</w:tr>")
    return f"<w:tbl>{tbl_pr}{grid}{''.join(tr_xml)}</w:tbl>"


def markdown_to_docx(markdown_text: str, output_path: str, font_mode: str = "unicode") -> str:
    """Convert structured legal draft markdown into a court-formatted DOCX file."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    lines = markdown_text.replace("\r\n", "\n").split("\n")
    body_elements: List[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].rstrip()
        stripped = line.strip()

        if stripped == "---PAGEBREAK---":
            body_elements.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
            i += 1
            continue

        if stripped == "---":
            i += 1
            continue

        # Markdown table detection
        if stripped.startswith("|") and "|" in stripped[1:]:
            table_rows: List[List[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                row_str = lines[i].strip()
                # Skip separator row like | :--- | :--- |
                if re.match(r"^\|[\s:\-\|]+\|$", row_str):
                    i += 1
                    continue
                cells = [c.strip() for c in row_str.strip("|").split("|")]
                table_rows.append(cells)
                i += 1
            body_elements.append(_build_table_xml(table_rows, font_mode=font_mode))
            body_elements.append(_build_paragraph_xml("", font_mode=font_mode, space_after=60))
            continue

        if not stripped:
            body_elements.append(_build_paragraph_xml("", font_mode=font_mode, space_after=40))
            i += 1
            continue

        # Special markers for alignment
        if stripped.startswith("[CENTER]"):
            content = stripped[len("[CENTER]"):].strip()
            body_elements.append(
                _build_paragraph_xml(content, font_mode=font_mode, align="center", bold=True, space_after=80)
            )
            i += 1
            continue

        if stripped.startswith("[RIGHT]"):
            content = stripped[len("[RIGHT]"):].strip()
            body_elements.append(
                _build_paragraph_xml(content, font_mode=font_mode, align="right", bold=True, space_after=80)
            )
            i += 1
            continue

        # Headings
        if stripped.startswith("# "):
            body_elements.append(
                _build_paragraph_xml(stripped[2:].strip(), font_mode=font_mode, align="center",
                                     bold=True, underline=True, size_half_pts=28, space_before=120, space_after=140)
            )
            i += 1
            continue
        if stripped.startswith("## "):
            body_elements.append(
                _build_paragraph_xml(stripped[3:].strip(), font_mode=font_mode, align="center",
                                     bold=True, size_half_pts=26, space_before=100, space_after=100)
            )
            i += 1
            continue
        if stripped.startswith("### "):
            body_elements.append(
                _build_paragraph_xml(stripped[4:].strip(), font_mode=font_mode, align="center",
                                     bold=True, underline=True, size_half_pts=24, space_before=100, space_after=100)
            )
            i += 1
            continue
        if stripped.startswith("#### "):
            body_elements.append(
                _build_paragraph_xml(stripped[5:].strip(), font_mode=font_mode, align="left",
                                     bold=True, underline=True, size_half_pts=24, space_before=80, space_after=80)
            )
            i += 1
            continue

        # Regular paragraph
        align = "center" if stripped in ("बनाम", "VS", "v/s") else "both"
        body_elements.append(_build_paragraph_xml(stripped, font_mode=font_mode, align=align, space_after=100))
        i += 1

    sect_pr = (
        '<w:sectPr>'
        '<w:footerReference w:type="default" r:id="rId2"/>'
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1080" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>'
        '</w:sectPr>'
    )

    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<w:body>{"".join(body_elements)}{sect_pr}</w:body>'
        '</w:document>'
    )

    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES_XML)
        zf.writestr("_rels/.rels", RELS_XML)
        zf.writestr("word/_rels/document.xml.rels", DOCUMENT_RELS_XML)
        zf.writestr("word/styles.xml", STYLES_XML)
        zf.writestr("word/footer1.xml", FOOTER_XML)
        zf.writestr("word/document.xml", document_xml.encode("utf-8"))

    return str(out)
