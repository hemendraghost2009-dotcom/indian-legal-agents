"""Bidirectional Kruti Dev 010 <-> Unicode Devanagari converter and detector."""

import re

# Ordered Kruti Dev -> Unicode replacement pairs (longer/specific tokens first)
KD_TO_UNI_CONSONANTS = [
    ("d+k", "क़ा"), ("d+", "क़"),
    ("[k+", "ख़"), ("[+", "ख़्"),
    ("x+", "ग़"),
    ("t+", "ज़"),
    ("M+", "ड़"), ("<+", "ढ़"),
    ("Q+", "फ़"),
    ("fn", "दि"),  # handled carefully below via 'f' rule too, avoid premature match
]

# Full table derived from standard Kruti Dev 010 Remington layout
_KD_MAP = [
    # Punctuation / digits / special
    ("¼", "("), ("½", ")"), ("&", "-"), ("]", ","), ("@", "/"),
    (";", ":"), ("%", ":"), ("A", "।"), ("?", "?"), ("!", "!"),
    ("^^", "“"), ("**", "”"), ("^", "‘"), ("*", "’"),
    ("=", "त्र"),
    # Conjuncts & special glyphs
    ("Jh", "श्री"),
    ("J", "श्र"),
    ("K", "ज्ञ"),
    ("{k", "क्ष"), ("{", "क्ष्"),
    ("Ùk", "त्त"), ("Ù", "त्त्"),
    ("Dr", "क्त"), ("ä", "क्त"),
    ("}", "द्व"),
    ("n~;", "द्य"), ("|;", "द्य"), ("|", "द्य"),
    ("Vª", "ट्र"), ("Bª", "ठ्र"), ("Mª", "ड्र"), ("<ª", "ढ्र"), ("nª", "द्र"),
    ("æ", "द्र"),
    ("iz", "प्र"), ("dz", "क्र"), ("xz", "ग्र"), ("oz", "व्र"), ("ez", "म्र"),
    ("Hkz", "भ्र"), ("/kz", "ध्र"), ("lz", "स्र"), ("cz", "ब्र"), ("iz", "प्र"),
    # Independent vowels
    ("vkS", "औ"), ("vks", "ओ"), ("vk", "आ"), ("v", "अ"),
    ("bZ", "ई"), ("b", "इ"),
    ("m", "उ"), ("Å", "ऊ"),
    ("_", "ऋ"),
    (",s", "ऐ"), (",", "ए"),
    ("vks", "ओ"), ("vkS", "औ"),
    # Consonants with vertical bar (k)
    ("[k+", "ख़"), ("[k", "ख"),
    ("?k", "घ"),
    ("pk", "चा"), ("p", "च"),
    ("Nk", "छा"), ("N", "छ"),
    ("t+", "ज़"), ("t", "ज"),
    (">", "झ"),
    ("´", "ञ"),
    ("V", "ट"), ("B", "ठ"), ("M+", "ड़"), ("M", "ड"), ("<+", "ढ़"), ("<", "ढ"),
    (".k", "ण"), (".", "ण्"),
    ("rk", "ता"), ("r", "त"),
    ("Fk", "थ"), ("F", "थ्"),
    ("nk", "दा"), ("n", "द"),
    ("/k", "ध"), ("/", "ध्"),
    ("uk", "ना"), ("u", "न"),
    ("ik", "पा"), ("i", "प"),
    ("Q+", "फ़"), ("Q", "फ"),
    ("ck", "बा"), ("c", "ब"),
    ("Hkk", "भा"), ("Hk", "भ"), ("H", "भ्"),
    ("ek", "मा"), ("e", "म"),
    (";k", "या"), (";", "य"),
    ("jk", "रा"), ("j", "र"),
    ("yk", "ला"), ("y", "ल"),
    ("ok", "वा"), ("o", "व"),
    ("'k", "श"), ("'", "श्"),
    ('"k', "ष"), ('"', "ष्"),
    ("lk", "सा"), ("l", "स"),
    ("g", "ह"),
    ("d+", "क़"), ("d", "क"),
    ("x+", "ग़"), ("x", "ग"),
    ("[", "ख्"), ("?", "घ्"), ("P", "च्"), ("T", "ज्"),
    ("R", "त्"), ("U", "न्"), ("I", "प्"), ("C", "ब्"),
    ("E", "म्"), ("Y", "ल्"), ("O", "व्"), ("L", "स्"),
    ("`", "ृ"), ("~", "्"),
    # Vowel signs (matras)
    ("kS", "ौ"), ("ks", "ो"), ("k", "ा"),
    ("h", "ी"), ("q", "ु"), ("w", "ू"),
    ("s", "े"), ("S", "ै"),
    ("a", "ं"), ("¡", "ँ"), (":", "ः"),
    ("ª", "्र"), ("z", "्र"),
]

# Pre-build ordered lookup (note: handle `f` short-i and `Z` reph structurally)
_SINGLE_TOKENS = [
    ("¼", "("), ("½", ")"), ("&", "-"), ("]", ","), ("@", "/"),
    ("-", "."), ("%", ":"), ("A", "।"), ("?", "?"), ("!", "!"),
    ("^^", "“"), ("**", "”"), ("~", "्"),
    ("vkS", "औ"), ("vks", "ओ"), ("vk", "आ"), ("v", "अ"),
    ("bZ", "ई"), ("b", "इ"), ("Å", "ऊ"), ("m", "उ"), ("_", "ऋ"),
    (",s", "ऐ"), (",", "ए"),
    ("Jh", "श्री"), ("J", "श्र"), ("K", "ज्ञ"),
    ("{k", "क्ष"), ("{", "क्ष्"),
    ("Ù", "त्त्"), ("ä", "क्त"), ("}", "द्व"), ("|", "द्य"), ("æ", "द्र"),
    ("Vª", "ट्र"), ("Bª", "ठ्र"), ("Mª", "ड्र"), ("<ª", "ढ्र"),
    ("d+", "क़"), ("[k+", "ख़"), ("x+", "ग़"), ("t+", "ज़"), ("M+", "ड़"), ("<+", "ढ़"), ("Q+", "फ़"),
    ("[k", "ख"), ("?k", "घ"), (".k", "ण"), ("Fk", "थ"), ("/k", "ध"),
    ("Hk", "भ"), ("'k", "श"), ('"k', "ष"),
    ("d", "क"), ("[", "ख्"), ("x", "ग"), ("?", "घ्"), ("³", "ङ"),
    ("p", "च"), ("N", "छ"), ("t", "ज"), (">", "झ"), ("´", "ञ"),
    ("V", "ट"), ("B", "ठ"), ("M", "ड"), ("<", "ढ"), (".", "ण्"),
    ("r", "त"), ("F", "थ्"), ("n", "द"), ("/", "ध्"), ("u", "न"),
    ("i", "प"), ("Q", "फ"), ("c", "ब"), ("H", "भ्"), ("e", "म"),
    (";", "य"), ("j", "र"), ("y", "ल"), ("o", "व"),
    ("'", "श्"), ('"', "ष्"), ("l", "स"), ("g", "ह"),
    ("R", "त्"), ("U", "न्"), ("I", "प्"), ("C", "ब्"), ("E", "म्"), ("Y", "ल्"), ("O", "व्"), ("L", "स्"),
    ("=", "त्र"),
    ("kS", "ौ"), ("ks", "ो"), ("k", "ा"),
    ("h", "ी"), ("q", "ु"), ("w", "ू"), ("`", "ृ"),
    ("s", "े"), ("S", "ै"),
    ("a", "ं"), ("¡", "ँ"),
    ("z", "्र"), ("ª", "्र"),
]


_DEVANAGARI_CONSONANTS = set("कखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसहक़ख़ग़ज़ड़ढ़फ़")
_DEVANAGARI_MATRAS = set("ािीुूृेैोौंँः़्")


def looks_like_krutidev(text: str) -> bool:
    """Heuristic detector for legacy Kruti Dev 010 encoded text."""
    if not text or len(text.strip()) < 10:
        return False
    # If text already has substantial Devanagari Unicode, only small mixed snippets exist
    deva_count = sum(1 for ch in text if "\u0900" <= ch <= "\u097F")
    kd_markers = ["vk", "iz", "ds ", "dks ", "gS", "ugha", "fnukad", "izkFkhZ", "vizkFkhZ", "¼", "½", "l soke"]
    hits = sum(1 for m in kd_markers if m in text)
    if hits >= 2 and deva_count < len(text) * 0.25:
        return True
    return False


def krutidev_to_unicode(text: str) -> str:
    """Convert Kruti Dev 010 ASCII-mapped Hindi text to Unicode Devanagari."""
    if not text:
        return ""
    # Preserve ASCII English tokens inside parentheses or all-caps codes like SARFAESI, CFM, LAP-ALW-348
    # Process line by line
    out_chars = []
    i = 0
    n = len(text)
    pending_short_i = False

    # Build lookup dict by first char -> sorted keys desc
    by_first = {}
    for k, v in _SINGLE_TOKENS:
        by_first.setdefault(k[0], []).append((k, v))
    for ch_key in by_first:
        by_first[ch_key].sort(key=lambda kv: len(kv[0]), reverse=True)

    while i < n:
        ch = text[i]
        # Preserve newlines/spaces/digits
        if ch in " \t\r\n0123456789":
            if pending_short_i:
                out_chars.append("ि")
                pending_short_i = False
            out_chars.append(ch)
            i += 1
            continue

        # Short 'f' (ि) precedes the consonant/conjunct it attaches to
        if ch == "f":
            pending_short_i = True
            i += 1
            continue

        # Reph 'Z' sits after the consonant (+ optional matra/anusvara) in Kruti Dev -> 'र्' before that syllable
        if ch == "Z":
            if pending_short_i:
                out_chars.append("ि")
                pending_short_i = False
            # Walk back over matras/nukta to find the start of the previous consonant/conjunct
            pos = len(out_chars) - 1
            while pos >= 0 and out_chars[pos] in _DEVANAGARI_MATRAS:
                pos -= 1
            if pos >= 0:
                # Also walk back across halant-linked half-consonants
                while pos >= 2 and out_chars[pos - 1] == "्":
                    pos -= 2
                out_chars.insert(pos, "र्")
            else:
                out_chars.append("र्")
            i += 1
            continue

        matched = False
        for k, v in by_first.get(ch, []):
            if text.startswith(k, i):
                # Special handling: if `pending_short_i` is active, append `ि` after this consonant (unless it ends with halant)
                if k == ";" and (not out_chars or out_chars[-1] in " \t\n"):
                    # Wait: `;` in Kruti Dev is य (`;g` = यह), NOT colon! Colon is `%` or `ः`
                    pass
                out_chars.append(v)
                i += len(k)
                matched = True
                if pending_short_i and not v.endswith("्"):
                    out_chars.append("ि")
                    pending_short_i = False
                break

        if not matched:
            if pending_short_i:
                out_chars.append("ि")
                pending_short_i = False
            out_chars.append(ch)
            i += 1

    if pending_short_i:
        out_chars.append("ि")

    result = "".join(out_chars)
    # Clean up common Kruti Dev halant+aa artifacts like '्ा' -> ''
    result = result.replace("्ा", "")
    # Fix `र्` before `ि` or after `ि` ordering: Unicode expects `र्` + consonant + `ि`
    result = re.sub(r"([क-ह]़?)िर्", r"र्\1ि", result)
    return result


# --- Unicode Devanagari -> Kruti Dev 010 ---

_UNI_HALF_CONSONANTS = {
    "क्": "D", "ख्": "[", "ग्": "X", "घ्": "?",
    "च्": "P", "ज्": "T", "झ्": ">~",
    "ट्": "V~", "ठ्": "B~", "ड्": "M~", "ढ्": "<~", "ण्": ".",
    "त्": "R", "थ्": "F", "द्": "n~", "ध्": "/", "न्": "U",
    "प्": "I", "फ्": "Q~", "ब्": "C", "भ्": "H", "म्": "E",
    "य्": ";~", "र्": "Z", "ल्": "Y", "व्": "O",
    "श्": "'", "ष्": '"', "स्": "L", "ह्": "g~",
    "क्ष्": "{", "त्र्": "=k~", "ज्ञ्": "K~", "श्र्": "J~",
}

_UNI_CONSONANTS = {
    "क": "d", "ख": "[k", "ग": "x", "घ": "?k", "ङ": "³",
    "च": "p", "छ": "N", "ज": "t", "झ": ">", "ञ": "´",
    "ट": "V", "ठ": "B", "ड": "M", "ढ": "<", "ण": ".k",
    "त": "r", "थ": "Fk", "द": "n", "ध": "/k", "न": "u",
    "प": "i", "फ": "Q", "ब": "c", "भ": "Hk", "म": "e",
    "य": ";", "र": "j", "ल": "y", "व": "o",
    "श": "'k", "ष": '"k', "स": "l", "ह": "g",
    "क़": "d+", "ख़": "[k+", "ग़": "x+", "ज़": "t+",
    "ड़": "M+", "ढ़": "<+", "फ़": "Q+",
}

_UNI_CONJUNCTS = {
    "श्री": "Jh",
    "श्र": "J",
    "ज्ञ": "K",
    "क्ष": "{k",
    "त्र": "=",
    "त्त": "Ùk",
    "क्त": "ä",
    "द्व": "}",
    "द्य": "|",
    "द्र": "æ",
    "प्र": "iz",
    "क्र": "dz",
    "ग्र": "xz",
    "व्र": "oz",
    "म्र": "ez",
    "भ्र": "Hkz",
    "ध्र": "/kz",
    "घ्र": "?kz",
    "स्र": "lz",
    "ब्र": "cz",
    "फ्र": "Qz",
    "ट्र": "Vª",
    "ठ्र": "Bª",
    "ड्र": "Mª",
    "ढ्र": "<ª",
    "ह्र": "gª",
}

_UNI_VOWELS = {
    "अ": "v", "आ": "vk", "इ": "b", "ई": "bZ",
    "उ": "m", "ऊ": "Å", "ऋ": "_",
    "ए": ",", "ऐ": ",s", "ओ": "vks", "औ": "vkS",
    "अं": "va", "अः": "v%",
}

_UNI_MATRAS = {
    "ा": "k", "ी": "h", "ु": "q", "ू": "w",
    "ृ": "`", "े": "s", "ै": "S", "ो": "ks", "ौ": "kS",
    "ं": "a", "ँ": "¡", "ः": "%", "्": "~",
}

_UNI_PUNCT = {
    "(": "¼", ")": "½", "-": "&", ",": "]", "/": "@", ".": "-",
    ":": "%", "।": "A", "“": "^^", "”": "**",
    "‘": "^", "’": "*",
}


def _is_devanagari_char(ch: str) -> bool:
    return "\u0900" <= ch <= "\u097F"


def unicode_to_krutidev(text: str) -> str:
    """Convert Unicode Devanagari Hindi text to Kruti Dev 010 ASCII encoding.

    Preserves ASCII English words, numbers, URLs, and whitespace cleanly.
    """
    if not text:
        return ""

    # Tokenize into Devanagari runs vs ASCII/other runs so English tokens like
    # SARFAESI, CFM-ARC, LAP-ALW-348, 29/02/2024 stay untouched in English context,
    # while Hindi punctuation around Hindi words converts cleanly.
    out = []
    i = 0
    n = len(text)

    sorted_conjuncts = sorted(_UNI_CONJUNCTS.keys(), key=len, reverse=True)

    while i < n:
        ch = text[i]

        # Check ASCII / English words & numbers: leave English letters & digits intact
        if ch.isascii():
            # Convert punctuation only if adjacent to Devanagari
            if ch in _UNI_PUNCT:
                prev_deva = i > 0 and _is_devanagari_char(text[i - 1])
                next_deva = i + 1 < n and _is_devanagari_char(text[i + 1])
                if prev_deva or next_deva or ch in ("(", ")"):
                    # Keep '/' in dates like 29/02/2024 untouched
                    if ch == "/" and ((i > 0 and text[i - 1].isdigit()) or (i + 1 < n and text[i + 1].isdigit())):
                        out.append(ch)
                    elif ch == "." and not prev_deva:
                        out.append(ch)
                    elif ch == "-" and ((i > 0 and text[i - 1].isascii() and text[i - 1].isalpha()) or (i + 1 < n and text[i + 1].isascii() and text[i + 1].isalpha())):
                        out.append(ch)
                    elif ch in ("(", ")") and ((i > 0 and text[i - 1].isascii() and text[i - 1].isalpha()) or (i + 1 < n and text[i + 1].isascii() and text[i + 1].isalpha())):
                        out.append(ch)
                    else:
                        out.append(_UNI_PUNCT[ch])
                else:
                    out.append(ch)
            else:
                out.append(ch)
            i += 1
            continue

        if ch in _UNI_PUNCT:
            out.append(_UNI_PUNCT[ch])
            i += 1
            continue

        # Handle Reph: 'र्' + consonant cluster (+ optional matra/ि)
        if text.startswith("र्", i) and i + 2 < n and _is_devanagari_char(text[i + 2]):
            # Consume the following syllable and place 'Z' after its base + vowel sign
            i += 2
            syllable_kd, consumed = _convert_syllable(text, i, sorted_conjuncts)
            out.append(syllable_kd + "Z")
            i += consumed
            continue

        # Handle independent vowels
        matched_vowel = False
        for v in ("अं", "अः"):
            if text.startswith(v, i):
                out.append(_UNI_VOWELS[v])
                i += len(v)
                matched_vowel = True
                break
        if matched_vowel:
            continue
        if ch in _UNI_VOWELS:
            out.append(_UNI_VOWELS[ch])
            i += 1
            continue

        # Handle consonant/conjunct syllable (including short 'ि' placement)
        if ch in _UNI_CONSONANTS or any(text.startswith(c, i) for c in sorted_conjuncts):
            syllable_kd, consumed = _convert_syllable(text, i, sorted_conjuncts)
            out.append(syllable_kd)
            i += consumed
            continue

        if ch in _UNI_MATRAS:
            out.append(_UNI_MATRAS[ch])
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def _convert_syllable(text: str, start: int, sorted_conjuncts: list) -> tuple:
    """Convert one consonant/conjunct + trailing matras, placing 'f' before cluster for 'ि'."""
    i = start
    n = len(text)
    parts = []
    has_short_i = False

    # Collect half-consonants leading into a full consonant or conjunct
    while i < n:
        # Check conjunct first
        conj_hit = None
        for c in sorted_conjuncts:
            if text.startswith(c, i):
                conj_hit = c
                break
        if conj_hit:
            # Check if followed by halant (half conjunct)
            if i + len(conj_hit) < n and text[i + len(conj_hit)] == "्":
                parts.append(_UNI_CONJUNCTS[conj_hit] + "~")
                i += len(conj_hit) + 1
                continue
            parts.append(_UNI_CONJUNCTS[conj_hit])
            i += len(conj_hit)
            break

        # Check nukta consonant (2 chars) or single consonant
        cons = None
        if i + 1 < n and text[i + 1] == "़" and text[i:i + 2] in _UNI_CONSONANTS:
            cons = text[i:i + 2]
        elif text[i] in _UNI_CONSONANTS:
            cons = text[i]

        if cons:
            # Check general rakar: consonant + ् + र (when not already matched in _UNI_CONJUNCTS)
            if text.startswith(cons + "्र", i):
                rakar_mark = "ª" if cons in ("ट", "ठ", "ड", "ढ", "छ", "द", "ह") else "z"
                parts.append(_UNI_CONSONANTS[cons] + rakar_mark)
                i += len(cons) + 2
                break
            # Check if followed by halant and another consonant (half form)
            if i + len(cons) < n and text[i + len(cons)] == "्":
                half_key = cons + "्"
                # If followed by another Devanagari consonant (not end of word), use half form
                if i + len(cons) + 1 < n and _is_devanagari_char(text[i + len(cons) + 1]):
                    parts.append(_UNI_HALF_CONSONANTS.get(half_key, _UNI_CONSONANTS[cons] + "~"))
                    i += len(cons) + 1
                    continue
                else:
                    parts.append(_UNI_CONSONANTS[cons] + "~")
                    i += len(cons) + 1
                    break
            parts.append(_UNI_CONSONANTS[cons])
            i += len(cons)
            break
        else:
            break

    # Collect trailing vowel matras & nasalization
    trailing = []
    while i < n and text[i] in ("ा", "ि", "ी", "ु", "ू", "ृ", "े", "ै", "ो", "ौ", "ं", "ँ", "ः"):
        m = text[i]
        if m == "ि":
            has_short_i = True
        else:
            trailing.append(_UNI_MATRAS[m])
        i += 1

    body = "".join(parts) + "".join(trailing)
    if has_short_i:
        body = "f" + body
    return body, (i - start)
