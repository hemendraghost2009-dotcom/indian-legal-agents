"""Unit and integration tests for the Indian Legal Document Generator."""

import json
import threading
import unittest
import urllib.request
import zipfile
from pathlib import Path

from agent.docx_builder import markdown_to_docx
from agent.extractor import extract_document
from agent.krutidev import krutidev_to_unicode, looks_like_krutidev, unicode_to_krutidev
from agent.legal_engine import generate_legal_draft, prefill_form_from_document
from agent.pdf_builder import markdown_to_pdf
from agent.template_manager import parameterize_uploaded_template
from server import LegalAgentHandler
from http.server import ThreadingHTTPServer

BASE_DIR = Path(__file__).resolve().parent.parent
TEST_OUT = BASE_DIR / "outputs" / "test_artifacts"


class TestIndianLegalAgent(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        TEST_OUT.mkdir(parents=True, exist_ok=True)

    def test_krutidev_detection_and_roundtrip(self) -> None:
        kd_sample = "lsok esa] Jheku~ eq[; U;kf;d eftLVªsV lkgc] ftyk& vyoj ¼jkt-½"
        self.assertTrue(looks_like_krutidev(kd_sample))
        uni = krutidev_to_unicode(kd_sample)
        self.assertIn("सेवा में", uni)
        self.assertIn("मुख्य न्यायिक मजिस्ट्रेट", uni)
        self.assertIn("अलवर (राज.)", uni)

        src = "सेवामें, श्रीमान् मुख्य न्यायिक मजिस्ट्रेट साहब, जिला- जयपुर (राज.)"
        kd = unicode_to_krutidev(src)
        self.assertIn("Jheku~", kd)
        self.assertIn("¼jkt-½", kd)

    def test_sarfaesi_offline_draft_and_missing_flags(self) -> None:
        sample_source = """
        Loan Application Number LAP-ALW-348
        Date तारीख 29-02-2024
        Details of the Borrower
        MR. VIKRAM S/O MANGAK RAM SWAMI R/O Swamiyo Ki Dhani, Paniyala, Jaipur-303108
        Details of the Guarantor
        Mr. Naresh Kumar Swami S/O Babulal Swami, R/O-Ward No.-08, Sayamyo kee dhani, Paiyal, Jaipur, RAJ--303108
        Loan Sanction Amount in INR
        ₹4,00,000/- in words (Four Lakh RS.)
        Patta No. 46, Book No. 31, Village- Paniyala, Gram Panchayat - Paniyala, Panchayat Samiti- Kotputali, & District - Jaipur (Admeasuring 134.44 sq. yard.)
        """
        res = generate_legal_draft(
            doc_type="sarfaesi_14",
            language="formal_hindi",
            jurisdiction="",
            sample_text="",
            source_text=sample_source,
            user_notes="",
        )
        self.assertIn("LAP-ALW-348", res["draft_markdown"])
        self.assertIn("29-02-2024", res["draft_markdown"])
        self.assertTrue(len(res["missing_information"]) >= 4)
        self.assertEqual(res["engine_mode"], "offline_template_form")

    def test_template_isolation_and_strict_form_only_generation(self) -> None:
        # 1. Uploaded sample PDF text must be parameterized (sample client tokens stripped)
        uploaded_sample = (
            "प्रकरण संख्या— 12/2025\n"
            "ऋणी: श्री पुराना ग्राहक, पुराना पता\n"
            "लोन नम्बर LAP-ALW-348 दिनांक 29-02-2024 राशि ₹4,00,000/- मोबाइल 9876543210।\n"
            "दिनांक 16.08.2016 के राजपत्र संशोधन अनुसार।\n"
            "दिनांक:— / /2026"
        )
        param = parameterize_uploaded_template(uploaded_sample)
        self.assertNotIn("LAP-ALW-348", param["body_markdown"])
        self.assertNotIn("पुराना ग्राहक", param["body_markdown"])
        self.assertNotIn("12/2025", param["body_markdown"])
        self.assertNotIn("29-02-2024", param["body_markdown"])
        self.assertNotIn("4,00,000/-", param["body_markdown"])
        self.assertNotIn("9876543210", param["body_markdown"])
        self.assertIn("16.08.2016", param["body_markdown"])  # statutory date preserved
        self.assertIn("{{loan_account_no}}", param["body_markdown"])

        # 2. Generate strictly from Client A's Case Form using the uploaded sample template
        res_a = generate_legal_draft(
            doc_type="sarfaesi_14",
            sample_text=uploaded_sample,
            case_form={
                "applicant_name": "Alpha Housing Finance Ltd.",
                "client_name": "श्री रमेश शर्मा",
                "client_address": "अजमेर रोड, जयपुर",
                "loan_account_no": "HL-2026-901",
                "sanction_date": "15-01-2025",
                "sanction_amount": "12,50,000/-",
            },
            leave_physical_dates_blank=True,
        )
        self.assertIn("HL-2026-901", res_a["draft_markdown"])
        self.assertIn("श्री रमेश शर्मा", res_a["draft_markdown"])
        self.assertNotIn("पुराना ग्राहक", res_a["draft_markdown"])
        self.assertNotIn("LAP-ALW-348", res_a["draft_markdown"])
        self.assertNotIn("EXCLUSIVE LEASING", res_a["draft_markdown"])
        self.assertIn("____ / ____ / ____", res_a["draft_markdown"])

        # 3. Generate for Client B using built-in template — zero leakage from Client A
        res_b = generate_legal_draft(
            doc_type="legal_notice",
            case_form={
                "applicant_name": "Beta Cooperative Bank",
                "client_name": "श्रीमती सीता देवी",
                "client_address": "मानसरोवर, जयपुर",
                "loan_account_no": "LN-JPR-555",
                "total_claim_amount": "2,10,000/-",
            },
            leave_physical_dates_blank=True,
        )
        self.assertIn("श्रीमती सीता देवी", res_b["draft_markdown"])
        self.assertIn("LN-JPR-555", res_b["draft_markdown"])
        self.assertNotIn("रमेश शर्मा", res_b["draft_markdown"])
        self.assertNotIn("HL-2026-901", res_b["draft_markdown"])
        self.assertIn("____ / ____ / ____", res_b["draft_markdown"])

        # 4. Pre-fill helper extracts fields cleanly without hardcoding lender
        prefill = prefill_form_from_document("Loan Application Number HL-999\nDetails of the Borrower\nMR. AJAY VERMA S/O VIJAY VERMA R/O KOTA-324001\n")
        self.assertEqual(prefill["loan_account_no"], "HL-999")
        self.assertEqual(prefill["client_name"], "MR. AJAY VERMA")
        self.assertNotIn("original_lender", prefill)

    def test_krutidev_legal_words_and_rakar(self) -> None:
        kd = unicode_to_krutidev("प्रार्थी अप्रार्थीगण प्रतिभूति फ्रांस ध्रुव")
        self.assertIn("izkFkhZ", kd)
        self.assertIn("vizkFkhZx.k", kd)
        self.assertIn("Qz", kd)
        self.assertIn("/kz", kd)

    def test_docx_exports_unicode_and_krutidev(self) -> None:
        md = "# प्रार्थना पत्र\n\nसेवामें, श्रीमान् मुख्य न्यायिक मजिस्ट्रेट साहब।\n\n| क्र.सं. | ऋण संख्या |\n| :--- | :--- |\n| 1 | LAP-ALW-348 |\n"
        uni_docx = TEST_OUT / "test_unicode.docx"
        kd_docx = TEST_OUT / "test_krutidev.docx"
        markdown_to_docx(md, str(uni_docx), font_mode="unicode")
        markdown_to_docx(md, str(kd_docx), font_mode="krutidev10")

        self.assertTrue(uni_docx.exists() and uni_docx.stat().st_size > 1000)
        self.assertTrue(kd_docx.exists() and kd_docx.stat().st_size > 1000)

        with zipfile.ZipFile(kd_docx, "r") as zf:
            xml_text = zf.read("word/document.xml").decode("utf-8")
            self.assertIn("Kruti Dev 010", xml_text)
            self.assertIn("LAP-ALW-348", xml_text)

        # Also verify extractor reads back DOCX cleanly
        extracted = extract_document(str(uni_docx))
        self.assertIn("LAP-ALW-348", extracted["full_text"])

    def test_pdf_export(self) -> None:
        md = "# प्रार्थना पत्र\n\nसेवामें,\nश्रीमान् मुख्य न्यायिक मजिस्ट्रेट साहब, अलवर (राज.)\n"
        out_pdf = TEST_OUT / "test_draft.pdf"
        info = markdown_to_pdf(md, str(out_pdf), font_mode="unicode", doc_title="Test Draft")
        self.assertTrue(out_pdf.exists())
        header = out_pdf.read_bytes()[:5]
        self.assertEqual(header, b"%PDF-")
        self.assertEqual(info["font_mode_used"], "unicode")

    def test_http_handler_in_memory(self) -> None:
        import io

        def invoke(method: str, path: str, body_dict: dict = None):
            body_bytes = json.dumps(body_dict).encode("utf-8") if body_dict is not None else b""
            raw_req = (
                f"{method} {path} HTTP/1.1\r\nHost: localhost\r\n"
                f"Content-Type: application/json\r\nContent-Length: {len(body_bytes)}\r\n\r\n"
            ).encode("utf-8") + body_bytes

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
            status_line = header_part.splitlines()[0].decode("utf-8")
            return status_line, payload_part

        status, body = invoke("GET", "/api/health")
        self.assertIn("200", status)
        health = json.loads(body.decode("utf-8"))
        self.assertEqual(health["status"], "ok")

        status, body = invoke("GET", "/api/templates")
        self.assertIn("200", status)
        tpls = json.loads(body.decode("utf-8"))
        self.assertTrue(len(tpls["templates"]) >= 7)

        status, body = invoke("POST", "/api/draft", {
            "doc_type": "sarfaesi_14",
            "language": "formal_hindi",
            "case_form": {
                "applicant_name": "Demo ARC Ltd.",
                "client_name": "श्री मोहन लाल",
                "client_address": "जयपुर",
                "loan_account_no": "LAP-ALW-348",
            },
            "leave_physical_dates_blank": True,
        })
        self.assertIn("200", status)
        draft_resp = json.loads(body.decode("utf-8"))
        self.assertIn("LAP-ALW-348", draft_resp["draft_markdown"])
        self.assertIn("श्री मोहन लाल", draft_resp["draft_markdown"])
        self.assertIn("____ / ____ / ____", draft_resp["draft_markdown"])

        status, body = invoke("POST", "/api/export", {
            "draft_markdown": draft_resp["draft_markdown"],
            "format": "docx",
            "font_mode": "krutidev10",
            "filename_prefix": "LAP_ALW_348_draft",
        })
        self.assertIn("200", status)
        export_resp = json.loads(body.decode("utf-8"))
        self.assertTrue(export_resp["filename"].endswith(".docx"))

        status, dl_bytes = invoke("GET", export_resp["download_url"])
        self.assertIn("200", status)
        self.assertEqual(dl_bytes[:2], b"PK")

        # Clean up exported test artifact from outputs/
        (BASE_DIR / "outputs" / export_resp["filename"]).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
