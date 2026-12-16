"""학교 게시판 구조를 본떠 만든 예시 HTML로 파싱 결과를 확인한다(실제 공지 원문은 넣지 않았다)."""

from pathlib import Path

import pytest

from bs4 import BeautifulSoup

from notice.parse import html_to_text, parse_article, parse_list

FIXTURES = Path(__file__).parent / "fixtures"
ARTICLE_URL = "https://www.mju.ac.kr/bbs/mjukr/145/900003/artclView.do"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parse_list_reads_rows_and_pinned_flag():
    items = parse_list(read("list.html"))

    assert [item.article_id for item in items] == [900001, 900001, 900002]
    pinned, normal, no_file = items
    assert pinned.pinned and not normal.pinned
    assert normal.title == "예시 계절수업 폐강 안내"  # "[ 일반공지 ]"와 "새글" 표시는 빠진다
    assert pinned.title == normal.title
    assert normal.posted_at == "2026-12-11"
    assert pinned.has_attachment and normal.has_attachment and not no_file.has_attachment
    assert normal.url == "https://www.mju.ac.kr/bbs/mjukr/143/900001/artclView.do"


def test_parse_list_skips_empty_board():
    html = "<table><tbody><tr><td colspan='6'>등록된 글이 없습니다.</td></tr></tbody></table>"
    assert parse_list(html) == []


def test_parse_article_reads_meta_and_attachments():
    notice = parse_article(read("article.html"), ARTICLE_URL, board="장학/학자금공지")

    assert notice.article_id == 900003
    assert notice.title == "2027학년도 1학기 예시 장학금 신청 기간 연장 안내"
    assert (notice.posted_at, notice.updated_at) == ("2026-10-27", "2026-10-28")
    assert notice.attachments == [
        {"name": "신청서 양식.hwp", "url": "https://www.mju.ac.kr/bbs/mjukr/145/800001/download.do"}
    ]
    assert not notice.personal_list


def test_article_text_keeps_table_rows_and_masks_mobile_number():
    text = parse_article(read("article.html"), ARTICLE_URL, board="장학/학자금공지").text

    assert "예시 장학금의 신청 기간이 아래와 같이 연장되었습니다." in text
    assert "접수 기간 | 2026. 09. 01. ∼ 2026. 10. 23. | 2026. 09. 01. ∼ 2026. 10. 30." in text.splitlines()
    assert "02-300-0000" in text  # 부서 번호는 남긴다
    assert "010-1234-5678" not in text and "[휴대전화]" in text


def test_personal_list_notice_drops_attachments():
    html = read("article.html").replace("예시 장학금 신청 기간 연장 안내", "예시 장학금 최종 합격자 명단")
    notice = parse_article(html, ARTICLE_URL, board="장학/학자금공지")
    assert notice.personal_list
    assert notice.attachments == []


def test_html_to_text_handles_line_breaks():
    element = BeautifulSoup("<div>첫 줄<br>둘째 줄<p>  셋째   줄 </p></div>", "html.parser").div
    assert html_to_text(element) == "첫 줄\n둘째 줄\n셋째 줄"


def test_clean_removes_bom_in_title():
    html = read("list.html").replace("<strong>예시 비교과", "<strong>\ufeff예시 비교과")
    assert parse_list(html)[2].title == "예시 비교과 온라인 강의 수강 안내"


def test_image_only_notice_keeps_image_urls():
    html = read("article.html").replace(
        '<div class="artclView">',
        '<div class="artclView"><p><img src="/CrossEditor/binary/images/000001/poster.png"></p></div><div class="unused">',
    )
    notice = parse_article(html, ARTICLE_URL, board="장학/학자금공지")
    assert notice.images == ["https://www.mju.ac.kr/CrossEditor/binary/images/000001/poster.png"]


def test_parse_article_raises_on_missing_title():
    with pytest.raises(ValueError):
        parse_article("<html><body>삭제된 글입니다</body></html>", ARTICLE_URL, board="학사공지")
