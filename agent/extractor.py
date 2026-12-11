"""Document extraction module supporting PDF (native + Apple Vision OCR), images, DOCX, and TXT."""

import json
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict, Any, List

from .krutidev import looks_like_krutidev, krutidev_to_unicode

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
PDF_EXTRACT_BIN = TOOLS_DIR / "pdf_extract"


def _extract_docx_text(path: Path) -> List[Dict[str, Any]]:
    """Extract paragraphs and table rows from a DOCX file."""
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    lines: List[str] = []
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return [{"page": 1, "method": "docx", "text": ""}]
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find("w:body", ns)
    if body is None:
        return [{"page": 1, "method": "docx", "text": ""}]

    for child in body:
        tag = child.tag.split("}")[-1]
        if tag == "p":
            texts = [t.text for t in child.findall(".//w:t", ns) if t.text]
            if texts:
                lines.append("".join(texts))
        elif tag == "tbl":
            for row in child.findall(".//w:tr", ns):
                cells = []
                for cell in row.findall(".//w:tc", ns):
                    cell_paras = []
                    for p in cell.findall(".//w:p", ns):
                        t_parts = [t.text for t in p.findall(".//w:t", ns) if t.text]
                        if t_parts:
                            cell_paras.append("".join(t_parts))
                    cells.append(" ".join(cell_paras))
                if any(cells):
                    lines.append(" | ".join(cells))
    return [{"page": 1, "method": "docx", "text": "\n".join(lines)}]


def extract_document(file_path: str, force_ocr: bool = False) -> Dict[str, Any]:
    """Extract text per page from PDF, image, DOCX, or plain text files."""
    path = Path(file_path)
    ext = path.suffix.lower()

    if ext in (".txt", ".md"):
        content = path.read_text(encoding="utf-8", errors="replace")
        pages = [{"page": 1, "method": "text", "text": content}]
    elif ext == ".docx":
        pages = _extract_docx_text(path)
    elif ext in (".pdf", ".png", ".jpg", ".jpeg", ".tiff", ".tif", ".heic", ".bmp"):
        cmd = [str(PDF_EXTRACT_BIN), str(path)]
        if force_ocr:
            cmd.append("--ocr")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"Extraction failed for {path.name}: {proc.stderr.strip()}")
        data = json.loads(proc.stdout)
        pages = data.get("pages", [])
    else:
        raise ValueError(f"Unsupported file format: {ext}")

    detected_krutidev = False
    processed_pages = []
    for p in pages:
        raw_text = p.get("text", "")
        if looks_like_krutidev(raw_text):
            detected_krutidev = True
            # Convert line-by-line while keeping pure English lines intact
            converted_lines = []
            for line in raw_text.splitlines():
                if looks_like_krutidev(line) or any(m in line for m in ("¼", "½", "fnukad", "izkFkhZ", "l soke", "ds ", "dks ", "gSA", "gSa")):
                    converted_lines.append(krutidev_to_unicode(line))
                else:
                    converted_lines.append(line)
            clean_text = "\n".join(converted_lines)
        else:
            clean_text = raw_text
        processed_pages.append({
            "page": p.get("page", 1),
            "method": p.get("method", "text"),
            "text": clean_text,
            "raw_text": raw_text,
        })

    full_text = "\n\n".join(f"--- Page {p['page']} ({p['method']}) ---\n{p['text']}" for p in processed_pages)
    return {
        "filename": path.name,
        "page_count": len(processed_pages),
        "detected_krutidev": detected_krutidev,
        "pages": processed_pages,
        "full_text": full_text,
    }
