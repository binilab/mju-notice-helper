"""명지대 홈페이지의 공지 게시판 목록.

menu_id는 목록 화면 주소(/mjukr/<menu_id>/subview.do)의 번호이고,
board_id는 2쪽부터 목록을 받을 때와 본문 주소에 쓰이는 게시판 번호다.
"""

from dataclasses import dataclass

BASE_URL = "https://www.mju.ac.kr"


@dataclass(frozen=True)
class Board:
    key: str
    name: str
    menu_id: int
    board_id: int

    @property
    def list_url(self) -> str:
        return f"{BASE_URL}/mjukr/{self.menu_id}/subview.do"

    @property
    def page_url(self) -> str:
        return f"{BASE_URL}/bbs/mjukr/{self.board_id}/artclList.do"


BOARDS = {
    board.key: board
    for board in [
        Board("일반", "일반공지", 255, 141),
        Board("행사", "행사공지", 256, 142),
        Board("학사", "학사공지", 257, 143),
        Board("장학", "장학/학자금공지", 259, 145),
        Board("진로", "진로/취업/창업공지", 260, 146),
        Board("학생활동", "학생활동공지", 5364, 853),
    ]
}
