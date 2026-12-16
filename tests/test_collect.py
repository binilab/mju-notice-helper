"""학교 사이트에 요청하지 않고 가짜 세션으로 수집 흐름을 확인한다."""

import json
from pathlib import Path

from notice.boards import BOARDS
from notice.collect import Collector, save_notices
from notice.parse import Notice

FIXTURES = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, text: str):
        self.text = text
        self.encoding = None

    def raise_for_status(self) -> None:
        pass


class FakeSession:
    def __init__(self):
        self.headers = {}
        self.calls = []

    def request(self, method, url, timeout, data=None):
        self.calls.append((method, url, data))
        if url.endswith("artclView.do"):
            return FakeResponse((FIXTURES / "article.html").read_text(encoding="utf-8"))
        return FakeResponse((FIXTURES / "list.html").read_text(encoding="utf-8"))


def test_list_items_posts_layout_and_removes_duplicates():
    session = FakeSession()
    collector = Collector(session=session, delay=0)

    items = collector.list_items(BOARDS["학사"], pages=2)

    assert [item.article_id for item in items] == [900001, 900002]
    method, url, form = session.calls[1]
    assert (method, url) == ("POST", "https://www.mju.ac.kr/bbs/mjukr/143/artclList.do")
    assert form["layout"] == "abc/def="  # 폼 값은 인코딩된 채라 한 번 풀어서 보낸다
    assert form["page"] == 2
    assert session.headers["User-Agent"].startswith("mju-notice-helper/")


def test_notice_uses_raw_cache(tmp_path):
    session = FakeSession()
    collector = Collector(session=session, delay=0, raw_dir=tmp_path)
    board = BOARDS["학사"]
    item = collector.list_items(board)[0]

    first = collector.notice(board, item)
    second = collector.notice(board, item)

    assert first == second
    assert sum(url.endswith("artclView.do") for _, url, _ in session.calls) == 1
    assert (tmp_path / f"{item.article_id}.html").exists()


def make_notice(article_id: int, title: str, posted_at: str) -> Notice:
    return Notice(article_id, "학사공지", title, posted_at, posted_at, f"https://example/{article_id}", "본문")


def test_save_notices_merges_by_article_id(tmp_path):
    path = tmp_path / "notices.jsonl"
    save_notices([make_notice(1, "처음 제목", "2026-12-01")], path)
    total = save_notices([make_notice(1, "고친 제목", "2026-12-01"), make_notice(2, "새 글", "2026-12-05")], path)

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert total == 2
    assert [row["article_id"] for row in rows] == [2, 1]  # 최근 글부터
    assert rows[1]["title"] == "고친 제목"
