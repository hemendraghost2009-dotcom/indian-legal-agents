# AI Agent: Indian Legal Document Generator

A local web application and Python AI drafting assistant specialising in Indian law, court applications, affidavits, notices, petitions, agreements, and SARFAESI proceedings—with native macOS PDF/OCR extraction, bidirectional **Kruti Dev 010** & **Unicode Hindi** support, and court-ready **DOCX** and **PDF** export.

## Features
- **Native PDF Text + Apple Vision OCR (`tools/pdf_extract`)**: Extracts text from digital PDFs and scanned PDFs/images (English & Hindi), auto-detecting legacy Kruti Dev 010 text layers.
- **Bidirectional Kruti Dev 010 ↔ Unicode Converter (`agent/krutidev.py`)**: Converts legacy Kruti Dev 010 text to readable Unicode Devanagari and exports `.docx` files formatted in `Kruti Dev 010` (with English acronyms preserved in `Times New Roman`).
- **8-Step Legal Drafting Engine (`agent/legal_engine.py`)**:
  - Works **offline** with structured SARFAESI Sec. 14 & general Indian legal templates, or with **Gemini API** (`GEMINI_API_KEY` env var or entered in the browser UI) for any Indian legal document.
  - Enforces strict no-fabrication rules, flags missing details & document discrepancies, and preserves sample template structure.
- **Court-Ready Exporters**:
  - **DOCX** (`agent/docx_builder.py`): Pure-Python OOXML generator supporting tables, page breaks, page numbers, Kruti Dev 010, and Unicode Hindi.
  - **PDF** (`agent/pdf_builder.py`): A4 court-margin PDF via Google Chrome headless. *(Tip: place `KrutiDev010.ttf` inside `fonts/` if you also want PDFs rendered in Kruti Dev 010 glyph encoding; otherwise PDFs render in crisp Unicode Devanagari.)*

## Run Locally
```bash
cd /Users/hemendra/.gemini/antigravity/scratch/indian-legal-agent
python3 server.py
```
Then open `http://127.0.0.1:8765` in your browser.

Optional Gemini API key:
```bash
export GEMINI_API_KEY="your-api-key"
python3 server.py
```

## Run Tests
```bash
python3 -m unittest discover -s tests -v
```
