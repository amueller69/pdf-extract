"""Score the strongest expression in a text item for math OCR routing."""

from __future__ import annotations

import re
from collections.abc import Iterable


MATH_FONTS = {
    "CMMI", "CMSY", "CMEX", "MSAM", "MSBM", "EUFM", "EUSM",
    "TXMI", "TXSY", "PXMI", "PXSY", "CambriaMath", "STIXMath",
    "XitsMath", "Latin Modern Math", "AsanaMath", "MTMI", "MTSYN",
}

# A prose item may contain a real equation alongside a URL or inline code.
NON_MATH_SPANS = re.compile(r"https?://\S+|\bwww\.\S+|`[^`\n]+`", re.IGNORECASE)
LATEX = re.compile(
    r"\\(?:frac|dfrac|tfrac|sqrt|sum|prod|int|infty|alpha|beta|gamma|theta|lambda|mu|sigma|pi)\b"
    r"|\\\(.+?\\\)|\\\[.+?\\\]"
)
DOLLAR_EXPRESSION = re.compile(r"\$(?=\S)([^$\n]+?)(?<=\S)\$(?!\d)")
VARIABLE = r"[A-Za-zα-ωΑ-Ωµ]"
NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"
SCRIPT = rf"(?:[_^](?:\{{[\w+−-]+\}}|[+−-]?\d+|{VARIABLE})|[⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉]+)"
ATOM = rf"(?:{NUMBER}{VARIABLE}?|{VARIABLE})(?:{SCRIPT})?"
ARGUMENTS = rf"\s*{ATOM}(?:\s*[,|+*/−-]\s*{ATOM})*\s*"
GROUP = rf"(?:{VARIABLE}\s*)?(?:\({ARGUMENTS}\)|\[{ARGUMENTS}\])"
# Juxtaposition denotes multiplication in expressions such as y=mx+b and E=mc².
PRODUCT = rf"[a-z]{{2}}(?:{SCRIPT}|(?=\s*[+*/−-]\s*{ATOM}(?!\w)))"
# Both operands must be complete tokens. A substring of an identifier is not a variable.
RELATION = re.compile(
    rf"(?<![\w.])(?:{ATOM}|{GROUP})\s*(?:=|<=?|>=?|≤|≥|≠|≈|∝|∈|∉)\s*"
    rf"[+−-]?\s*(?:{ATOM}|{GROUP}|{PRODUCT})(?!\w)"
)
ARITHMETIC = re.compile(rf"(?<!\w){ATOM}\s*[+*×÷−±]\s*{ATOM}(?!\w)")
SPACED_DIFFERENCE = re.compile(rf"(?<!\w){VARIABLE}\s+-\s+{ATOM}(?!\w)")
DELIMITED_ARITHMETIC = re.compile(rf"{ATOM}(?:\s*[-/+*]\s*{ATOM})*")
POWER = re.compile(rf"(?<!\w){VARIABLE}{SCRIPT}(?!\w)")
SYMBOLIC = re.compile(
    rf"[∫∑∏√∂∇]\s*(?:{VARIABLE}|\d|[(_{{∞])|"
    rf"(?<!\w)(?:{ATOM}|\))\s*[∩∪⊆⊂∉∈→]\s*(?:{ATOM}(?!\w)|[\[(∞])"
)
FUNCTION = re.compile(rf"\b(?:sin|cos|tan|log|ln|exp|lim|Pr|Var|Cov|E)\s*[(\[]\s*(?:{ATOM}(?!\w)|\|)")


def mathematics_score(text: str, font_names: Iterable[str] = ()) -> float:
    """Return an evidence score, not a probability. Repetition does not raise it."""
    text = NON_MATH_SPANS.sub(" ", text or "")
    if LATEX.search(text):
        return 1.0
    if SYMBOLIC.search(text) or RELATION.search(text):
        return 0.95
    if ARITHMETIC.search(text) or SPACED_DIFFERENCE.search(text) or FUNCTION.search(text):
        return 0.85
    if POWER.search(text):
        return 0.8
    # Prices may also occur in pairs. Require a complete expression inside.
    if any(DELIMITED_ARITHMETIC.fullmatch(match[1]) for match in DOLLAR_EXPRESSION.finditer(text)):
        return 0.8
    if any(font in MATH_FONTS for font in font_names) and re.fullmatch(ATOM, text.strip()):
        return 0.75
    return 0.0
