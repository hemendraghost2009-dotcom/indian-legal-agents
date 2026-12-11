"""Isolated per-client Case Management backed by SQLite + per-case directories.

Enforces:
- Unique opaque Case IDs (`case_<12-hex>`) and secure URLs (`/cases/<case_id>`).
- Zero confidential client info (names, loan nos, etc.) in Case IDs or URLs.
- Strict server-side ownership checks on every read, edit, delete, generate, and download.
- Separate per-case documents and chronological history.
"""

import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .db import CASES_FILES_DIR, get_connection, init_db
from .docx_builder import markdown_to_docx
from .legal_engine import generate_legal_draft
from .pdf_builder import markdown_to_pdf

VALID_STATUSES = ("draft", "in_review", "ready_for_filing", "filed", "archived")


class CaseNotFoundError(Exception):
    pass


class CaseForbiddenError(Exception):
    pass


def _validate_case_id(case_id: str) -> str:
    cid = (case_id or "").strip()
    if not re.fullmatch(r"case_[a-f0-9]{12}", cid):
        raise CaseNotFoundError("Invalid Case ID.")
    return cid


def _validate_doc_id(doc_id: str) -> str:
    did = (doc_id or "").strip()
    if not re.fullmatch(r"doc_[a-f0-9]{12}", did):
        raise CaseNotFoundError("Invalid Document ID.")
    return did


def _case_dir(case_id: str) -> Path:
    d = (CASES_FILES_DIR / case_id).resolve()
    if d.parent != CASES_FILES_DIR.resolve():
        raise CaseForbiddenError("Invalid case path.")
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def _extract_indexes(case_form: Dict[str, Any]) -> Tuple[str, str, str]:
    client_name = str(case_form.get("client_name") or case_form.get("opposite_party_name") or "").strip()
    loan_no = str(case_form.get("loan_account_no") or "").strip()
    court = " ".join(
        p for p in [str(case_form.get("court_name") or "").strip(), str(case_form.get("district_state") or "").strip()] if p
    )
    return client_name, loan_no, court


def _assert_case_access(conn: Any, case_id: str, owner_user_id: str) -> Any:
    cid = _validate_case_id(case_id)
    row = conn.execute("SELECT * FROM cases WHERE case_id = ?", (cid,)).fetchone()
    if not row:
        raise CaseNotFoundError(f"Case {cid} not found.")
    if row["owner_user_id"] != owner_user_id:
        raise CaseForbiddenError("Access denied: you are not authorised to access this case.")
    return row


def _record_history(
    conn: Any,
    case_id: str,
    owner_user_id: str,
    action: str,
    summary: str,
    snapshot: Optional[Dict[str, Any]] = None,
) -> None:
    hid = f"hist_{secrets.token_hex(6)}"
    now = int(time.time())
    conn.execute(
        """
        INSERT INTO case_history (history_id, case_id, owner_user_id, action, summary, snapshot_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (hid, case_id, owner_user_id, action, summary, json.dumps(snapshot or {}, ensure_ascii=False), now),
    )


def _format_case_detail(conn: Any, row: Any) -> Dict[str, Any]:
    cid = row["case_id"]
    docs = conn.execute(
        """
        SELECT doc_id, case_id, kind, display_name, mime_type, font_mode, created_at
        FROM case_documents
        WHERE case_id = ? AND owner_user_id = ?
        ORDER BY created_at DESC
        """,
        (cid, row["owner_user_id"]),
    ).fetchall()
    history = conn.execute(
        """
        SELECT history_id, action, summary, created_at
        FROM case_history
        WHERE case_id = ? AND owner_user_id = ?
        ORDER BY created_at DESC
        LIMIT 100
        """,
        (cid, row["owner_user_id"]),
    ).fetchall()

    try:
        case_form = json.loads(row["case_form_json"] or "{}")
    except Exception:
        case_form = {}
    try:
        analysis = json.loads(row["last_analysis_json"] or "{}")
    except Exception:
        analysis = {}

    return {
        "case_id": cid,
        "case_url": f"/cases/{cid}",
        "doc_type": row["doc_type"],
        "template_id": row["template_id"],
        "language": row["language"],
        "font_mode": row["font_mode"],
        "leave_physical_dates_blank": bool(row["leave_physical_dates_blank"]),
        "status": row["status"],
        "client_name": row["client_name_index"],
        "loan_account_no": row["loan_no_index"],
        "court": row["court_index"],
        "case_form": case_form,
        "last_generated_draft": row["last_generated_draft"],
        "last_analysis": analysis,
        "documents": [
            {
                "doc_id": d["doc_id"],
                "kind": d["kind"],
                "display_name": d["display_name"],
                "mime_type": d["mime_type"],
                "font_mode": d["font_mode"],
                "download_url": f"/api/cases/{cid}/download/{d['doc_id']}",
                "created_at": d["created_at"],
            }
            for d in docs
        ],
        "history": [
            {
                "history_id": h["history_id"],
                "action": h["action"],
                "summary": h["summary"],
                "created_at": h["created_at"],
            }
            for h in history
        ],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def create_case(
    owner_user_id: str,
    doc_type: str = "sarfaesi_14",
    template_id: str = "",
    language: str = "formal_hindi",
    font_mode: str = "krutidev10",
    leave_physical_dates_blank: bool = True,
    status: str = "draft",
    case_form: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Create a new isolated client case with a unique opaque Case ID & URL."""
    init_db()
    case_id = f"case_{secrets.token_hex(6)}"
    now = int(time.time())
    form = dict(case_form or {})
    st = status if status in VALID_STATUSES else "draft"
    client_idx, loan_idx, court_idx = _extract_indexes(form)

    _case_dir(case_id)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO cases (
                case_id, owner_user_id, doc_type, template_id, language, font_mode,
                leave_physical_dates_blank, status, client_name_index, loan_no_index,
                court_index, case_form_json, last_generated_draft, last_analysis_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', '{}', ?, ?)
            """,
            (
                case_id,
                owner_user_id,
                doc_type or "sarfaesi_14",
                template_id or "",
                language or "formal_hindi",
                font_mode or "krutidev10",
                1 if leave_physical_dates_blank else 0,
                st,
                client_idx,
                loan_idx,
                court_idx,
                json.dumps(form, ensure_ascii=False),
                now,
                now,
            ),
        )
        _record_history(
            conn,
            case_id,
            owner_user_id,
            "created",
            f"Case created ({doc_type or 'sarfaesi_14'})",
            {"doc_type": doc_type, "status": st},
        )
        conn.commit()
        row = _assert_case_access(conn, case_id, owner_user_id)
        return _format_case_detail(conn, row)


def list_cases(
    owner_user_id: str,
    query: str = "",
    doc_type: str = "",
    status: str = "",
    sort: str = "updated_desc",
) -> Dict[str, Any]:
    """List cases owned by `owner_user_id` with search, filtering, and dashboard stats."""
    init_db()
    order_sql = {
        "updated_desc": "c.updated_at DESC",
        "updated_asc": "c.updated_at ASC",
        "created_desc": "c.created_at DESC",
    }.get(sort, "c.updated_at DESC")

    with get_connection() as conn:
        # Summary counts across all cases owned by this user
        stat_rows = conn.execute(
            "SELECT status, COUNT(*) as cnt FROM cases WHERE owner_user_id = ? GROUP BY status",
            (owner_user_id,),
        ).fetchall()
        stats = {s: 0 for s in VALID_STATUSES}
        total = 0
        for sr in stat_rows:
            stats[sr["status"]] = sr["cnt"]
            total += sr["cnt"]
        stats["total"] = total

        where = ["c.owner_user_id = ?"]
        params: List[Any] = [owner_user_id]
        if doc_type and doc_type != "all":
            where.append("c.doc_type = ?")
            params.append(doc_type)
        if status and status != "all":
            where.append("c.status = ?")
            params.append(status)

        q = (query or "").strip()
        if q:
            like = f"%{q}%"
            where.append(
                "(c.case_id LIKE ? OR c.client_name_index LIKE ? OR c.loan_no_index LIKE ? OR c.court_index LIKE ? OR c.case_form_json LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        sql = f"""
            SELECT c.case_id, c.doc_type, c.template_id, c.language, c.font_mode, c.status,
                   c.client_name_index, c.loan_no_index, c.court_index, c.created_at, c.updated_at,
                   (SELECT COUNT(*) FROM case_documents d WHERE d.case_id = c.case_id) AS doc_count
            FROM cases c
            WHERE {' AND '.join(where)}
            ORDER BY {order_sql}
        """
        rows = conn.execute(sql, params).fetchall()

    items = [
        {
            "case_id": r["case_id"],
            "case_url": f"/cases/{r['case_id']}",
            "doc_type": r["doc_type"],
            "template_id": r["template_id"],
            "language": r["language"],
            "font_mode": r["font_mode"],
            "status": r["status"],
            "client_name": r["client_name_index"] or "(Unnamed Client)",
            "loan_account_no": r["loan_no_index"] or "—",
            "court": r["court_index"] or "—",
            "doc_count": r["doc_count"],
            "created_at": r["created_at"],
            "updated_at": r["updated_at"],
        }
        for r in rows
    ]
    return {"cases": items, "stats": stats}


def get_case(case_id: str, owner_user_id: str) -> Dict[str, Any]:
    """Fetch a single isolated case if owned by `owner_user_id`."""
    init_db()
    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        return _format_case_detail(conn, row)


def update_case(
    case_id: str,
    owner_user_id: str,
    updates: Dict[str, Any],
) -> Dict[str, Any]:
    """Edit an existing case strictly owned by `owner_user_id`."""
    init_db()
    now = int(time.time())
    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        doc_type = updates.get("doc_type", row["doc_type"])
        template_id = updates.get("template_id", row["template_id"])
        language = updates.get("language", row["language"])
        font_mode = updates.get("font_mode", row["font_mode"])
        leave_blank = (
            (1 if updates["leave_physical_dates_blank"] else 0)
            if "leave_physical_dates_blank" in updates
            else row["leave_physical_dates_blank"]
        )
        status = updates.get("status", row["status"])
        if status not in VALID_STATUSES:
            status = row["status"]

        if "case_form" in updates and isinstance(updates["case_form"], dict):
            form = updates["case_form"]
        else:
            form = json.loads(row["case_form_json"] or "{}")

        client_idx, loan_idx, court_idx = _extract_indexes(form)
        last_draft = updates.get("last_generated_draft", row["last_generated_draft"])

        conn.execute(
            """
            UPDATE cases
            SET doc_type = ?, template_id = ?, language = ?, font_mode = ?,
                leave_physical_dates_blank = ?, status = ?,
                client_name_index = ?, loan_no_index = ?, court_index = ?,
                case_form_json = ?, last_generated_draft = ?, updated_at = ?
            WHERE case_id = ? AND owner_user_id = ?
            """,
            (
                doc_type,
                template_id,
                language,
                font_mode,
                leave_blank,
                status,
                client_idx,
                loan_idx,
                court_idx,
                json.dumps(form, ensure_ascii=False),
                last_draft,
                now,
                row["case_id"],
                owner_user_id,
            ),
        )
        summary = f"Case updated (status: {status})"
        _record_history(conn, row["case_id"], owner_user_id, "updated", summary, {"status": status})
        conn.commit()
        updated_row = _assert_case_access(conn, row["case_id"], owner_user_id)
        return _format_case_detail(conn, updated_row)


def delete_case(case_id: str, owner_user_id: str) -> None:
    """Permanently delete a case, its DB history/documents, and its isolated files."""
    init_db()
    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        cid = row["case_id"]
        conn.execute("DELETE FROM cases WHERE case_id = ? AND owner_user_id = ?", (cid, owner_user_id))
        conn.commit()

    cdir = (CASES_FILES_DIR / cid).resolve()
    if cdir.exists() and cdir.parent == CASES_FILES_DIR.resolve():
        shutil.rmtree(cdir, ignore_errors=True)


def attach_case_document(
    case_id: str,
    owner_user_id: str,
    display_name: str,
    file_bytes: bytes,
    mime_type: str = "",
    extracted_text: str = "",
) -> Dict[str, Any]:
    """Store an uploaded source document strictly inside this case's isolated folder & DB."""
    init_db()
    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        cid = row["case_id"]
        doc_id = f"doc_{secrets.token_hex(6)}"
        ext = Path(display_name).suffix.lower() or ".bin"
        rel_name = f"{doc_id}{ext}"
        dest = _case_dir(cid) / rel_name
        dest.write_bytes(file_bytes)
        try:
            os.chmod(dest, 0o600)
        except OSError:
            pass

        now = int(time.time())
        conn.execute(
            """
            INSERT INTO case_documents (
                doc_id, case_id, owner_user_id, kind, display_name, mime_type,
                font_mode, file_rel_path, extracted_text, created_at
            ) VALUES (?, ?, ?, 'uploaded_source', ?, ?, 'unicode', ?, ?, ?)
            """,
            (doc_id, cid, owner_user_id, Path(display_name).name, mime_type, rel_name, extracted_text, now),
        )
        conn.execute("UPDATE cases SET updated_at = ? WHERE case_id = ?", (now, cid))
        _record_history(
            conn,
            cid,
            owner_user_id,
            "document_uploaded",
            f"Uploaded client document: {Path(display_name).name}",
            {"doc_id": doc_id},
        )
        conn.commit()
        return {
            "doc_id": doc_id,
            "kind": "uploaded_source",
            "display_name": Path(display_name).name,
            "download_url": f"/api/cases/{cid}/download/{doc_id}",
            "created_at": now,
        }


def generate_for_case(
    case_id: str,
    owner_user_id: str,
    api_key: str = "",
    model: str = "gemini-2.5-flash",
) -> Dict[str, Any]:
    """Generate a legal draft strictly from this selected case's saved data & template."""
    init_db()
    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        cid = row["case_id"]
        case_form = json.loads(row["case_form_json"] or "{}")

        result = generate_legal_draft(
            doc_type=row["doc_type"],
            language=row["language"],
            jurisdiction="",
            template_id=row["template_id"],
            case_form=case_form,
            leave_physical_dates_blank=bool(row["leave_physical_dates_blank"]),
            api_key=api_key,
            model=model,
        )

        now = int(time.time())
        analysis = {
            "template_used": result.get("template_used", ""),
            "engine_mode": result.get("engine_mode", ""),
            "jurisdiction": result.get("jurisdiction", ""),
            "applicable_laws": result.get("applicable_laws", []),
            "missing_information": result.get("missing_information", []),
            "discrepancies_and_warnings": result.get("discrepancies_and_warnings", []),
            "annexure_list": result.get("annexure_list", []),
            "extracted_facts": result.get("extracted_facts", []),
        }
        conn.execute(
            """
            UPDATE cases
            SET last_generated_draft = ?, last_analysis_json = ?, updated_at = ?
            WHERE case_id = ? AND owner_user_id = ?
            """,
            (result["draft_markdown"], json.dumps(analysis, ensure_ascii=False), now, cid, owner_user_id),
        )
        _record_history(
            conn,
            cid,
            owner_user_id,
            "draft_generated",
            f"Generated draft using template: {analysis['template_used']}",
            {"engine_mode": analysis["engine_mode"]},
        )
        conn.commit()
        updated_row = _assert_case_access(conn, cid, owner_user_id)
        return {"draft_result": result, "case": _format_case_detail(conn, updated_row)}


def export_for_case(
    case_id: str,
    owner_user_id: str,
    fmt: str,
    font_mode: str = "unicode",
    draft_markdown: Optional[str] = None,
) -> Dict[str, Any]:
    """Export DOCX or PDF strictly inside this case's isolated directory with an opaque URL."""
    init_db()
    fmt = fmt.lower().strip()
    if fmt not in ("docx", "pdf"):
        raise ValueError(f"Unsupported format: {fmt}")

    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        cid = row["case_id"]
        md = (draft_markdown if draft_markdown is not None else row["last_generated_draft"]).strip()
        if not md:
            raise ValueError("No generated draft available for this case. Generate a draft first.")

        doc_id = f"doc_{secrets.token_hex(6)}"
        rel_name = f"{doc_id}.{fmt}"
        out_path = _case_dir(cid) / rel_name
        font_mode_used = font_mode

        if fmt == "docx":
            markdown_to_docx(md, str(out_path), font_mode=font_mode)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            kind = "generated_docx"
        else:
            info = markdown_to_pdf(md, str(out_path), font_mode=font_mode, doc_title=cid)
            font_mode_used = info["font_mode_used"]
            mime = "application/pdf"
            kind = "generated_pdf"

        try:
            os.chmod(out_path, 0o600)
        except OSError:
            pass

        now = int(time.time())
        display_name = f"{cid}_{font_mode_used}.{fmt}"
        conn.execute(
            """
            INSERT INTO case_documents (
                doc_id, case_id, owner_user_id, kind, display_name, mime_type,
                font_mode, file_rel_path, extracted_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', ?)
            """,
            (doc_id, cid, owner_user_id, kind, display_name, mime, font_mode_used, rel_name, now),
        )
        conn.execute("UPDATE cases SET last_generated_draft = ?, updated_at = ? WHERE case_id = ?", (md, now, cid))
        _record_history(
            conn,
            cid,
            owner_user_id,
            f"exported_{fmt}",
            f"Exported {fmt.upper()} ({font_mode_used})",
            {"doc_id": doc_id},
        )
        conn.commit()
        return {
            "doc_id": doc_id,
            "filename": display_name,
            "download_url": f"/api/cases/{cid}/download/{doc_id}",
            "font_mode_used": font_mode_used,
        }


def get_case_document_file(case_id: str, doc_id: str, owner_user_id: str) -> Tuple[Path, str, str]:
    """Return (file_path, display_name, mime_type) after verifying auth & ownership."""
    init_db()
    with get_connection() as conn:
        row = _assert_case_access(conn, case_id, owner_user_id)
        did = _validate_doc_id(doc_id)
        doc = conn.execute(
            "SELECT * FROM case_documents WHERE doc_id = ? AND case_id = ? AND owner_user_id = ?",
            (did, row["case_id"], owner_user_id),
        ).fetchone()
        if not doc:
            raise CaseNotFoundError("Document not found for this case.")

    file_path = (_case_dir(row["case_id"]) / doc["file_rel_path"]).resolve()
    if not file_path.exists() or file_path.parent != _case_dir(row["case_id"]).resolve():
        raise CaseNotFoundError("Stored document file missing.")
    return file_path, doc["display_name"], doc["mime_type"]
