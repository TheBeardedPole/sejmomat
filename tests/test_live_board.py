"""tools/live_board.py: the agenda board's lines (as ocr() gives them) read into what it says.
Lines and ink shares as read from the board on 3 December 2026."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import live_board as lb  # noqa: E402

MPS = [{"id": 1, "name": "Tadeusz Samborski", "club": "PSL-TD", "active": True},
       {"id": 2, "name": "Barbara Okuła", "club": "Centrum", "active": True},
       {"id": 3, "name": "Ewa Schädler", "club": "Polska2050", "active": True},
       {"id": 4, "name": "Iwona Karolewska", "club": "KO", "active": True},
       {"id": 5, "name": "Tadeusz Tomaszewski", "club": "Lewica", "active": True},
       {"id": 6, "name": "Krzysztof Bosak", "club": "Konfederacja", "active": True},
       {"id": 7, "name": "Karina Bosak", "club": "Konfederacja", "active": True},
       {"id": 8, "name": "Michał Wawer", "club": "Konfederacja", "active": True},
       {"id": 9, "name": "Józefa Szczurek-Żelazko", "club": "PiS", "active": True}]


def lines(*rows):
    """(text, ink) pairs as ocr() lines, one under the other."""
    return [{"text": t, "box": (10, 20 + 40 * i, 600, 50 + 40 * i), "ink": ink} for i, (t, ink) in enumerate(rows)]


class Parse(unittest.TestCase):
    def setUp(self):
        self.m = lb.Matcher(MPS)

    def test_list_with_speaker(self):
        b = lb.parse(lines(("Pkt 19. porz. dzien. (pozostało 5)", 0.32), ("Tadeusz Samborski (PSL-TD)", 0.39),
                           ("Barbara Okuła (Centrum)", 0.24), ("Ewa Schadler (Polska2050)", 0.25), ("-00:00:10", 0.43)), self.m)
        self.assertEqual((b["kind"], b["point"], b["left"], b["clock"]), ("list", 19, 5, -10))
        self.assertEqual(b["speaker"]["mp"], 1)
        # the OCR's "Schadler" given as the MP list spells it
        self.assertEqual([q["name"] for q in b["queue"]], ["Barbara Okuła", "Ewa Schädler"])
        self.assertEqual(b["listed"], 2)

    def test_list_nobody_speaking(self):
        # no line in bold, no clock: between speakers, the first named is next
        b = lb.parse(lines(("Pkt 19. porz. dzien. (pozostało 8)", 0.33), ("Tadeusz Samborski (PSL-TD)", 0.26),
                           ("Barbara Okuła (Centrum)", 0.24)), self.m)
        self.assertIsNone(b["speaker"])
        self.assertEqual([q["mp"] for q in b["queue"]], [1, 2])

    def test_label_with_count(self):
        # the count is on the label's line; the label kept, a slip ("lwona") matched
        b = lb.parse(lines(("Pkt 15. porz. dzien.", 0.37), ("Pytanie zadaje poseł: (pozostało 7)", 0.27),
                           ("lwona Karolewska (KO)", 0.39), ("Tadeusz lomaszewski (Lewica)", 0.25), ("00:00:43", 0.43)), self.m)
        self.assertEqual((b["left"], b["label"]), (7, "Pytanie zadaje poseł:"))
        self.assertEqual(b["speaker"]["mp"], 4)
        self.assertEqual(b["queue"][0]["mp"], 5)

    def test_unknown_names_left_out(self):
        b = lb.parse(lines(("Pkt 3. porz. dzien. (pozostało 4)", 0.32), ("Barbara Okuła (Centrum)", 0.39),
                           ("Jan Kowalski (KO)", 0.24), ("Józefa Szczurek-Żelazko (PiS)", 0.24)), self.m)
        self.assertEqual([q["mp"] for q in b["queue"]], [9])
        self.assertEqual(b["listed"], 2)   # still counted: "i jeszcze N" is from the board's numbers

    def test_single(self):
        b = lb.parse(lines(("Pkt 17. porz. dzien.", 0.37), ("Przemawia", 0.27), ("sprawozdawca Komisji poseł", 0.27),
                           ("Michał Wawer", 0.28), ("00:14:54", 0.43)), self.m)
        self.assertEqual((b["kind"], b["role"], b["speaker"]["mp"], b["clock"]), ("single", "sprawozdawca Komisji poseł", 8, 894))

    def test_single_minister(self):
        b = lb.parse(lines(("Pkt 13. porz. dzien.", 0.37), ("Przemawia", 0.27), ("Sekretarz Stanu w Ministerstwie Klimatu i", 0.27),
                           ("Środowiska", 0.27), ("Sławomir Ćwik", 0.28)), self.m)
        self.assertEqual(b["role"], "Sekretarz Stanu w Ministerstwie Klimatu i Środowiska")
        self.assertEqual((b["speaker"]["name"], b["speaker"]["mp"]), ("Sławomir Ćwik", None))

    def test_questions(self):
        b = lb.parse(lines(("Pkt 12. porz. dzien.", 0.37), ("Pytanie zadaje poseł:", 0.40), ("lwona Karolewska (KO)", 0.24),
                           ("Odpowiada:", 0.39), ("Sekretarz Stanu", 0.27), ("w Ministerstwie Sprawiedliwości", 0.27),
                           ("Arkadiusz Myrcha", 0.28), ("-00:00:16", 0.43)), self.m)
        self.assertEqual(b["kind"], "questions")
        self.assertEqual(b["speaker"]["mp"], 4)
        self.assertEqual((b["answer"]["name"], b["answer"]["role"]), ("Arkadiusz Myrcha", "Sekretarz Stanu w Ministerstwie Sprawiedliwości"))

    def test_item(self):
        b = lb.parse(lines(("Pkt 18. porz. dzien.", 0.37), ("Sprawozdanie Komisji o poselskim projekcie uchwały w", 0.27),
                           ("45. rocznicę wprowadzenia stanu wojennego", 0.27), ("(druki nr 3353 i 3384)", 0.27)), self.m)
        self.assertEqual((b["kind"], b["point"], b["prints"]), ("item", 18, ["3353", "3384"]))

    def test_point_alone(self):
        b = lb.parse(lines(("Pkt 12. porz. dzien.", 0.37), ("Pytania w sprawach bieżących", 0.27)), self.m)
        self.assertEqual((b["kind"], b["text"]), ("point", "Pytania w sprawach bieżących"))

    def test_title(self):
        b = lb.parse(lines(("70. posiedzenie", 0.3), ("Sejmu Rzeczypospolitej Polskiej", 0.3), ("w dniach 1, 2 i 3 grudnia 2026 r.", 0.3)), self.m)
        self.assertEqual((b["kind"], b["point"]), ("title", None))


class Match(unittest.TestCase):
    def test_namesakes_need_the_first_name(self):
        m = lb.Matcher(MPS)
        self.assertEqual(m.match("Krzysztof Bosak", "Konfederacja")["id"], 6)
        self.assertEqual(m.match("Karina Bosak", "Konfederacja")["id"], 7)

    def test_slip_and_wrong_club_is_nobody(self):
        # a close surname is taken only with the club the board gives
        self.assertEqual(lb.Matcher(MPS).match("Barbara Okuta", "Centrum")["id"], 2)
        self.assertIsNone(lb.Matcher(MPS).match("Barbara Okuta", "PiS"))


if __name__ == "__main__":
    unittest.main()
