"""Regression cases for inline math routing at the production threshold."""

import unittest

from pdfextract.config import DoclingDefaults
from pdfextract.math_score import mathematics_score


class MathRoutingTests(unittest.TestCase):
    def test_prose_punctuation_is_not_additive(self):
        examples = [
            "I used the peer-to-peer sign-in / sign-out form; A and B each filed one.",
            "Write <first name> or <last name> in message_text__S<signature>.",
            "I_HAVE_A_LONG_IDENTIFIER and X_MORE_FIELDS are two labels.",
            r"The accepted label matches ^(?:red|blue)[a-z0-9_]+$.",
            r"Check (?P<year>\d{4})[-_/](?P<month>\d{2}).",
            "Prices were $12 and $30 in the 2021-2023 follow-up.",
            "Run `x = y + 1` using https://example.org/index?q=x+y.",
            "A/B testing, pp. 1–4, C++, and 12/01/2026.",
        ]
        for text in examples:
            with self.subTest(text=text):
                self.assertLess(mathematics_score((text + " ") * 3), DoclingDefaults().math_threshold)

    def test_equations_in_mixed_text(self):
        examples = [
            "The result is x = y + 1, including after a long paragraph. " + "Prose. " * 100,
            "At x = 0 the derivative exists.",
            "E=mc²", "y=mx+b", "x - y", "f(x) <= 2", "x_i", "x²",
            r"The coefficient is \frac{a}{b}.",
            "Consider ∫ f(x), A ∩ B, and θ ∈ R.",
            "The transformation is $x/y$.",
            "See https://example.org/index?q=x and use Var(X) to compare the estimates.",
        ]
        for text in examples:
            with self.subTest(text=text):
                self.assertGreaterEqual(mathematics_score(text), DoclingDefaults().math_threshold)
