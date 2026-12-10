import json

from invoice_extractor.limits import DailyLimiter


def test_limiter_allows_up_to_the_limit_then_blocks(tmp_path):
    lim = DailyLimiter(tmp_path / "usage.json", limit=2)
    assert lim.try_acquire() and lim.try_acquire()
    assert lim.try_acquire() is False
    assert lim.remaining() == 0


def test_limiter_resets_on_a_new_day(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text(json.dumps({"date": "2000-01-01", "count": 99}))
    lim = DailyLimiter(path, limit=1)
    assert lim.remaining() == 1
    assert lim.try_acquire() is True


def test_limiter_survives_a_corrupt_file(tmp_path):
    path = tmp_path / "usage.json"
    path.write_text("not json")
    assert DailyLimiter(path, limit=3).remaining() == 3
