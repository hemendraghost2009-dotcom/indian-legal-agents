"""Dynamic AI Legal Drafting Engine supporting strict Form-Only population,
reusable template rendering, and Gemini API / deterministic offline drafting."""

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from .prompts import LANGUAGE_GUIDANCE, SYSTEM_INSTRUCTION
from .template_manager import (
    get_default_template_for_type,
    get_template,
    parameterize_uploaded_template,
)


# ---------------------------------------------------------------------------
# GEMINI API CALLER
# ---------------------------------------------------------------------------

def _call_gemini_api(prompt: str, api_key: str, model: str = "gemini-2.5-flash") -> Dict[str, Any]:
    """Call Gemini generateContent REST API and parse structured JSON response."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "document_type": {"type": "STRING"},
                    "applicable_laws": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "jurisdiction": {"type": "STRING"},
                    "extracted_facts": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "field": {"type": "STRING"},
                                "value": {"type": "STRING"},
                            },
                            "required": ["field", "value"],
                        },
                    },
                    "missing_information": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "discrepancies_and_warnings": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "annexure_list": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "draft_markdown": {"type": "STRING"},
                },
                "required": [
                    "document_type",
                    "applicable_laws",
                    "jurisdiction",
                    "extracted_facts",
                    "missing_information",
                    "discrepancies_and_warnings",
                    "annexure_list",
                    "draft_markdown",
                ],
            },
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_text = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Gemini API HTTP {e.code}: {err_text}") from e
    except Exception as e:
        raise RuntimeError(f"Gemini API request failed: {e}") from e

    candidates = body.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini API returned no candidates: {body}")
    parts = candidates[0].get("content", {}).get("parts", [])
    raw_text = "".join(p.get("text", "") for p in parts).strip()
    return json.loads(raw_text)


# ---------------------------------------------------------------------------
# OPTIONAL HELPER: PRE-FILL CASE FORM FROM A NEW CLIENT'S UPLOADED PDF
# ---------------------------------------------------------------------------

def _first_match(pattern: str, text: str, flags: int = re.IGNORECASE) -> str:
    m = re.search(pattern, text, flags)
    return m.group(1).strip() if m else ""


def _split_name_relation_address(raw_line: str) -> Dict[str, str]:
    """Best-effort split of 'MR. X S/O Y R/O Z' into name, relation, address."""
    line = re.sub(r"\s+", " ", raw_line).strip()
    if not line:
        return {"name": "", "relation": "", "address": ""}
    # Split on R/O or निवासी
    addr_m = re.search(r"\b(?:R/O|Resident\s*of|निवासी)\b[\s:\-–]*(.+)$", line, re.IGNORECASE)
    address = addr_m.group(1).strip() if addr_m else ""
    head = line[:addr_m.start()].strip(" ,;-") if addr_m else line

    rel_m = re.search(r"\b(S/O|W/O|D/O|पुत्र\s*श्री|पत्नी\s*श्री|पुत्री\s*श्री)\b\s*(.+)$", head, re.IGNORECASE)
    if rel_m:
        name = head[:rel_m.start()].strip(" ,;-")
        relation = f"{rel_m.group(1).strip()} {rel_m.group(2).strip()}"
    else:
        name = head
        relation = ""
    return {"name": name, "relation": relation, "address": address}


def prefill_form_from_document(source_text: str) -> Dict[str, Any]:
    """Extract structured Case Information Form fields from a new client's uploaded
    Sanction Letter / Notice PDF so the user can review and edit before drafting.
    Never hardcodes any default lender or client record.
    """
    text = source_text or ""
    form: Dict[str, Any] = {}

    form["loan_account_no"] = _first_match(r"((?:LAP|LAW|HL|LN|LOAN)[-–\s]?(?:[A-Z0-9]{2,6}[-–\s]?)?\d{2,8})", text)
    form["sanction_date"] = (
        _first_match(r"Date\s*(?:तारीख)?\s*[:\-]?\s*(\d{2}[-/]\d{2}[-/]\d{4})", text)
        or _first_match(r"Sanction\s*date\s*[:\-]?\s*(\d{2}[-/]\d{2}[-/]\d{4})", text)
    )
    form["sanction_amount"] = (
        _first_match(r"Loan\s*Sanction\s*Amount[^\n]*?\n[^\n]*?[₹Rs\.]*\s*([\d,]+(?:/-)?)", text)
        or _first_match(r"Sanctioned\s*Amount[^\n]*?[₹Rs\.]+\s*([\d,]+(?:/-)?)", text)
    )
    form["net_disbursal_amount"] = _first_match(r"Net\s*Disbursal\s*Amount[^\n]*?[₹Rs\.]+\s*([\d,]+(?:/-)?)", text)
    form["loan_product"] = _first_match(r"Loan\s*Category[^\n]*?\n?(?:ऋण\s*श्रेणी)?\s*([A-Za-z0-9\- ]+)", text)
    form["loan_purpose"] = _first_match(r"Purpose\s*of\s*Facility[^\n]*?\n?(?:सुविधा\s*का\s*उद्देश्य)?\s*([^\n]+)", text)

    # Lender (only if present in document)
    lender_line = _first_match(
        r"Details\s*of\s*Lender[^\n]*?\n(?:ऋणदाता[^\n]*\n)?([^\n(]+)", text
    )
    if lender_line:
        form["original_lender"] = lender_line.strip()

    # Borrower
    borrower_raw = _first_match(
        r"Details\s*of\s*the\s*Borrower[^\n]*?\n(?:गृहीता[^\n]*\n)?([^\n]+?)(?:Mobile|\n)", text
    )
    if borrower_raw:
        b = _split_name_relation_address(borrower_raw)
        form["client_name"] = b["name"]
        form["client_relation"] = b["relation"]
        form["client_address"] = b["address"]
    form["client_mobile"] = _first_match(r"Details\s*of\s*the\s*Borrower[\s\S]{0,200}?Mobile\s*No\s*[:\-]?\s*(\+?91?\s*\d{10})", text)

    # Co-borrowers
    co_list: List[Dict[str, str]] = []
    for idx in (1, 2, 3, 4):
        cb_raw = _first_match(
            rf"Details\s*of\s*the\s*Co-Borrower-{idx}[^\n]*?\n(?:सह[^\n]*\n)?([^\n]+?)(?:Mobile|\n)", text
        )
        if cb_raw and "...." not in cb_raw:
            co_list.append(_split_name_relation_address(cb_raw))
    form["co_borrowers"] = co_list

    # Guarantor
    guar_raw = _first_match(
        r"Details\s*of\s*the\s*Guarantor[^\n]*?\n(?:गारंटर[^\n]*\n)?([^\n]+?)(?:Mobile|\n)", text
    )
    if guar_raw:
        g = _split_name_relation_address(guar_raw)
        form["guarantor_name"] = g["name"]
        form["guarantor_relation"] = g["relation"]
        form["guarantor_address"] = g["address"]

    # Property
    form["property_owner"] = _first_match(r"Property\s*Owner\s*Name\s*[:\.\-]*\s*([A-Za-z\u0900-\u097F .]+)", text)
    form["property_details"] = _first_match(
        r"(Patta\s*No\.?[^\n]+(?:\n[^\n]*sq\.?\s*(?:yard|meter)[^\n]*)?)", text
    )

    # Optional notice dates if present
    form["npa_date"] = _first_match(r"(?:NPA|एन\.?पी\.?ए\.?)[^\n\d]*(\d{2}[-/]\d{2}[-/]\d{4})", text)
    form["sec_13_2_date"] = _first_match(r"13\s*\(2\)[^\n\d]*(\d{2}[-/]\d{2}[-/]\d{4})", text)
    form["sec_13_4_date"] = _first_match(r"13\s*\(4\)[^\n\d]*(\d{2}[-/]\d{2}[-/]\d{4})", text)
    form["total_claim_amount"] = _first_match(r"(?:कुल\s*राशि|Total\s*(?:Claim|Outstanding)|वसूल)[^\n\d]*([\d,]+(?:/-)?)", text)

    return form


# ---------------------------------------------------------------------------
# STRICT FORM-ONLY CONTEXT BUILDER & TEMPLATE RENDERER
# ---------------------------------------------------------------------------

BLANK_DATE = "____ / ____ / ____"
BLANK_AMT = "₹ ________/-"
BLANK_TEXT = "[________]"


def _val(form: Dict[str, Any], key: str, default: str = "") -> str:
    v = form.get(key, "")
    if v is None:
        return default
    s = str(v).strip()
    return s if s else default


def _build_borrowers_table_block(form: Dict[str, Any]) -> str:
    lines: List[str] = []
    name = _val(form, "client_name")
    rel = _val(form, "client_relation")
    addr = _val(form, "client_address")
    mob = _val(form, "client_mobile")

    if name:
        p1 = f"**1. {name}" + (f" {rel}**" if rel else "**")
        if addr:
            p1 += f"<br>निवासी– {addr}"
        if mob:
            p1 += f", मो.– {mob}"
        lines.append(p1)
    else:
        lines.append("**1. [ऋणी का नाम व पता]**")

    co_borrowers = form.get("co_borrowers") or []
    for idx, cb in enumerate(co_borrowers, start=2):
        if not isinstance(cb, dict):
            continue
        cn = str(cb.get("name", "")).strip()
        if not cn:
            continue
        cr = str(cb.get("relation", "")).strip()
        ca = str(cb.get("address", "")).strip()
        line = f"**{idx}. {cn}" + (f" {cr}**" if cr else "**")
        if ca:
            line += f"<br>निवासी– {ca}"
        lines.append(line)

    return "<br>".join(lines)


def _build_respondents_block(form: Dict[str, Any], doc_type: str) -> str:
    # For general notices/complaints with an explicit opposite_party_name when no borrower is entered
    if doc_type in ("legal_notice", "complaint", "court_application", "agreement") and _val(form, "opposite_party_name") and not _val(form, "client_name"):
        opp_name = _val(form, "opposite_party_name")
        opp_addr = _val(form, "opposite_party_address", "[पता]")
        return f"**1. {opp_name}**<br>   निवासी– {opp_addr}"

    lines: List[str] = []
    n = 1
    name = _val(form, "client_name")
    rel = _val(form, "client_relation")
    addr = _val(form, "client_address", "[पता]")
    if name:
        lines.append(f"**{n}. {name}" + (f" {rel}**" if rel else "**") + f"\n   निवासी– {addr}")
    else:
        lines.append("**1. [पक्षीकार / ऋणी का नाम व पता]**")
    n += 1

    for cb in (form.get("co_borrowers") or []):
        if not isinstance(cb, dict):
            continue
        cn = str(cb.get("name", "")).strip()
        if not cn:
            continue
        cr = str(cb.get("relation", "")).strip()
        ca = str(cb.get("address", "")).strip() or "[पता]"
        lines.append(f"**{n}. {cn}" + (f" {cr}**" if cr else "**") + f"\n   निवासी– {ca}")
        n += 1

    g_name = _val(form, "guarantor_name")
    if g_name:
        g_rel = _val(form, "guarantor_relation")
        g_addr = _val(form, "guarantor_address", "[पता]")
        lines.append(f"**{n}. {g_name}" + (f" {g_rel}**" if g_rel else "**") + f"\n   निवासी– {g_addr}")
        n += 1

    opp_name = _val(form, "opposite_party_name")
    if opp_name:
        opp_addr = _val(form, "opposite_party_address", "[पता]")
        lines.append(f"**{n}. {opp_name}**\n   निवासी– {opp_addr}")

    return "\n\n".join(lines)


def _build_guarantor_block(form: Dict[str, Any]) -> str:
    g_name = _val(form, "guarantor_name")
    if not g_name:
        return "[गारंटर का नाम व पता (यदि लागू हो)]"
    g_rel = _val(form, "guarantor_relation")
    g_addr = _val(form, "guarantor_address")
    g_mob = _val(form, "guarantor_mobile")
    out = f"**{g_name}" + (f" {g_rel}**" if g_rel else "**")
    if g_addr:
        out += f"<br>निवासी– {g_addr}"
    if g_mob:
        out += f", मो.– {g_mob}"
    return out


def _build_assignment_paragraphs(form: Dict[str, Any], applicant: str) -> Dict[str, str]:
    orig = _val(form, "original_lender")
    if orig and orig.lower() != applicant.lower():
        a_date = _val(form, "assignment_date", BLANK_DATE)
        r_date = _val(form, "assignment_reg_date", BLANK_DATE)
        trust = _val(form, "trust_name", "[____]")
        app_p = (
            f'यह कि समनुदेशक/हस्तांतरणकर्ता, **{orig}** (जिसे आगे समनुदेशक कहा जाएगा) ने SARFAESI ACT के प्रावधानों के तहत '
            f'उधारकर्ताओं की "वित्तीय आस्ति" को, उनसे जुड़े प्रतिभूति हित और उनमें मौजूदा सभी अधिकारों, मालिकाना हक और हितों के साथ '
            f'{applicant} को समनुदेश/हस्तांतरित कर दिया है। समनुदेशक ने दिनांक {a_date} को समनुदेश करार किया व दिनांक {r_date} को '
            f'विधिवत रजिस्टर्ड किया (ट्रस्ट–{trust})। इस समनुदेश के तहत SARFAESI ACT की धारा–5 के अनुसार, प्रार्थी अप्रार्थी का '
            f'"प्रतिभूत लेनदार" बन गया है और अपने नाम से रिकवरी की कार्यवाही करने का अधिकारी है।'
        )
        aff_p = (
            f'मैं शपथपूर्वक कथन करता हूँ कि समनुदेशक/हस्तांतरणकर्ता **{orig}** ने SARFAESI ACT की धारा–5 के तहत '
            f'दिनांक {a_date} के समनुदेश करार (पंजीकृत दिनांक {r_date}, ट्रस्ट–{trust}) द्वारा उधारकर्ताओं की वित्तीय आस्ति एवं '
            f'प्रतिभूति हित प्रार्थी **{applicant}** के पक्ष में समनुदेशित कर दिए हैं, जिससे प्रार्थी प्रतिभूत लेनदार की स्थिति में आ गया है।'
        )
        return {"app": app_p, "aff": aff_p, "sanction_lender": orig}

    app_p = (
        f'यह कि प्रार्थी **{applicant}** स्वयं मूल ऋणदाता एवं SARFAESI ACT, 2002 के अंतर्गत "प्रतिभूत लेनदार" है और '
        f'अप्रार्थीगण से बकाया राशि वसूलने तथा प्रतिभूति हित प्रवर्तित करने का पूर्ण विधिक अधिकार रखता है।'
    )
    aff_p = (
        f'मैं शपथपूर्वक कथन करता हूँ कि प्रार्थी **{applicant}** ने स्वयं उधारकर्ताओं को ऋण सुविधा प्रदान की है और '
        f'SARFAESI ACT की धारा–2(1)(zd) के अंतर्गत वैध प्रतिभूत लेनदार है।'
    )
    return {"app": app_p, "aff": aff_p, "sanction_lender": applicant}


def _build_context(form: Dict[str, Any], doc_type: str, jurisdiction: str, leave_physical_dates_blank: bool) -> Dict[str, str]:
    court = _val(form, "court_name")
    dist = _val(form, "district_state")
    if court and dist:
        court_heading = f"{court},\nजिला– {dist}"
    elif court:
        court_heading = court
    elif jurisdiction.strip():
        court_heading = jurisdiction.strip()
    else:
        court_heading = "[न्यायालय / मजिस्ट्रेट का नाम व जिला]"

    applicant = _val(form, "applicant_name", "[प्रार्थी बैंक / संस्था का नाम]")
    applicant_addr = _val(form, "applicant_address", "[पंजीकृत / कॉर्पोरेट कार्यालय का पता]")
    applicant_desc = (
        f"निगमित एवं पंजीकृत वित्तीय संस्था/कंपनी, जिसका कार्यालय {applicant_addr} पर स्थित व कार्यरत है।"
        if _val(form, "applicant_address")
        else "[प्रार्थी संस्था के निगमन एवं पंजीकृत कार्यालय का विवरण]"
    )

    ao_name = _val(form, "authorized_officer_name", "[प्राधिकृत अधिकारी का नाम]")
    ao_age = _val(form, "authorized_officer_age", "____")
    ao_desig = _val(form, "authorized_officer_designation", "अधिकृत अधिकारी")
    ao_addr = _val(form, "authorized_officer_address", "[पता]")
    ao_full = f"{ao_name}, उम्र–{ao_age} वर्ष, पद– {ao_desig}, निवासी– {ao_addr}" if _val(form, "authorized_officer_name") else "[प्राधिकृत अधिकारी का नाम, उम्र, पद व पता]"

    sanction_amt = _val(form, "sanction_amount")
    sanction_words = _val(form, "sanction_amount_words")
    net_disb = _val(form, "net_disbursal_amount")
    if sanction_amt:
        amt_disp = f"₹ {sanction_amt}" + (f" (अक्षरे {sanction_words})" if sanction_words else "")
        amt_table = f"RS. {sanction_amt}" + (f"<br>({sanction_words})" if sanction_words else "")
        if net_disb:
            amt_disp += f" *(शुद्ध वितरित: ₹ {net_disb})*"
            amt_table += f"<br>Net Disbursal: Rs. {net_disb}"
    else:
        amt_disp = BLANK_AMT
        amt_table = BLANK_AMT

    claim_amt = _val(form, "total_claim_amount")
    claim_words = _val(form, "total_claim_words")
    if claim_amt:
        claim_disp = f"₹ {claim_amt}" + (f" (अक्षरे {claim_words})" if claim_words else "")
    else:
        claim_disp = BLANK_AMT

    assign = _build_assignment_paragraphs(form, applicant)

    # Physical fill dates ALWAYS remain blank when leave_physical_dates_blank is True
    physical_date = BLANK_DATE if leave_physical_dates_blank else _val(form, "physical_date", BLANK_DATE)
    case_number = BLANK_TEXT.replace("[", "").replace("]", "") + " / ____" if leave_physical_dates_blank and not _val(form, "case_number") else _val(form, "case_number", "________ / ____")

    return {
        "loan_account_no": _val(form, "loan_account_no", "[ऋण खाता संख्या]"),
        "applicant_name": applicant,
        "applicant_address": applicant_addr,
        "applicant_description": applicant_desc,
        "lender_for_sanction": assign["sanction_lender"],
        "assignment_paragraph_app": assign["app"],
        "assignment_paragraph_affidavit": assign["aff"],
        "authorized_officer_name": ao_name,
        "authorized_officer_age": ao_age,
        "authorized_officer_full": ao_full,
        "advocate_name": _val(form, "advocate_name", "[अधिवक्ता का नाम]"),
        "court_heading": court_heading,
        "case_number": case_number,
        "police_station": _val(form, "police_station", "[सम्बन्धित पुलिस थाना]"),
        "client_name": _val(form, "client_name", "[क्लाइंट / मुख्य ऋणी का नाम]"),
        "client_relation": _val(form, "client_relation", "[पुत्र/पत्नी श्री ________]"),
        "client_address": _val(form, "client_address", "[निवास पता]"),
        "client_mobile": _val(form, "client_mobile", "[मोबाइल नंबर]"),
        "borrowers_table_block": _build_borrowers_table_block(form),
        "respondents_numbered_block": _build_respondents_block(form, doc_type),
        "guarantor_block": _build_guarantor_block(form),
        "loan_product": _val(form, "loan_product", "Loan - Secured"),
        "loan_purpose": _val(form, "loan_purpose", "[ऋण उद्देश्य]"),
        "sanction_date": _val(form, "sanction_date", BLANK_DATE),
        "sanction_amount_display": amt_disp,
        "sanction_amount_table": amt_table,
        "npa_date": _val(form, "npa_date", BLANK_DATE),
        "sec_13_2_date": _val(form, "sec_13_2_date", BLANK_DATE),
        "sec_13_2_served": _val(form, "sec_13_2_served", "[SERVED / स्थिति लिखें]"),
        "sec_13_4_date": _val(form, "sec_13_4_date", BLANK_DATE),
        "sec_13_4_served": _val(form, "sec_13_4_served", "[SERVED / स्थिति लिखें]"),
        "total_claim_display": claim_disp,
        "claim_cutoff_date": _val(form, "claim_cutoff_date", BLANK_DATE),
        "interest_from_date": _val(form, "interest_from_date", BLANK_DATE),
        "mortgage_date": _val(form, "mortgage_date", BLANK_DATE),
        "property_owner": _val(form, "property_owner", _val(form, "client_name", "[स्वत्वाधिकारी का नाम]")),
        "property_details": _val(form, "property_details", "[बंधक / विवादित सम्पत्ति का पूर्ण विवरण व क्षेत्रफल]"),
        "boundary_east": _val(form, "boundary_east", "[________]"),
        "boundary_west": _val(form, "boundary_west", "[________]"),
        "boundary_north": _val(form, "boundary_north", "[________]"),
        "boundary_south": _val(form, "boundary_south", "[________]"),
        "subject": _val(form, "subject", "[प्रकरण का विषय]"),
        "facts_summary": _val(form, "facts_summary", "[केस फॉर्म में दिए गए तथ्यों का विवरण]"),
        "relief_sought": _val(form, "relief_sought", "[वांछित अनुतोष / प्रार्थना]"),
        "place": _val(form, "place", "________"),
        "physical_date": physical_date,
        # Generic fallback tokens for custom uploaded templates
        "date_placeholder": BLANK_DATE,
        "amount_placeholder": BLANK_AMT,
    }


def _collect_missing_fields(form: Dict[str, Any], doc_type: str) -> List[str]:
    missing: List[str] = []
    if not _val(form, "client_name") and not _val(form, "opposite_party_name"):
        missing.append("क्लाइंट / मुख्य ऋणी / पक्षकार का नाम (Client / Borrower Name)")
    if not _val(form, "client_address") and not _val(form, "opposite_party_address"):
        missing.append("क्लाइंट / पक्षकार का पूरा पता (Address)")
    if not _val(form, "applicant_name"):
        missing.append("प्रार्थी / बैंक / संस्था का नाम (Applicant / Lender Name)")
    if not _val(form, "court_name") and not _val(form, "district_state"):
        missing.append("न्यायालय का नाम एवं जिला (Court & Jurisdiction)")

    if doc_type in ("sarfaesi_14", "loan_recovery"):
        if not _val(form, "loan_account_no"):
            missing.append("ऋण खाता / आवेदन संख्या (Loan Account / Application No.)")
        if not _val(form, "sanction_date"):
            missing.append("ऋण स्वीकृति दिनांक (Sanction Date)")
        if not _val(form, "sanction_amount"):
            missing.append("स्वीकृत ऋण राशि (Sanctioned Amount)")
        if not _val(form, "npa_date"):
            missing.append("NPA घोषित होने की दिनांक (Date of NPA)")
        if not _val(form, "total_claim_amount"):
            missing.append("वसूल की जाने वाली कुल बकाया दावा राशि (Total Claim Amount)")
        if not _val(form, "property_details"):
            missing.append("बंधक सम्पत्ति का विवरण (Property Description)")

    if doc_type == "sarfaesi_14":
        if not _val(form, "sec_13_2_date"):
            missing.append("धारा 13(2) डिमांड नोटिस की दिनांक एवं तामील")
        if not _val(form, "sec_13_4_date"):
            missing.append("धारा 13(4) पजेशन नोटिस की दिनांक एवं प्रकाशन")
        if not _val(form, "police_station"):
            missing.append("सम्बन्धित पुलिस थाना (Police Station)")
        if not any(_val(form, k) for k in ("boundary_east", "boundary_west", "boundary_north", "boundary_south")):
            missing.append("सम्पत्ति की चतुःसीमा (East, West, North, South Boundaries)")
        if not _val(form, "authorized_officer_name"):
            missing.append("प्राधिकृत अधिकारी का नाम, उम्र व पता (Authorized Officer)")
    return missing


def _render_template_text(template_markdown: str, ctx: Dict[str, str]) -> str:
    """Replace {{key}} placeholders strictly from Case Information Form context."""
    def _sub(m: re.Match) -> str:
        key = m.group(1)
        return ctx.get(key, f"[{key}]")

    rendered = re.sub(r"\{\{([a-z0-9_]+)\}\}", _sub, template_markdown)
    return rendered


def _applicable_laws_for(doc_type: str) -> List[str]:
    if doc_type == "sarfaesi_14":
        return [
            "SARFAESI Act, 2002 (Sections 3, 5, 13(2), 13(4), 14)",
            "Security Interest (Enforcement) Rules, 2002 (Rule 8)",
            "Enforcement of Security Interest and Recovery of Debts Laws (Amendment) Act, 2016 (Act 44 of 2016, Sec. 12)",
            "Authorised Officer, Indian Bank v. D. Visalakshi, (2019) 20 SCC 47",
        ]
    if doc_type == "loan_recovery":
        return [
            "Code of Civil Procedure, 1908 (Order XXXVII / Civil Recovery)",
            "Indian Contract Act, 1872",
            "Limitation Act, 1963",
        ]
    if doc_type == "complaint":
        return [
            "Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)",
            "Bharatiya Nyaya Sanhita, 2023 (BNS)",
            "Bharatiya Sakshya Adhiniyam, 2023 (BSA)",
        ]
    return [
        "Code of Civil Procedure, 1908 (CPC)",
        "Bharatiya Sakshya Adhiniyam, 2023 (BSA)",
        "Indian Contract Act, 1872 / Applicable Rajasthan & Central Laws",
    ]


# ---------------------------------------------------------------------------
# MAIN ENTRYPOINT
# ---------------------------------------------------------------------------

def generate_legal_draft(
    doc_type: str = "sarfaesi_14",
    language: str = "formal_hindi",
    jurisdiction: str = "",
    sample_text: str = "",
    source_text: str = "",
    user_notes: str = "",
    overrides: Optional[Dict[str, str]] = None,
    case_form: Optional[Dict[str, Any]] = None,
    template_id: str = "",
    leave_physical_dates_blank: bool = True,
    api_key: Optional[str] = None,
    model: str = "gemini-2.5-flash",
) -> Dict[str, Any]:
    """Generate a legal document strictly from the new client's Case Information Form,
    treating any uploaded PDF purely as a reusable layout/legal-wording template."""

    # Merge legacy overrides into case_form if provided (backwards compatibility)
    form: Dict[str, Any] = dict(case_form or {})
    if overrides:
        mapping = {
            "applicant_name": "applicant_name",
            "authorized_officer": "authorized_officer_name",
            "advocate_name": "advocate_name",
            "police_station": "police_station",
            "npa_date": "npa_date",
            "sec_13_2_date": "sec_13_2_date",
            "sec_13_4_date": "sec_13_4_date",
            "total_claim": "total_claim_amount",
            "boundaries": "property_details",
            "sec_13_2_served": "sec_13_2_served",
            "sec_13_4_served": "sec_13_4_served",
            "title_holder": "property_owner",
        }
        for ok, fk in mapping.items():
            if overrides.get(ok) and not form.get(fk):
                form[fk] = overrides[ok]

    # Backwards-compat: if a caller (like an old unit test) passed source_text with NO form data,
    # prefill ephemeral form from that request's source_text without persisting anything.
    if source_text.strip() and not any(
        _val(form, k) for k in ("client_name", "loan_account_no", "applicant_name", "opposite_party_name", "facts_summary")
    ):
        extracted_ephemeral = prefill_form_from_document(source_text)
        for k, v in extracted_ephemeral.items():
            if v and not form.get(k):
                form[k] = v

    if user_notes.strip() and not _val(form, "facts_summary"):
        form["facts_summary"] = user_notes.strip()

    # Resolve template strictly as a layout/wording template (no client data!)
    tpl_obj = get_template(template_id) if template_id else None
    if tpl_obj:
        template_body = tpl_obj["body_markdown"]
        template_name = tpl_obj["name"]
    elif sample_text.strip():
        template_body = parameterize_uploaded_template(sample_text)["body_markdown"]
        template_name = "Uploaded Sample Template (Parameterized)"
    else:
        tpl_obj = get_default_template_for_type(doc_type)
        template_body = tpl_obj["body_markdown"]
        template_name = tpl_obj["name"]

    ctx = _build_context(form, doc_type=doc_type, jurisdiction=jurisdiction, leave_physical_dates_blank=leave_physical_dates_blank)
    missing = _collect_missing_fields(form, doc_type)

    resolved_key = (api_key or os.environ.get("GEMINI_API_KEY") or "").strip()
    if resolved_key:
        lang_rule = LANGUAGE_GUIDANCE.get(language, LANGUAGE_GUIDANCE["formal_hindi"])
        prompt = f"""Generate a court-ready Indian legal document for a NEW client.

STRICT ISOLATION RULES:
1. Generate the document ONLY from the NEW CLIENT CASE INFORMATION FORM below.
2. Treat the TEMPLATE strictly as a structure, heading, and legal-wording reference. NEVER copy any old client names, addresses, loan numbers, amounts, or dates from the template.
3. Keep all statutory and formal legal wording intact.
4. Leave physical fill dates (filing date, verification date, affidavit date, signature date) and any missing dates BLANK (`____ / ____ / ____`). NEVER insert today's date or invent any number/date.

REQUEST SETTINGS:
- Document Type: {doc_type}
- Template Selected: {template_name}
- Target Language: {language} — {lang_rule}
- Leave Physical Dates Blank: {leave_physical_dates_blank}

NEW CLIENT CASE INFORMATION FORM (SOLE SOURCE OF FACTS):
{json.dumps(form, ensure_ascii=False, indent=2)}

REUSABLE TEMPLATE (LAYOUT & LEGAL WORDING ONLY):
{template_body[:22000]}
"""
        result = _call_gemini_api(prompt, api_key=resolved_key, model=model)
        result["engine_mode"] = f"gemini:{model}"
        result["template_used"] = template_name
        return result

    draft_md = _render_template_text(template_body, ctx)

    warnings = [
        "यह दस्तावेज़ केवल वर्तमान क्लाइंट के 'Case Information Form' डेटा से तैयार किया गया है; अपलोड किए गए PDF केवल टेम्पलेट के रूप में उपयोग हुए हैं।",
        "भौतिक रूप से भरी जाने वाली तिथियाँ (दिनांक व हस्ताक्षर) जानबूझकर रिक्त (`____ / ____ / ____`) छोड़ी गई हैं।",
        "न्यायालय में दाखिल करने से पूर्व किसी योग्य अधिवक्ता से मसौदे की समीक्षा अवश्य कराएं।",
    ]
    if doc_type == "sarfaesi_14":
        warnings.append(
            "SARFAESI Act धारा 14(1) के अनुसार क्षेत्राधिकार उस CJM/DM न्यायालय का होता है जहाँ प्रतिभूत सम्पत्ति स्थित है (Authorised Officer, Indian Bank v. D. Visalakshi, (2019) 20 SCC 47)।"
        )

    fact_rows = [
        {"field": k, "value": str(v)}
        for k, v in form.items()
        if v and not isinstance(v, (list, dict))
    ]
    if form.get("co_borrowers"):
        fact_rows.append({"field": "co_borrowers_count", "value": str(len(form["co_borrowers"]))})

    return {
        "document_type": template_name,
        "template_used": template_name,
        "applicable_laws": _applicable_laws_for(doc_type),
        "jurisdiction": ctx["court_heading"].replace("\n", ", "),
        "extracted_facts": fact_rows,
        "missing_information": missing,
        "discrepancies_and_warnings": warnings,
        "annexure_list": [
            "P-1: Authority Letter / Vakalatnama",
            "P-2: Sanction Letter / Key Agreement",
            "P-3: Executed Loan Agreement",
            "P-4: Guarantee / Security / Title Documents",
            "P-5: Demand / Legal Notice with RPAD & Track Report",
            "P-6: Possession Notice / Publication & Panchnama (if SARFAESI)",
            "P-7: Statement of Account",
            "P-8: Assignment Agreement (if applicable)",
            "P-9: Property Ownership / Patta / Mortgage Deed",
            "P-10: Registration / RBI Certificate (if applicable)",
        ],
        "draft_markdown": draft_md,
        "engine_mode": "offline_template_form",
    }
