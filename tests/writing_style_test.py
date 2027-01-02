"""Synthetic English prose. No files, network or user settings needed."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from writing_assistant import MAX_CHARS, MAX_SUGGESTIONS
from writing_style import review


class StyleTests(unittest.TestCase):
    def apply(self, text, *options):
        cursor = 0
        pieces = []
        edits = review(text, *options)
        self.assertEqual(edits, review(text, *options))
        for edit in edits:
            self.assertEqual(set(edit), {"start", "end", "original", "replacement", "category", "reason"})
            start, end = edit["start"], edit["end"]
            self.assertTrue(cursor <= start < end <= len(text))
            self.assertEqual(text[start:end], edit["original"])
            self.assertNotEqual(edit["original"], edit["replacement"])
            self.assertTrue(edit["reason"])
            pieces.extend([text[cursor:start], edit["replacement"]])
            cursor = end
        return "".join(pieces) + text[cursor:]

    def test_tone(self):
        self.assertEqual(self.apply("In the event that we lose, we try again."), "If we lose, we try again.")
        self.assertEqual(self.apply("I’m sure we won't miss it.", "formal"), "I am sure we will not miss it.")
        self.assertEqual(self.apply("We are here and I cannot wait.", "casual"), "We're here and I can't wait.")
        self.assertEqual(self.apply("At this point in time we meet on a weekly basis.", "shorten"),
                         "Now we meet weekly.")
        self.assertEqual(review("Don't you agree? She’s ready. I'd go. It's red.", "formal"), [])
        self.assertEqual(review("Here we are. I am! Look where we are now.", "casual"), [])

    def test_preserve_grammar_and_questions(self):
        for sample in ["Don’t you think?", "I give thanks.", "She don’t agree.",
                       "He aren't late.", "They doesn't agree.", "She and he are late."]:
            self.assertEqual(review(sample, "formal"), [])
        self.assertEqual(self.apply("She doesn’t agree.", "formal"), "She does not agree.")
        self.assertEqual(review("I’m\u0301 here. color\u0301", "formal", "gb"), [])

    def test_request_alternatives(self):
        self.assertEqual(self.apply("Please let me know if you need help. Get in touch with us.", "formal"),
                         "Please inform me if you require assistance. Contact us.")
        self.assertEqual(self.apply("Please inform me if you require assistance. Do not hesitate to call.", "casual"),
                         "Let me know if you need help. Feel free to call.")
        self.assertEqual(self.apply("Send it at your earliest convenience.", "casual"),
                         "Send it when you can.")
        self.assertEqual(review("I need helpfully written notes. Please let me know-how.", "formal"), [])
        self.assertEqual(review("The note says “Please inform me”. See `do not hesitate to`.", "casual"), [])
        self.assertEqual(review("Please let me know. Please inform me.", "check"), [])
        self.assertEqual(review("I do not hesitate to recommend her.", "casual"), [])
        self.assertEqual(review("If you need help desk staff, call us.", "formal"), [])
        self.assertEqual(self.apply("Please do not hesitate to call.", "casual"), "Please feel free to call.")

    def test_auxiliary_context(self):
        self.assertEqual(self.apply("I’ve sent it. She hasn’t replied. They weren’t ready.", "formal"),
                         "I have sent it. She has not replied. They were not ready.")
        self.assertEqual(self.apply("I have sent it. She has not replied. We will not wait.", "casual"),
                         "I've sent it. She hasn't replied. We won't wait.")
        self.assertEqual(self.apply("We have already written back. I am not sure.", "casual"),
                         "We've already written back. I'm not sure.")
        for action, samples in (
            ("formal", ["Haven't we met?", "Wasn’t she there?", "I aren't ready.",
                        "She haven't answered.", "They wasn't sure.", "He hasn't've called."]),
            ("casual", ["I have a car.", "We have to go.", "They have time.", "You have left luggage.",
                        "Is not he ready?", "She do not agree.", "We has not replied.", "I are not sure.",
                        "They was not ready.", "We are but visitors.", "I will if you do."]),
        ):
            for sample in samples:
                with self.subTest(action=action, sample=sample):
                    self.assertEqual(review(sample, action), [])

    def test_varieties(self):
        us = "My favorite colors in the neighborhood."
        other = "My favourite colours in the neighbourhood."
        self.assertEqual(self.apply(other, "check", "us"), us)
        for region in ("gb", "ca", "au", "nz", "in"):
            self.assertEqual(self.apply(us, "check", region), other)
            self.assertEqual(review(other, "check", region), [])
        for action in ("polish", "shorten", "formal", "casual", "check"):
            self.assertEqual(review(us + " " + other, action), [])
        self.assertEqual(review("I’m here on a daily basis.", "check", "us"), [])
        for region in ("us", "gb", "ca", "au", "nz", "in"):
            self.assertEqual(review("organize organise centre meter café résumé coloŕ colouŕ", "check", region), [])

    def test_regional_nouns_and_parking(self):
        us = "We parked at the curb and discussed the defense and the offenses."
        ca = "We parked at the curb and discussed the defence and the offences."
        gb = "We parked at the kerb and discussed the defence and the offences."
        for region, expected in (("us", us), ("ca", ca), ("gb", gb), ("au", gb), ("nz", gb), ("in", gb)):
            for draft in (us, ca, gb):
                with self.subTest(region=region, draft=draft):
                    self.assertEqual(self.apply(draft, "check", region), expected)
                    self.assertEqual(review(expected, "check", region), [])
        self.assertEqual(review(us + " " + gb, "check"), [])
        self.assertEqual(self.apply("The defenseless team reviewed its defenses after the offense.", "check", "gb"),
                         "The defenceless team reviewed its defences after the offence.")
        draft = "😀 We park beside the curb."
        edit, = review(draft, "check", "gb")
        self.assertEqual((edit["start"], edit["end"], edit["replacement"], edit["category"]),
                         (draft.index("curb"), draft.index("curb") + 4, "kerb", "regional"))

    def test_preserve_ambiguous_and_protected_regional_forms(self):
        for sample in [
            "We must curb spending.", "Please curb the dog when you park.", "Check the curb height.",
            "We parked by the curb\r\nbit display at the horse show.",
            "We parked by the curb... bit display at the horse show.",
            "The Department of Defense and the Ministry of Defence.",
            "A self-defense class uses a defensive stance.", "We park by the curb-side marker.",
            "We parked at the curb\u0301.", "We parked at the “curb”.", "We parked at the `curb`.",
            "The sign reads “We parked at the curb”.", "Read `offense` or https://example.org/defense.",
        ]:
            for region in ("us", "gb"):
                with self.subTest(sample=sample, region=region):
                    self.assertEqual(review(sample, "check", region), [])

    def test_protection(self):
        for sample in [
            '“My color” and "my favorite" and ‘my neighbor’ and \'my odor\'.',
            "Color Lab iColor colorID FAVORITE Dishonor Labor Day blue-color",
            "https://demo.invalid/color color.example.org color@demo.invalid #color $color",
            "color_1 color23 100-color 2.50 08:24 12/12/2034",
            chr(96)+"color"+chr(96)+"\n~~~js\ncolor\n~~~",
            "const color = 'red';\nprint(color)",
            "“I’m here.” ‘I don’t mind.’",
        ]:
            with self.subTest(sample=sample):
                self.assertEqual(review(sample, "formal", "gb"), [])

    def test_offsets(self):
        source = "👩‍💻 café 42\r\nI’m checking the color on a daily basis."
        self.assertEqual(self.apply(source, "formal", "gb"),
                         "👩‍💻 café 42\r\nI am checking the colour on a daily basis.")
        self.assertEqual(self.apply(source, "shorten", "gb"),
                         "👩‍💻 café 42\r\nI’m checking the colour daily.")
        self.assertEqual([edit["category"] for edit in review(source, "formal", "gb")],
                         ["style", "regional"])

    def test_limits(self):
        self.assertEqual(review("x"*MAX_CHARS), [])
        self.assertEqual(len(review("color "*2000, "check", "gb")), MAX_SUGGESTIONS)
        for args in [(None,), ("x"*(MAX_CHARS+1),), ("x", "wrong"), ("x", "check", "wrong"),
                     ("x", []), ("x", "check", {})]:
            with self.assertRaises(ValueError):
                review(*args)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
