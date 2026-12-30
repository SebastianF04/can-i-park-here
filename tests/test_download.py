"""Tests for the download. Nothing is really downloaded."""

import http.client
import io
import urllib.request
from datetime import date

import pytest

from parking import download


def test_weeks_cover_every_day_once():
    weeks = download.weeks(date(2026, 10, 20), date(2026, 11, 1))
    assert weeks == [
        (date(2026, 10, 20), date(2026, 10, 26)),
        (date(2026, 10, 27), date(2026, 11, 1)),
    ]


def test_does_not_download_a_file_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", None)  # an error if it is used
    (tmp_path / "signs.csv").write_text("here already")
    assert download.download(tmp_path / "signs.csv", "https://example.com").exists()


def test_tries_again_and_leaves_no_half_file(tmp_path, monkeypatch):
    class Cut(io.BytesIO):
        def read(self, *_):
            raise http.client.IncompleteRead(b"")

    replies = [OSError("no internet"), Cut(), io.BytesIO(b"a,b\n1,2\n")]

    def urlopen(address, timeout):
        reply = replies.pop(0)
        if isinstance(reply, OSError):
            raise reply
        return reply

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)
    path = download.download(tmp_path / "file.csv", "https://example.com")
    assert path.read_text() == "a,b\n1,2\n"
    assert [file.name for file in tmp_path.iterdir()] == ["file.csv"]


def test_gives_up_after_some_tries(tmp_path, monkeypatch):
    def urlopen(address, timeout):
        raise OSError("no internet")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(download.time, "sleep", lambda seconds: None)
    with pytest.raises(OSError):
        download.download(tmp_path / "file.csv", "https://example.com")
    assert not (tmp_path / "file.csv").exists()
