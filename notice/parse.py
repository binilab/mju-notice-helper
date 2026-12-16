"""게시판 목록 HTML과 공지 본문 HTML에서 필요한 값만 뽑는다."""

import re
from copy import copy
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .boards import BASE_URL

ARTICLE_LINK = re.compile(r"/bbs/mjukr/(\d+)/(\d+)/artclView\.do")
DATE = re.compile(r"(\d{4})\.(\d{2})\.(\d{2})")
# 공지에 학생 개인 휴대전화 번호가 적힌 경우가 있어서 저장할 때 가린다. 학교 부서 번호(02-, 031-)는 그대로 둔다.
MOBILE = re.compile(r"01[016789][-. ]?\d{3,4}[-. ]?\d{4}")
# 이런 제목은 첨부파일에 개인 명단이 들어 있을 수 있어서 첨부는 쓰지 않는다.
PERSONAL_LIST = re.compile(r"합격자|선발자|선정자|명단|대상자 발표|결과 발표|결과 안내")
BLOCK_TAGS = ["p", "div", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "table", "dl", "dt", "dd"]


@dataclass
class ListItem:
    article_id: int
    board_id: int
    title: str
    posted_at: str
    pinned: bool
    has_attachment: bool
    url: str


@dataclass
class Notice:
    article_id: int
    board: str
    title: str
    posted_at: str
    updated_at: str
    url: str
    text: str
    attachments: list[dict] = field(default_factory=list)
    # 본문이 포스터 이미지뿐인 공지가 있어서 이미지 주소를 따로 남긴다(나중에 OCR).
    images: list[str] = field(default_factory=list)
    personal_list: bool = False


def clean(text: str) -> str:
    # 일부 제목 앞에 BOM(\ufeff)이나 폭 없는 공백이 붙어 있어서 같이 지운다.
    text = text.replace("\ufeff", "").replace("\u200b", "")
    return re.sub(r"\s+", " ", text).strip()


def parse_date(text: str) -> str:
    match = DATE.search(text)
    return "-".join(match.groups()) if match else ""


def has_attachment(row: Tag) -> bool:
    # 일반 행은 "첨부파일" 아이콘이 있고, 고정 공지 행은 첨부 개수 숫자만 적혀 있다.
    cell = row.select_one("td._artclTdAtchFile")
    if cell is None:
        return False
    text = cell.get_text(strip=True)
    return cell.select_one(".file") is not None or (text.isdigit() and int(text) > 0)


def parse_list(html: str, base_url: str = BASE_URL) -> list[ListItem]:
    """목록 표의 행마다 글 번호, 제목, 작성일, 고정 공지 여부를 읽는다."""
    soup = BeautifulSoup(html, "html.parser")
    items = []
    for row in soup.select("table tbody tr"):
        link = row.select_one("a.artclLinkView")
        match = ARTICLE_LINK.search(link.get("href", "")) if link else None
        if match is None:
            continue  # "등록된 글이 없습니다" 같은 행
        number = row.select_one("td._artclTdNum")
        title = link.select_one("strong") or link
        date = row.select_one("td._artclTdRdate")
        items.append(
            ListItem(
                article_id=int(match[2]),
                board_id=int(match[1]),
                title=clean(title.get_text()),
                posted_at=parse_date(date.get_text()) if date else "",
                # 고정 공지는 번호 칸에 숫자 대신 "일반공지"가 들어간다.
                pinned=not (number and number.get_text(strip=True).isdigit()),
                has_attachment=has_attachment(row),
                url=urljoin(base_url, match[0]),
            )
        )
    return items


def html_to_text(element: Tag) -> str:
    """본문을 줄 단위 텍스트로 바꾼다. 표는 한 행을 한 줄로, 칸은 ' | '로 잇는다."""
    element = copy(element)
    for br in element.find_all("br"):
        br.replace_with("\n")
    for row in element.find_all("tr"):
        cells = [clean(cell.get_text(" ")) for cell in row.find_all(["td", "th"])]
        row.replace_with("\n" + " | ".join(cell for cell in cells if cell) + "\n")
    for tag in element.find_all(BLOCK_TAGS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    lines = (clean(line) for line in element.get_text().splitlines())
    text = "\n".join(line for line in lines if line)
    return MOBILE.sub("[휴대전화]", text)


def parse_article(html: str, url: str, board: str, base_url: str = BASE_URL) -> Notice:
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.select_one(".artclViewTitle")
    if title_tag is None:
        # 삭제된 글이나 오류 페이지면 제목 영역이 없다.
        raise ValueError(f"공지 본문을 찾지 못했습니다: {url}")
    title = clean(title_tag.get_text())
    meta = {}
    for item in soup.select(".head_info li"):
        label = item.find("strong")
        if label:
            meta[clean(label.get_text())] = clean(item.get_text().replace(label.get_text(), "", 1))

    body = soup.select_one(".artclView")
    personal_list = bool(PERSONAL_LIST.search(title))
    attachments = []
    if not personal_list:
        for link in soup.select(".artclForm.attfile a[href*='download.do']"):
            attachments.append({"name": clean(link.get_text()), "url": urljoin(base_url, link["href"])})

    return Notice(
        article_id=int(ARTICLE_LINK.search(url)[2]),
        board=board,
        title=title,
        posted_at=parse_date(meta.get("작성일", "")),
        updated_at=parse_date(meta.get("수정일", "")),
        url=url,
        text=html_to_text(body) if body else "",
        attachments=attachments,
        images=[urljoin(base_url, img["src"]) for img in body.find_all("img", src=True)] if body else [],
        personal_list=personal_list,
    )
