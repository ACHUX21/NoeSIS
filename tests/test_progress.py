from noesis.progress import LearnerStore


def test_record_and_summary(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")

    store.record("web", 4, "Found the IDOR but missed the rate limit")
    store.record("web", 2, "Confused SQLi for XSS")
    store.record("crypto", 5, "Solved the XOR challenge unaided")

    assessments = store.assessments()
    assert len(assessments) == 3
    assert assessments[0].skill == "web"

    summary = store.summary()
    assert "web: average 3.0 over 2 assessments" in summary
    assert "crypto: average 5.0 over 1 assessment" in summary
    assert "Confused SQLi for XSS" in summary


def test_empty_store_gives_the_examiner_a_starting_point(tmp_path):
    store = LearnerStore(tmp_path / "progress.jsonl")
    assert "No assessments recorded yet" in store.summary()


def test_scores_are_clamped(tmp_path):
    store = LearnerStore(tmp_path / "nested" / "progress.jsonl")
    assert store.record("pwn", 99, "over").score == 5
    assert store.record("pwn", -3, "under").score == 0


def test_corrupt_lines_are_skipped(tmp_path):
    path = tmp_path / "progress.jsonl"
    path.write_text(
        '{"at": "2026-12-01T10:00:00+00:00", "skill": "osint", "score": 4, "notes": "ok"}\n'
        "not json\n"
        '{"at": "2026-12-02T10:00:00+00:00", "skill": "osint", "score": "bad"}\n',
        "utf-8",
    )
    store = LearnerStore(path)
    assessments = store.assessments()
    assert len(assessments) == 1
    assert assessments[0].skill == "osint"
