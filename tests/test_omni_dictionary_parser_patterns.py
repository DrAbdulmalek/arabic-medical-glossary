import unittest

from processors.glossary_parser import parse_glossary_from_text


class TestOmniDictionaryParserPatterns(unittest.TestCase):
    def test_english_term_arabic_definition_comma(self):
        results = parse_glossary_from_text(
            "Blood pressure, الضغط الدموي",
            source="synthetic:omni-import",
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].term, "Blood pressure")
        self.assertEqual(results[0].definition, "الضغط الدموي")
        self.assertEqual(results[0].language, "en")
        self.assertIn("parser_pattern:en_ar_comma", results[0].tags)

    def test_arabic_term_english_definition_arabic_comma(self):
        results = parse_glossary_from_text(
            "الضغط الدموي، Blood pressure",
            source="synthetic:omni-import",
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].term, "الضغط الدموي")
        self.assertEqual(results[0].definition, "Blood pressure")
        self.assertEqual(results[0].language, "ar")
        self.assertIn("parser_pattern:ar_en_comma", results[0].tags)

    def test_markdown_bold_english_entry(self):
        results = parse_glossary_from_text(
            "**Hypertension** — persistently elevated arterial blood pressure",
            source="synthetic:omni-import",
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].term, "Hypertension")
        self.assertIn("parser_pattern:bold_dict", results[0].tags)

    def test_markdown_bold_arabic_entry(self):
        results = parse_glossary_from_text(
            "__ارتفاع الضغط__ : زيادة مستمرة في ضغط الدم الشرياني",
            source="synthetic:omni-import",
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].term, "ارتفاع الضغط")
        self.assertEqual(results[0].language, "ar")

    def test_keeps_distinct_definitions_for_same_term(self):
        results = parse_glossary_from_text(
            "Diabetes: a chronic metabolic disease affecting blood glucose\n"
            "Diabetes, a group of metabolic disorders characterized by hyperglycemia",
            source="synthetic:omni-import",
        )
        definitions = {
            entry.definition
            for entry in results
            if entry.term.lower() == "diabetes"
        }
        self.assertGreaterEqual(len(definitions), 2)

    def test_empty_and_non_glossary_input_are_safe(self):
        self.assertEqual(parse_glossary_from_text(""), [])
        self.assertEqual(parse_glossary_from_text("short"), [])


if __name__ == "__main__":
    unittest.main()
