"""The day files the recordings' chapters and captions are made from (speeches.captions, written to dane/napisy/)."""
from sejmomat import speeches

VIDEO = {"start": "2026-12-18T09:00:00", "end": "2026-12-18T20:04:00", "link": "https://example.test/playlist.m3u8"}


def statement(num, start, end, text="Tekst.", mp=7, unspoken=False):
    return {"num": num, "mp": mp, "name": "Jan Kowalski", "function": "Poseł", "start": start, "end": end,
            "unspoken": unspoken, "text": text, "point": "1.", "agenda": [], "prints": [], "rapporteur": False}


def day(*statements, videos=(VIDEO,)):
    return {"date": "2026-12-18", "sitting": 72, "day": 2, "videos": list(videos), "statements": list(statements)}


def test_a_spoken_statement_inside_the_video_is_kept_with_its_times_and_club():
    rows = speeches.captions([day(statement(3, "2026-12-18T09:32:19", "2026-12-18T09:34:36", "Panie Marszałku!"))],
                             lambda mp, date: "KO")
    assert list(rows) == ["72-2026-12-18"]
    start, end, name, mp, club, function, text = rows["72-2026-12-18"]["3"]
    assert end - start == 137          # 2 min 17 s
    assert (name, mp, club, function, text) == ("Jan Kowalski", 7, "KO", "Poseł", "Panie Marszałku!")


def test_statements_with_no_text_no_time_or_no_video_are_left_out():
    rows = speeches.captions([day(
        statement(1, "2026-12-18T09:32:19", "2026-12-18T09:34:36", text=""),
        statement(2, None, None),
        statement(3, "2026-12-18T09:32:19", "2026-12-18T09:34:36", unspoken=True),
        statement(4, "2026-12-18T22:00:00", "2026-12-18T22:01:00"),
        statement(5, "2026-12-18T10:00:00", "2026-12-18T10:01:00"),
    )], lambda mp, date: None)
    assert list(rows["72-2026-12-18"]) == ["5"]


def test_a_day_without_video_has_no_file():
    assert speeches.captions([day(statement(1, "2026-12-18T10:00:00", "2026-12-18T10:01:00"), videos=())], lambda mp, date: None) == {}
