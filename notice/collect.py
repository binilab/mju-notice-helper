"""명지대 홈페이지 공지를 모아 data/notices.jsonl에 저장한다.

    uv run python -m notice.collect --boards 학사 장학 --pages 2

요청 사이에 1초 이상 쉬고, 받은 본문 HTML은 data/raw/에 남겨서 다시 받지 않는다.
학교 사이트 robots.txt는 전체 수집을 허용한다(2026-12-16 확인). 다만 공지 저작권은
학교에 있으므로 모은 원문은 저장소에 올리지 않는다(data/는 .gitignore).
"""

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path
from urllib.parse import unquote

import requests
from bs4 import BeautifulSoup

from .boards import BOARDS, Board
from .parse import ListItem, Notice, parse_article, parse_list

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
USER_AGENT = "mju-notice-helper/0.1 (student project; https://github.com/binilab/mju-notice-helper)"


class Collector:
    def __init__(self, session: requests.Session | None = None, delay: float = 1.0, raw_dir: Path = DATA_DIR / "raw"):
        self.session = session or requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.delay = delay
        self.raw_dir = raw_dir
        self._last_request = 0.0

    def _request(self, method: str, url: str, **kwargs) -> str:
        wait = self.delay - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        response = self.session.request(method, url, timeout=20, **kwargs)
        self._last_request = time.monotonic()
        response.raise_for_status()
        response.encoding = "utf-8"
        return response.text

    def list_items(self, board: Board, pages: int = 1) -> list[ListItem]:
        """목록 1쪽은 그냥 받고, 2쪽부터는 1쪽 폼에 있는 layout 값을 같이 보내야 한다."""
        first = self._request("GET", board.list_url)
        items = parse_list(first)
        layout_input = BeautifulSoup(first, "html.parser").select_one("form[name='pageForm'] input[name='layout']")
        if pages > 1 and layout_input is None:
            raise ValueError(f"{board.name} 목록에서 다음 쪽을 받는 데 필요한 layout 값을 찾지 못했습니다.")
        for page in range(2, pages + 1):
            form = {
                "layout": unquote(layout_input["value"]),
                "page": page,
                "srchColumn": "",
                "srchWrd": "",
                "bbsClSeq": "",
                "bbsOpenWrdSeq": "",
                "rgsBgndeStr": "",
                "rgsEnddeStr": "",
                "isViewMine": "false",
                "isView": "true",
            }
            items += parse_list(self._request("POST", board.page_url, data=form))

        # 고정 공지는 쪽마다 다시 나오므로 글 번호로 한 번만 남긴다.
        unique = {}
        for item in items:
            unique.setdefault(item.article_id, item)
        return list(unique.values())

    def notice(self, board: Board, item: ListItem, refresh: bool = False) -> Notice:
        raw_path = self.raw_dir / f"{item.article_id}.html"
        if raw_path.exists() and not refresh:
            html = raw_path.read_text(encoding="utf-8")
        else:
            html = self._request("GET", item.url)
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_text(html, encoding="utf-8")
        return parse_article(html, item.url, board=board.name)


def save_notices(notices: list[Notice], path: Path) -> int:
    """이미 있는 파일과 합친다. 같은 글은 새로 받은 내용으로 바꾼다."""
    merged = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            merged[row["article_id"]] = row
    for notice in notices:
        merged[notice.article_id] = asdict(notice)
    rows = sorted(merged.values(), key=lambda row: (row["posted_at"], row["article_id"]), reverse=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    return len(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--boards", nargs="+", default=["학사", "장학"], choices=list(BOARDS))
    parser.add_argument("--pages", type=int, default=1, help="게시판마다 받을 목록 쪽 수")
    parser.add_argument("--refresh", action="store_true", help="받아 둔 본문이 있어도 다시 받기")
    parser.add_argument("--out", type=Path, default=DATA_DIR / "notices.jsonl")
    args = parser.parse_args()

    collector = Collector()
    notices = []
    for key in args.boards:
        board = BOARDS[key]
        items = collector.list_items(board, args.pages)
        print(f"{board.name}: 목록 {len(items)}건")
        for item in items:
            try:
                notices.append(collector.notice(board, item, args.refresh))
            except ValueError as error:
                print(f"건너뜀: {error}")
    total = save_notices(notices, args.out)
    print(f"{len(notices)}건을 받아서 {args.out}에 저장했습니다(전체 {total}건).")


if __name__ == "__main__":
    main()
