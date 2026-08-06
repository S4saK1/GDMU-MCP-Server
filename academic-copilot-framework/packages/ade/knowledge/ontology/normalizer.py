"""
Course Name Normalizer - ADE M4.4 Academic Ontology

Pure string normalization for course names. Deterministic:
same input -> same output, across platforms.

Rules:
  - full-width characters -> half-width
  - full-width space -> ASCII space
  - CJK roman numerals (I/II/III) -> ASCII (I/II/III)
  - whitespace collapsed
  - surrounding parentheses kept (but unified to half-width)
"""

from __future__ import annotations


_ROMAN_NUMERALS = {
    "\u2160": "I",   # I
    "\u2161": "II",  # II
    "\u2162": "III", # III
    "\u2163": "IV",  # IV
    "\u2164": "V",   # V
    "\u2165": "VI",  # VI
    "\u2166": "VII", # VII
    "\u2167": "VIII",# VIII
}


def normalize_course_name(name: str) -> str:
    """Normalize a course name for deterministic matching.

    Pure function: no IO, no state. Same input -> same output.
    """
    if not name:
        return ""

    chars = []
    for ch in name:
        code = ord(ch)
        if ch == "\u3000":  # full-width space
            chars.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:  # full-width ASCII range
            chars.append(chr(code - 0xFEE0))
        else:
            chars.append(ch)

    text = "".join(chars)
    for cjk, ascii_form in _ROMAN_NUMERALS.items():
        text = text.replace(cjk, ascii_form)

    return " ".join(text.split())
