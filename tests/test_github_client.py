from app.github import client


class FakeResp:
    def __init__(self, status_code=200, data=None, text=""):
        self.status_code, self._data, self.text = status_code, data, text

    def json(self):
        return self._data


def file_item(i):
    return {"filename": f"f{i}.py", "status": "modified", "additions": 1, "deletions": 0, "patch": "@@"}


def test_files_are_paginated(monkeypatch):
    pages = {1: [file_item(i) for i in range(100)], 2: [file_item(i) for i in range(5)]}

    def fake_request(method, url, inst, **kw):
        return FakeResp(200, pages[kw["params"]["page"]])

    monkeypatch.setattr(client, "_request", fake_request)
    assert len(client.get_pr_files("o/r", 1, 1)) == 105


def test_status_description_truncated(monkeypatch):
    sent = {}

    def fake_request(method, url, inst, **kw):
        sent.update(kw["json"])
        return FakeResp(201, {})

    monkeypatch.setattr(client, "_request", fake_request)
    client.set_status("o/r", "abc", "pending", "x" * 500, 1)
    assert len(sent["description"]) == 140
    assert sent["context"] == "codescope"


def test_missing_file_returns_none(monkeypatch):
    monkeypatch.setattr(client, "_request", lambda *a, **k: FakeResp(404))
    assert client.get_file_content("o/r", "gone.py", "abc", 1) is None