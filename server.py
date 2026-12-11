"""Local Web Server & REST API for the Dynamic Indian Legal Document Generator & Case Dashboard."""

import json
import mimetypes
import os
import re
import tempfile
import uuid
from email.parser import BytesParser
from email.policy import default as email_default_policy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote

from agent.auth_manager import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    extract_session_token,
    get_authenticated_user,
    login_user,
    logout_token,
    register_user,
)
from agent.case_manager import (
    CaseForbiddenError,
    CaseNotFoundError,
    attach_case_document,
    create_case,
    delete_case,
    export_for_case,
    generate_for_case,
    get_case,
    get_case_document_file,
    list_cases,
    update_case,
)
from agent.db import init_db
from agent.docx_builder import markdown_to_docx
from agent.extractor import extract_document
from agent.krutidev import krutidev_to_unicode, unicode_to_krutidev
from agent.legal_engine import generate_legal_draft, prefill_form_from_document
from agent.pdf_builder import CHROME_BIN, find_krutidev_ttf, markdown_to_pdf
from agent.template_manager import (
    delete_custom_template,
    list_templates,
    save_uploaded_template,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
OUTPUTS_DIR = BASE_DIR / "outputs"
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


def _parse_multipart(content_type: str, body: bytes) -> Tuple[Dict[str, str], Dict[str, Tuple[str, bytes]]]:
    """Parse multipart/form-data cleanly using stdlib email parser."""
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header + body)
    fields: Dict[str, str] = {}
    files: Dict[str, Tuple[str, bytes]] = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            cd = part.get("Content-Disposition", "")
            name_m = re.search(r'name="([^"]+)"', cd)
            if not name_m:
                continue
            field_name = name_m.group(1)
            file_m = re.search(r'filename="([^"]*)"', cd)
            payload = part.get_payload(decode=True) or b""
            if file_m and file_m.group(1):
                files[field_name] = (Path(file_m.group(1)).name, payload)
            else:
                fields[field_name] = payload.decode("utf-8", errors="replace")
    return fields, files


def _extract_uploaded_bytes(filename: str, file_bytes: bytes, force_ocr: bool = False) -> dict:
    suffix = Path(filename).suffix or ".bin"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tf:
        tf.write(file_bytes)
        tmp_path = Path(tf.name)
    try:
        extracted = extract_document(str(tmp_path), force_ocr=force_ocr)
        extracted["filename"] = filename
        return extracted
    finally:
        tmp_path.unlink(missing_ok=True)


class LegalAgentHandler(BaseHTTPRequestHandler):
    server_version = "IndianLegalAgent/3.0"

    def log_message(self, format: str, *args) -> None:
        print(f"[LegalAgent] {self.address_string()} - {format % args}")

    def _send_json(self, status: int, data: dict, extra_headers: Optional[Dict[str, str]] = None) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def _send_file(self, path: Path, as_attachment: bool = False, download_name: Optional[str] = None) -> None:
        if not path.exists() or not path.is_file():
            self._send_json(404, {"error": "File not found"})
            return
        mime, _ = mimetypes.guess_type(str(path))
        if path.suffix == ".docx":
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        elif path.suffix == ".pdf":
            mime = "application/pdf"
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        if as_attachment:
            fname = Path(download_name or path.name).name
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def _current_user(self) -> Optional[Dict[str, Any]]:
        cookie_hdr = self.headers.get("Cookie", "")
        auth_hdr = self.headers.get("Authorization", "")
        return get_authenticated_user(cookie_hdr, auth_hdr)

    def _require_auth(self) -> Optional[Dict[str, Any]]:
        user = self._current_user()
        if not user:
            self._send_json(401, {"error": "Authentication required. Please sign in."})
            return None
        return user

    def _session_cookie_header(self, token: str, clear: bool = False) -> Dict[str, str]:
        if clear:
            return {
                "Set-Cookie": f"{SESSION_COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
            }
        return {
            "Set-Cookie": f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_TTL_SECONDS}"
        }

    def do_GET(self) -> None:
        init_db()
        path_only, _, query_str = self.path.partition("?")
        req_path = unquote(path_only)
        qs = parse_qs(query_str)

        if req_path == "/api/health":
            self._send_json(200, {
                "status": "ok",
                "chrome_available": CHROME_BIN.exists(),
                "gemini_env_key_set": bool(os.environ.get("GEMINI_API_KEY")),
                "krutidev_ttf_installed": find_krutidev_ttf() is not None,
            })
            return

        if req_path == "/api/auth/me":
            user = self._current_user()
            if not user:
                self._send_json(401, {"error": "Not signed in"})
                return
            self._send_json(200, {"user": user})
            return

        if req_path == "/api/templates":
            self._send_json(200, {"templates": list_templates()})
            return

        # Authenticated Case Management GET routes
        if req_path == "/api/cases":
            user = self._require_auth()
            if not user:
                return
            res = list_cases(
                owner_user_id=user["user_id"],
                doc_type=(qs.get("doc_type") or [""])[0],
                status=(qs.get("status") or [""])[0],
                sort=(qs.get("sort") or ["updated_desc"])[0],
            )
            self._send_json(200, res)
            return

        dl_match = re.fullmatch(r"/api/cases/([^/]+)/download/([^/]+)", req_path)
        if dl_match:
            user = self._require_auth()
            if not user:
                return
            case_id, doc_id = dl_match.group(1), dl_match.group(2)
            try:
                fpath, dname, _ = get_case_document_file(case_id, doc_id, user["user_id"])
                self._send_file(fpath, as_attachment=True, download_name=dname)
            except CaseNotFoundError as e:
                self._send_json(404, {"error": str(e)})
            except CaseForbiddenError as e:
                self._send_json(403, {"error": str(e)})
            return

        case_match = re.fullmatch(r"/api/cases/([^/]+)", req_path)
        if case_match:
            user = self._require_auth()
            if not user:
                return
            case_id = case_match.group(1)
            try:
                case_obj = get_case(case_id, user["user_id"])
                self._send_json(200, {"case": case_obj})
            except CaseNotFoundError as e:
                self._send_json(404, {"error": str(e)})
            except CaseForbiddenError as e:
                self._send_json(403, {"error": str(e)})
            return

        if req_path.startswith("/api/download/"):
            safe_name = Path(req_path[len("/api/download/"):]).name
            target = (OUTPUTS_DIR / safe_name).resolve()
            if target.parent != OUTPUTS_DIR.resolve():
                self._send_json(403, {"error": "Forbidden"})
                return
            self._send_file(target, as_attachment=True)
            return

        # SPA Routes: /, /dashboard, /cases/<case_id> -> serve index.html
        if req_path in ("/", "", "/dashboard") or re.fullmatch(r"/cases/[^/]+", req_path):
            self._send_file(STATIC_DIR / "index.html")
            return

        safe_rel = req_path.lstrip("/")
        static_target = (STATIC_DIR / safe_rel).resolve()
        if static_target.is_relative_to(STATIC_DIR.resolve()) and static_target.is_file():
            self._send_file(static_target)
            return

        self._send_json(404, {"error": "Not found"})

    def do_PUT(self) -> None:
        init_db()
        req_path = unquote(self.path.split("?", 1)[0])
        case_match = re.fullmatch(r"/api/cases/([^/]+)", req_path)
        if not case_match:
            self._send_json(404, {"error": "Endpoint not found"})
            return

        user = self._require_auth()
        if not user:
            return
        try:
            data = self._read_json_body()
            case_obj = update_case(case_match.group(1), user["user_id"], data)
            self._send_json(200, {"case": case_obj})
        except CaseNotFoundError as e:
            self._send_json(404, {"error": str(e)})
        except CaseForbiddenError as e:
            self._send_json(403, {"error": str(e)})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})

    def do_DELETE(self) -> None:
        init_db()
        req_path = unquote(self.path.split("?", 1)[0])
        if req_path.startswith("/api/templates/"):
            tpl_id = req_path[len("/api/templates/"):].strip("/")
            deleted = delete_custom_template(tpl_id)
            if deleted:
                self._send_json(200, {"deleted": tpl_id})
            else:
                self._send_json(404, {"error": "Custom template not found or cannot delete built-in template"})
            return

        case_match = re.fullmatch(r"/api/cases/([^/]+)", req_path)
        if case_match:
            user = self._require_auth()
            if not user:
                return
            try:
                delete_case(case_match.group(1), user["user_id"])
                self._send_json(200, {"deleted": case_match.group(1)})
            except CaseNotFoundError as e:
                self._send_json(404, {"error": str(e)})
            except CaseForbiddenError as e:
                self._send_json(403, {"error": str(e)})
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        init_db()
        req_path = unquote(self.path.split("?", 1)[0])
        try:
            # --- Auth endpoints ---
            if req_path == "/api/auth/register":
                data = self._read_json_body()
                res = register_user(
                    username=data.get("username", ""),
                    password=data.get("password", ""),
                    full_name=data.get("full_name", ""),
                )
                self._send_json(201, {"user": res["user"]}, self._session_cookie_header(res["session_token"]))
                return

            if req_path == "/api/auth/login":
                data = self._read_json_body()
                res = login_user(
                    username=data.get("username", ""),
                    password=data.get("password", ""),
                )
                self._send_json(200, {"user": res["user"]}, self._session_cookie_header(res["session_token"]))
                return

            if req_path == "/api/auth/logout":
                token = extract_session_token(self.headers.get("Cookie", ""), self.headers.get("Authorization", ""))
                logout_token(token)
                self._send_json(200, {"logged_out": True}, self._session_cookie_header("", clear=True))
                return

            # --- Case Management endpoints (Authenticated + Owner-Scoped) ---
            if req_path == "/api/cases":
                user = self._require_auth()
                if not user:
                    return
                data = self._read_json_body()
                case_obj = create_case(
                    owner_user_id=user["user_id"],
                    doc_type=data.get("doc_type", "sarfaesi_14"),
                    template_id=data.get("template_id", ""),
                    language=data.get("language", "formal_hindi"),
                    font_mode=data.get("font_mode", "krutidev10"),
                    leave_physical_dates_blank=data.get("leave_physical_dates_blank", True),
                    status=data.get("status", "draft"),
                    case_form=data.get("case_form", {}),
                )
                self._send_json(201, {"case": case_obj})
                return

            if req_path == "/api/cases/search":
                user = self._require_auth()
                if not user:
                    return
                data = self._read_json_body()
                res = list_cases(
                    owner_user_id=user["user_id"],
                    query=data.get("query", ""),
                    doc_type=data.get("doc_type", ""),
                    status=data.get("status", ""),
                    sort=data.get("sort", "updated_desc"),
                )
                self._send_json(200, res)
                return

            doc_upload_m = re.fullmatch(r"/api/cases/([^/]+)/documents", req_path)
            if doc_upload_m:
                user = self._require_auth()
                if not user:
                    return
                case_id = doc_upload_m.group(1)
                ctype = self.headers.get("Content-Type", "")
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                fields, files = _parse_multipart(ctype, body)
                if "file" not in files:
                    self._send_json(400, {"error": "No file uploaded"})
                    return
                filename, file_bytes = files["file"]
                force_ocr = fields.get("force_ocr", "").lower() == "true"
                extracted = _extract_uploaded_bytes(filename, file_bytes, force_ocr=force_ocr)
                try:
                    doc_meta = attach_case_document(
                        case_id=case_id,
                        owner_user_id=user["user_id"],
                        display_name=filename,
                        file_bytes=file_bytes,
                        extracted_text=extracted["full_text"],
                    )
                    prefill = prefill_form_from_document(extracted["full_text"])
                    self._send_json(200, {
                        "document": doc_meta,
                        "page_count": extracted["page_count"],
                        "prefill_form": prefill,
                    })
                except CaseNotFoundError as e:
                    self._send_json(404, {"error": str(e)})
                except CaseForbiddenError as e:
                    self._send_json(403, {"error": str(e)})
                return

            gen_m = re.fullmatch(r"/api/cases/([^/]+)/generate", req_path)
            if gen_m:
                user = self._require_auth()
                if not user:
                    return
                case_id = gen_m.group(1)
                data = self._read_json_body()
                try:
                    # If caller sent unsaved case updates alongside generate, persist to this case first
                    if any(k in data for k in ("case_form", "doc_type", "template_id", "language", "font_mode", "leave_physical_dates_blank", "status")):
                        update_case(case_id, user["user_id"], data)
                    res = generate_for_case(
                        case_id=case_id,
                        owner_user_id=user["user_id"],
                        api_key=data.get("api_key", ""),
                        model=data.get("model", "gemini-2.5-flash"),
                    )
                    self._send_json(200, res)
                except CaseNotFoundError as e:
                    self._send_json(404, {"error": str(e)})
                except CaseForbiddenError as e:
                    self._send_json(403, {"error": str(e)})
                return

            exp_m = re.fullmatch(r"/api/cases/([^/]+)/export", req_path)
            if exp_m:
                user = self._require_auth()
                if not user:
                    return
                case_id = exp_m.group(1)
                data = self._read_json_body()
                try:
                    info = export_for_case(
                        case_id=case_id,
                        owner_user_id=user["user_id"],
                        fmt=data.get("format", "docx"),
                        font_mode=data.get("font_mode", "unicode"),
                        draft_markdown=data.get("draft_markdown"),
                    )
                    self._send_json(200, info)
                except CaseNotFoundError as e:
                    self._send_json(404, {"error": str(e)})
                except CaseForbiddenError as e:
                    self._send_json(403, {"error": str(e)})
                except ValueError as e:
                    self._send_json(400, {"error": str(e)})
                return

            # --- Existing stateless / template endpoints preserved ---
            if req_path == "/api/extract":
                ctype = self.headers.get("Content-Type", "")
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                fields, files = _parse_multipart(ctype, body)
                if "file" not in files:
                    self._send_json(400, {"error": "No file uploaded"})
                    return
                filename, file_bytes = files["file"]
                force_ocr = fields.get("force_ocr", "").lower() == "true"
                extracted = _extract_uploaded_bytes(filename, file_bytes, force_ocr=force_ocr)
                self._send_json(200, extracted)
                return

            if req_path == "/api/templates/upload":
                ctype = self.headers.get("Content-Type", "")
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                fields, files = _parse_multipart(ctype, body)
                if "file" not in files:
                    self._send_json(400, {"error": "No template file uploaded"})
                    return
                filename, file_bytes = files["file"]
                force_ocr = fields.get("force_ocr", "").lower() == "true"
                extracted = _extract_uploaded_bytes(filename, file_bytes, force_ocr=force_ocr)
                tpl = save_uploaded_template(
                    name=fields.get("name", ""),
                    doc_type=fields.get("doc_type", "sarfaesi_14"),
                    source_filename=filename,
                    raw_text=extracted["full_text"],
                    detected_krutidev=bool(extracted.get("detected_krutidev")),
                )
                self._send_json(200, {"template": tpl, "page_count": extracted["page_count"]})
                return

            if req_path == "/api/prefill-form":
                ctype = self.headers.get("Content-Type", "")
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                fields, files = _parse_multipart(ctype, body)
                if "file" not in files:
                    self._send_json(400, {"error": "No client document uploaded"})
                    return
                filename, file_bytes = files["file"]
                force_ocr = fields.get("force_ocr", "").lower() == "true"
                extracted = _extract_uploaded_bytes(filename, file_bytes, force_ocr=force_ocr)
                prefill = prefill_form_from_document(extracted["full_text"])
                self._send_json(200, {
                    "filename": filename,
                    "page_count": extracted["page_count"],
                    "case_form": prefill,
                })
                return

            if req_path == "/api/draft":
                data = self._read_json_body()
                res = generate_legal_draft(
                    doc_type=data.get("doc_type", "sarfaesi_14"),
                    language=data.get("language", "formal_hindi"),
                    jurisdiction=data.get("jurisdiction", ""),
                    sample_text=data.get("sample_text", ""),
                    source_text=data.get("source_text", ""),
                    user_notes=data.get("user_notes", ""),
                    overrides=data.get("overrides", {}),
                    case_form=data.get("case_form", {}),
                    template_id=data.get("template_id", ""),
                    leave_physical_dates_blank=data.get("leave_physical_dates_blank", True),
                    api_key=data.get("api_key", ""),
                    model=data.get("model", "gemini-2.5-flash"),
                )
                self._send_json(200, res)
                return

            if req_path == "/api/convert-krutidev":
                data = self._read_json_body()
                text = data.get("text", "")
                direction = data.get("direction", "to_krutidev")
                converted = unicode_to_krutidev(text) if direction == "to_krutidev" else krutidev_to_unicode(text)
                self._send_json(200, {"converted": converted})
                return

            if req_path == "/api/export":
                data = self._read_json_body()
                md = data.get("draft_markdown", "")
                fmt = data.get("format", "docx").lower()
                font_mode = data.get("font_mode", "unicode").lower()
                # Never expose client names or loan numbers in URLs
                prefix = "legal_draft"
                uid = uuid.uuid4().hex[:8]

                if fmt == "docx":
                    out_name = f"{prefix}_{font_mode}_{uid}.docx"
                    out_path = OUTPUTS_DIR / out_name
                    markdown_to_docx(md, str(out_path), font_mode=font_mode)
                    self._send_json(200, {
                        "filename": out_name,
                        "download_url": f"/api/download/{out_name}",
                        "font_mode_used": font_mode,
                    })
                    return

                if fmt == "pdf":
                    out_name = f"{prefix}_{uid}.pdf"
                    out_path = OUTPUTS_DIR / out_name
                    info = markdown_to_pdf(md, str(out_path), font_mode=font_mode, doc_title="Legal Document")
                    self._send_json(200, {
                        "filename": out_name,
                        "download_url": f"/api/download/{out_name}",
                        "font_mode_used": info["font_mode_used"],
                    })
                    return

                self._send_json(400, {"error": f"Unsupported format: {fmt}"})
                return

            self._send_json(404, {"error": "Endpoint not found"})
        except ValueError as exc:
            self._send_json(400, {"error": str(exc)})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


def run_server(host: str = "0.0.0.0", port: int = 10000) -> None:
    init_db()
    httpd = ThreadingHTTPServer((host, port), LegalAgentHandler)
    print(f"Dynamic Indian Legal Document Generator & Case Dashboard running at http://{host}:{port}")
    httpd.serve_forever()


if __name__ == "__main__":
    host = "0.0.0.0"
    port = int(os.environ.get("PORT", 10000))
    run_server(host=host, port=port)
