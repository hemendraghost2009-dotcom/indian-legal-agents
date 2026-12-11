"""Security, access-control, database isolation, and dashboard tests for Case Management."""

import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import agent.case_manager as cm
import agent.db as db_mod
from server import LegalAgentHandler


class TestCaseManagementDashboard(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = Path(tempfile.mkdtemp(prefix="ilg_test_"))
        self._orig_data = db_mod.DATA_DIR
        self._orig_db = db_mod.DB_PATH
        self._orig_cases_db = db_mod.CASES_FILES_DIR
        self._orig_cases_cm = cm.CASES_FILES_DIR

        db_mod.DATA_DIR = self._tmp / "data"
        db_mod.DB_PATH = db_mod.DATA_DIR / "cases.db"
        db_mod.CASES_FILES_DIR = self._tmp / "cases"
        cm.CASES_FILES_DIR = db_mod.CASES_FILES_DIR
        db_mod.init_db()

    def tearDown(self) -> None:
        db_mod.DATA_DIR = self._orig_data
        db_mod.DB_PATH = self._orig_db
        db_mod.CASES_FILES_DIR = self._orig_cases_db
        cm.CASES_FILES_DIR = self._orig_cases_cm
        shutil.rmtree(self._tmp, ignore_errors=True)

    def _invoke(self, method: str, path: str, body_dict=None, cookie: str = ""):
        body_bytes = json.dumps(body_dict).encode("utf-8") if body_dict is not None else b""
        hdrs = (
            f"{method} {path} HTTP/1.1\r\n"
            f"Host: localhost\r\n"
            f"Content-Type: application/json\r\n"
            f"Content-Length: {len(body_bytes)}\r\n"
        )
        if cookie:
            hdrs += f"Cookie: {cookie}\r\n"
        raw_req = (hdrs + "\r\n").encode("utf-8") + body_bytes

        class DummySocket:
            def __init__(self, data: bytes):
                self._rfile = io.BytesIO(data)
                self._wfile = io.BytesIO()

            def makefile(self, mode, *args, **kwargs):
                return self._rfile if "r" in mode else self._wfile

            def sendall(self, data: bytes):
                self._wfile.write(data)

            def close(self):
                pass

        sock = DummySocket(raw_req)
        LegalAgentHandler(sock, ("127.0.0.1", 12345), None)
        resp_raw = sock._wfile.getvalue()
        header_part, _, payload_part = resp_raw.partition(b"\r\n\r\n")
        header_lines = header_part.decode("utf-8", errors="replace").splitlines()
        status_code = int(header_lines[0].split()[1])
        cookie_val = cookie
        for line in header_lines[1:]:
            if line.lower().startswith("set-cookie:"):
                c_part = line.split(":", 1)[1].strip().split(";", 1)[0]
                if c_part.endswith("="):
                    cookie_val = ""
                else:
                    cookie_val = c_part
        return status_code, payload_part, cookie_val

    def test_auth_access_control_and_cross_user_isolation(self) -> None:
        # 1. Unauthenticated access must fail with 401
        st, _, _ = self._invoke("GET", "/api/cases")
        self.assertEqual(st, 401)
        st, _, _ = self._invoke("POST", "/api/cases", {"doc_type": "sarfaesi_14", "case_form": {}})
        self.assertEqual(st, 401)

        # 2. Register User A & User B
        st, _, cookie_a = self._invoke("POST", "/api/auth/register", {
            "username": "advocate_a", "password": "secretPassword1", "full_name": "Advocate A"
        })
        self.assertEqual(st, 201)
        self.assertTrue(cookie_a.startswith("ilg_session="))

        st, _, cookie_b = self._invoke("POST", "/api/auth/register", {
            "username": "advocate_b", "password": "secretPassword2", "full_name": "Advocate B"
        })
        self.assertEqual(st, 201)

        # 3. User A creates a confidential case
        st, body, _ = self._invoke("POST", "/api/cases", {
            "doc_type": "sarfaesi_14",
            "template_id": "builtin_sarfaesi_14",
            "case_form": {
                "applicant_name": "Secure ARC Ltd.",
                "client_name": "श्री गोपाल सिंह",
                "client_address": "अजमेर",
                "loan_account_no": "TOPSECRET-LOAN-8899",
            },
        }, cookie=cookie_a)
        self.assertEqual(st, 201)
        case_a = json.loads(body.decode("utf-8"))["case"]
        cid = case_a["case_id"]

        # Requirement 9: No client name or loan number in URL or Case ID
        self.assertRegex(cid, r"^case_[a-f0-9]{12}$")
        self.assertEqual(case_a["case_url"], f"/cases/{cid}")
        self.assertNotIn("TOPSECRET", case_a["case_url"])
        self.assertNotIn("गोपाल", case_a["case_url"])

        # 4. User B cannot view, edit, generate, export, or delete User A's case (403 Forbidden)
        for method, path, payload in [
            ("GET", f"/api/cases/{cid}", None),
            ("PUT", f"/api/cases/{cid}", {"status": "filed"}),
            ("POST", f"/api/cases/{cid}/generate", {}),
            ("POST", f"/api/cases/{cid}/export", {"format": "docx"}),
            ("DELETE", f"/api/cases/{cid}", None),
        ]:
            st_b, _, _ = self._invoke(method, path, payload, cookie=cookie_b)
            self.assertEqual(st_b, 403, f"Expected 403 for User B on {method} {path}")

        # User B's dashboard list must be empty
        st_b, body_b, _ = self._invoke("GET", "/api/cases", cookie=cookie_b)
        self.assertEqual(st_b, 200)
        self.assertEqual(len(json.loads(body_b.decode("utf-8"))["cases"]), 0)

    def test_case_isolation_history_documents_search_and_templates(self) -> None:
        _, _, cookie = self._invoke("POST", "/api/auth/register", {
            "username": "adv_main", "password": "strongPassword9"
        })

        # Verify both SARFAESI and Sanction Letter reference templates exist
        st, tpl_body, _ = self._invoke("GET", "/api/templates")
        self.assertEqual(st, 200)
        tpl_ids = {t["id"] for t in json.loads(tpl_body.decode("utf-8"))["templates"]}
        self.assertIn("builtin_sarfaesi_14", tpl_ids)
        self.assertIn("builtin_sanction_letter", tpl_ids)

        # Create Case 1 (Client One)
        st, b1, _ = self._invoke("POST", "/api/cases", {
            "doc_type": "sarfaesi_14",
            "template_id": "builtin_sarfaesi_14",
            "status": "draft",
            "case_form": {
                "applicant_name": "Bank One",
                "client_name": "श्री अर्जुन वर्मा",
                "client_address": "सीकर, राज.",
                "loan_account_no": "LN-SKR-101",
                "sanction_amount": "5,00,000/-",
            },
        }, cookie=cookie)
        self.assertEqual(st, 201)
        c1 = json.loads(b1.decode("utf-8"))["case"]["case_id"]

        # Create Case 2 (Client Two)
        st, b2, _ = self._invoke("POST", "/api/cases", {
            "doc_type": "sanction_letter",
            "template_id": "builtin_sanction_letter",
            "status": "in_review",
            "case_form": {
                "applicant_name": "Bank Two",
                "client_name": "श्रीमती मीरा शर्मा",
                "client_address": "कोटा, राज.",
                "loan_account_no": "LN-KTA-202",
                "sanction_amount": "8,00,000/-",
            },
        }, cookie=cookie)
        self.assertEqual(st, 201)
        c2 = json.loads(b2.decode("utf-8"))["case"]["case_id"]
        self.assertNotEqual(c1, c2)

        # Generate & Export DOCX for Case 1 strictly
        st, g1, _ = self._invoke("POST", f"/api/cases/{c1}/generate", {}, cookie=cookie)
        self.assertEqual(st, 200)
        draft1 = json.loads(g1.decode("utf-8"))["draft_result"]["draft_markdown"]
        self.assertIn("LN-SKR-101", draft1)
        self.assertIn("श्री अर्जुन वर्मा", draft1)
        self.assertNotIn("मीरा शर्मा", draft1)
        self.assertNotIn("LN-KTA-202", draft1)
        self.assertIn("____ / ____ / ____", draft1)

        st, e1, _ = self._invoke("POST", f"/api/cases/{c1}/export", {
            "format": "docx", "font_mode": "krutidev10"
        }, cookie=cookie)
        self.assertEqual(st, 200)
        exp1 = json.loads(e1.decode("utf-8"))
        self.assertNotIn("LN-SKR-101", exp1["download_url"])
        self.assertNotIn("अर्जुन", exp1["download_url"])

        # Download exported file with auth -> succeeds; without auth -> 401
        st_noauth, _, _ = self._invoke("GET", exp1["download_url"])
        self.assertEqual(st_noauth, 401)
        st_dl, dl_bytes, _ = self._invoke("GET", exp1["download_url"], cookie=cookie)
        self.assertEqual(st_dl, 200)
        self.assertEqual(dl_bytes[:2], b"PK")

        # Verify Case 2 documents and history stayed completely isolated (0 docs)
        st, c2_get, _ = self._invoke("GET", f"/api/cases/{c2}", cookie=cookie)
        self.assertEqual(st, 200)
        c2_obj = json.loads(c2_get.decode("utf-8"))["case"]
        self.assertEqual(len(c2_obj["documents"]), 0)

        # Reopen Case 1 by Case ID and confirm its documents & history exist
        st, c1_get, _ = self._invoke("GET", f"/api/cases/{c1}", cookie=cookie)
        self.assertEqual(st, 200)
        c1_obj = json.loads(c1_get.decode("utf-8"))["case"]
        self.assertEqual(len(c1_obj["documents"]), 1)
        actions = [h["action"] for h in c1_obj["history"]]
        self.assertIn("created", actions)
        self.assertIn("draft_generated", actions)
        self.assertIn("exported_docx", actions)

        # Dashboard Search & Filter
        st, srch, _ = self._invoke("POST", "/api/cases/search", {
            "query": "LN-KTA-202", "doc_type": "all", "status": "in_review"
        }, cookie=cookie)
        self.assertEqual(st, 200)
        found = json.loads(srch.decode("utf-8"))["cases"]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["case_id"], c2)

        # Edit Case 1 status and Delete Case 2
        st, upd, _ = self._invoke("PUT", f"/api/cases/{c1}", {"status": "ready_for_filing"}, cookie=cookie)
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(upd.decode("utf-8"))["case"]["status"], "ready_for_filing")

        st, _, _ = self._invoke("DELETE", f"/api/cases/{c2}", cookie=cookie)
        self.assertEqual(st, 200)
        st, _, _ = self._invoke("GET", f"/api/cases/{c2}", cookie=cookie)
        self.assertEqual(st, 404)


if __name__ == "__main__":
    unittest.main()
