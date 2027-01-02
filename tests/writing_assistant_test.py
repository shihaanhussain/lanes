"""Synthetic prose and transcript examples. No devices or stored documents."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from writing_assistant import MAX_CHARS, MAX_SUGGESTIONS, mask_protected, review


class ReviewTests(unittest.TestCase):
    def apply(self, source, spoken=False):
        edits = review(source, spoken)
        cursor = 0
        for edit in edits:
            self.assertEqual(set(edit), {"start", "end", "original", "replacement", "category", "reason"})
            self.assertTrue(cursor <= edit["start"] < edit["end"] <= len(source))
            cursor = edit["end"]
            self.assertEqual(edit["original"], source[edit["start"]:cursor])
            self.assertNotEqual(edit["original"], edit["replacement"])
            self.assertTrue(edit["reason"])
        for edit in reversed(edits):
            source = source[:edit["start"]] + edit["replacement"] + source[edit["end"]:]
        return source

    def test_multi(self):
        self.assertEqual(self.apply("i has recieved the the mesage , thanks!"),
                         "I have received the message, thanks!")
        self.assertEqual(self.apply("she don’t travel. they was late!"),
                         "She doesn’t travel. They were late!")
        self.assertEqual(self.apply("I didn't went to teh shop."), "I didn't go to the shop.")
        self.assertEqual(self.apply("hello,world ! i’m here."), "Hello, world! I’m here.")
        self.assertEqual(self.apply("We  are the   the the team."), "We  are the team.")
        self.assertEqual(self.apply("Teh dog is alot faster."), "The dog is a lot faster.")

    def test_context(self):
        for sample in ["She and he are late.", "He and I are ready.", "What did he do?",
                       "They made it do tricks.", "He should of course go.", "I give thanks.",
                       "Use i.e. here.", "Don’t you think?", "They could of necessity go.",
                       "They should of course have called.", "He said “They should of called.”"]:
            with self.subTest(sample=sample):
                self.assertEqual(review(sample), [])
        self.assertEqual(review("The ER doctor arrived.", True), [])
        self.assertEqual(self.apply("They should of called."), "They should have called.")
        self.assertEqual(self.apply("I could of gone. She would of known."),
                         "I could have gone. She would have known.")
        self.assertEqual(self.apply("She don’t agree."), "She doesn’t agree.")

    def test_auxiliary_plus_base(self):
        for draft, fixed in [
            ("Does she knows the answer?", "Does she know the answer?"),
            ("Why doesn’t he goes home?", "Why doesn’t he go home?"),
            ("Did they already took it?", "Did they already take it?"),
            ("Will you came back?", "Will you come back?"),
            ("I did not knew. We did went.", "I did not know. We did go."),
            ("He doesn't likes rain.", "He doesn't like rain."),
            ("She can’t speaks French.", "She can’t speak French."),
            ("It should has worked.", "It should have worked."),
            ("They would never chose that.", "They would never choose that."),
            ("We cannot does it.", "We cannot do it."),
            ("😀 Done.\r\nThey can wrote.", "😀 Done.\r\nThey can write."),
        ]:
            with self.subTest(draft=draft):
                self.assertEqual(self.apply(draft), fixed)
                self.assertEqual(review(fixed), [])
        self.assertEqual(self.apply("Um, she doesn’t wants this.", True),
                         "She doesn’t want this.")

    def test_negative_agreement(self):
        for draft, fixed in [
            ("She aren’t late. We isn’t either.", "She isn’t late. We aren’t either."),
            ("They hasn't gone.", "They haven't gone."),
            ("It haven’t been easy.", "It hasn’t been easy."),
            ("I isn't sure.", "I am not sure."),
            ("You wasn't ready.", "You weren't ready."),
        ]:
            with self.subTest(draft=draft):
                self.assertEqual(self.apply(draft), fixed)
                self.assertEqual(review(fixed), [])

    def test_definite_noun_and_demonstrative_agreement(self):
        for draft, fixed in [
            ("The report are ready. The files is missing.", "The report is ready. The files are missing."),
            ("The task do take time. The results has changed.", "The task does take time. The results have changed."),
            ("The documents doesn’t match. The message haven’t arrived.",
             "The documents don’t match. The message hasn’t arrived."),
            ("This are ready. These is new.", "This is ready. These are new."),
            ("That aren’t right. Those wasn't ready.", "That isn’t right. Those weren't ready."),
            ("🍏 Done.\r\n\tThe options isn't clear.", "🍏 Done.\r\n\tThe options aren't clear."),
        ]:
            with self.subTest(draft=draft):
                self.assertEqual(self.apply(draft), fixed)
                self.assertEqual({edit["category"] for edit in review(draft)}, {"grammar"})
                self.assertEqual(review(fixed), [])
        self.assertEqual(self.apply("Um, the report are ready.", True), "The report is ready.")

    def test_noun_agreement_context(self):
        for sample in [
            "The staff are ready. The committee have left.",
            "The report and the document are ready.", "The reports from yesterday are ready.",
            "The report I filed is ready.", "The document that these files are part of is ready.",
            "If the report were ready, we could leave.", "If these were ready, we could leave.",
            "The options I discussed this with are gone.", "These does need space.",
            "The Report Are Ready", "The Report are ready.", "The report are\u0301 ready.",
            "He wrote “The report are ready.”", "Use `The files is missing` here.",
            "The result-set are ready.", "The support_team are ready.",
        ]:
            with self.subTest(sample=sample):
                self.assertEqual(review(sample), [])

    def test_auxiliary_context(self):
        for text in [
            "Did you saw the board?", "Can we saw it in half?",
            "The work he did went well.", "The work she does has value.",
            "What I sent you wasn't a draft.", "The car I had ran well.",
            "She and I aren't late.", "If he weren't here, I would leave.",
            "Did he have time?", "Does she have any questions?",
            "Should we have gone?", "He must have taken it.",
            "Did you ever see it?", "She can read.", "Can you help?",
            "We do works of art.", "He can fish.", "I can can fruit.",
            "Does she knows-how?", "She can wrote\u0301.",
            "I can GOES.", "HE CAN GOES.", "We can took_notes.",
            "He wrote “Does she knows?”", "Call https://example.net/does-she-knows",
        ]:
            with self.subTest(text=text):
                self.assertEqual(review(text), [])

    def test_combining_marks(self):
        for sample in ["teh\u0301", "a\u0301teh", "teh\u1ab0", "They was\u0303",
                       "They should of called\u0301.", "Um\u0301 hello.", "The the\u0301"]:
            self.assertEqual(review(sample, True), [])
        self.assertEqual(self.apply("teh\u0301 then teh"), "teh\u0301 then the")

    def test_positions_and_newlines(self):
        source = "👩‍💻 teh café\r\n\tthis is fine.\nI\rI\u2028We"
        self.assertEqual(review(source)[0]["start"], source.index("teh"))
        self.assertEqual(self.apply(source), "👩‍💻 the café\r\n\tThis is fine.\nI\rI\u2028We")
        self.assertEqual(self.apply("I\nI am here."), "I\nI am here.")

    def test_protected(self):
        for text in [
            "https://example.org/teh?i=1", "teh@example.net", "example.org/recieve",
            "3.14 1,200 10:45 2nd teh23 #teh @teh _teh_",
            "print('teh teh')", "const x = 'teh';", "SELECT teh FROM the_table",
            "~~~python\nthis is teh code\n~~~", "<p>hello teh</p>",
            'He said "i has teh answer".', "She said ‘i don’t know teh way’.",
            "They wrote 'i can't see teh issue'.",
            "I had had enough.", "I know that that is fine.", "If she were here.",
            "What I sent you was correct.", "The work they did went well.",
            "We were well. Its door is open. It’s fine. I cant tell. Their plans vary.",
            "TEH is a label.", "We saw naïve, café and été.", "iPhone", "   ", "",
        ]:
            with self.subTest(text=text):
                self.assertEqual(review(text), [])
        self.assertEqual(self.apply("Please email teh@example.org about teh issue."),
                         "Please email teh@example.org about the issue.")
        code = chr(96)
        sample = code + "teh the the" + code + " and teh"
        self.assertEqual(self.apply(sample), sample[:-3]+"the")
        block = code*3 + "js\nthis is teh\n" + code*3 + "\n"
        self.assertEqual(self.apply(block+"teh end"), block+"The end")
        source = 'See "teh" and 23.5\r\nteh'
        self.assertEqual(mask_protected(source), "See "+"\0"*5+" and "+"\0"*4+"\r\nteh")
        for pair in ['""', "“”", "‘’", "«»"]:
            quoted = pair[0]+"123 this is\r\nteh colour. i don’t know."+pair[1]
            self.assertEqual(self.apply(quoted+" Fix teh typo."), quoted+" Fix the typo.")

    def test_spoken_opt_in(self):
        text = "Um, we should, uh, begin.\r\nErm I agree."
        self.assertEqual(review(text), [])
        self.assertEqual(self.apply(text, True), "We should begin.\r\nI agree.")
        for text in ["I like it, actually.", "Uh-oh!", "I said um yesterday.", "UM Research",
                     "Hmm, perhaps.", "Umberto is here.", "I use, uh-huh, as a response."]:
            self.assertEqual(review(text, True), [])

    def test_limits(self):
        self.assertEqual(review("x"*MAX_CHARS), [])
        edits = review("teh "*(MAX_CHARS//4))
        self.assertEqual(len(edits), MAX_SUGGESTIONS)
        for text in ["secret"+"x"*MAX_CHARS, None, b"example"]:
            with self.assertRaises(ValueError) as error:
                review(text)
            self.assertNotIn("secret", str(error.exception))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
