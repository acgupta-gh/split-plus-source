"""Split+ 2.1 part 4: what he changed in the engine's plan is kept per book."""

import json

from splitplus.library import corrections as c
from splitplus.library.corrections import Start


def S(page, kind="chapter", title="", cert="sure"):
    return Start(page, kind, title, 0.0, cert)


def test_diff_names_each_kind_of_fix():
    engine = [S(1, title="Sets"), S(10, title="Relation"), S(20, title="Functions", cert="check"),
              S(30, title="Limits"), S(40, kind="chapter", title="Index")]
    final = [S(1, title="Sets"), S(10, title="Relations"), S(22, title="Functions"),
             S(35, title="Derivatives"), S(40, kind="back", title="Index")]
    d = c.diff_starts(engine, final, left_out=[40])
    assert d.retitled == [{"page": 10, "from": "Relation", "to": "Relations"}]
    assert d.moved == [{"from": 20, "to": 22, "kind": "chapter", "title": "Functions",
                        "engine_certainty": "check"}]
    assert [x["page"] for x in d.removed] == [30]          # 30 -> 35 is too far to be a move
    assert [x["page"] for x in d.added] == [35]
    assert d.rekinded == [{"page": 40, "from": "chapter", "to": "back"}]
    assert d.left_out == [40] and d.count() == 6 and not d.empty()


def test_move_pairs_nearest_first_and_same_kind_only():
    engine = [S(1), S(10), S(12, kind="paper")]
    final = [S(1), S(11), S(13)]
    d = c.diff_starts(engine, final)
    assert d.moved == [{"from": 10, "to": 11, "kind": "chapter", "title": "", "engine_certainty": "sure"}]
    assert [x["page"] for x in d.removed] == [12] and [x["page"] for x in d.added] == [13]


def test_no_change_is_empty():
    starts = [S(1), S(5)]
    assert c.diff_starts(starts, list(starts)).empty()


def test_record_round_trip_keeps_newest_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(c, "KEEP_SESSIONS", 3)
    for i in range(5):
        c.record("fp1", "Maths.pdf", 50, [S(1), S(10)], [S(1), S(11 + i % 2)], suggestions_taken=[11],
                 base=tmp_path, when=f"2026-12-07T10:0{i}:00")
    data = c.load("fp1", base=tmp_path)
    assert data["book"] == "Maths.pdf" and data["page_count"] == 50
    assert [s["when"][-5:-3] for s in data["sessions"]] == ["02", "03", "04"]
    assert data["sessions"][-1]["moved"][0]["to"] == 11 and data["sessions"][-1]["suggestions_taken"] == [11]
    assert c.summary(c.all_records(tmp_path))["moved"] == 1


def test_corrupt_record_is_started_again(tmp_path):
    (tmp_path / "fp2.json").write_text("{not json", encoding="utf-8")
    assert c.load("fp2", base=tmp_path) == {}
    c.record("fp2", "B.pdf", 9, [S(1)], [S(1), S(5)], base=tmp_path)
    data = json.loads((tmp_path / "fp2.json").read_text(encoding="utf-8"))
    assert len(data["sessions"]) == 1 and data["sessions"][0]["added"][0]["page"] == 5
    assert c.all_records(tmp_path)[0]["fingerprint"] == "fp2"


def test_file_name_is_safe(tmp_path):
    c.record("..\\..\\evil:fp", "B.pdf", 9, [S(1)], [S(1)], base=tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["evilfp.json"]
