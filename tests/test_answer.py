"""직접 만든 예시 공지 몇 개로 답변·되묻기·보류 규칙을 확인한다."""

from datetime import date

from notice.answer import NoticeHelper, last_date
from notice.search import BM25, bigrams, content_words, query_terms


def notice(article_id: int, title: str, text: str, **extra) -> dict:
    return {
        "article_id": article_id,
        "board": "학사공지",
        "title": title,
        "posted_at": "2026-11-13",
        "updated_at": "2026-11-13",
        "url": f"https://www.mju.ac.kr/bbs/mjukr/143/{article_id}/artclView.do",
        "text": text,
        "attachments": extra.get("attachments", []),
        "images": extra.get("images", []),
        "personal_list": extra.get("personal_list", False),
    }


NOTICES = [
    notice(
        1,
        "2026학년도 동계 계절수업 안내",
        "\n".join(
            [
                "1. 수업기간: 2026. 12. 21.(월) ~ 2027. 1. 12.(화)",
                "3. 수강신청 가능 학점: 최대 7학점",
                "4. 수강료: 학점당 90,000원",
                "5. 수강신청 기간",
                "1 차 | 2026. 11. 30.( 월 ) ~ 12. 4.( 금 ) 10:00~17:00 | 온라인",
            ]
        ),
    ),
    notice(
        2,
        "[인문캠퍼스-교내근로] 동계방학 국가근로장학생 모집",
        "제출 장소: 인문캠퍼스 S1201 인문학생지원팀\n장학금 지급액: 시간당 10,320원",
    ),
    notice(
        3,
        "[자연캠퍼스-교내근로] 동계방학 국가근로장학생 선발 안내",
        "제출방법: 학생회관 Y1213 자연학생지원팀 방문 제출",
    ),
    notice(4, "예시 장학재단 장학생 모집 안내", "", images=["https://www.mju.ac.kr/poster.png"]),
    notice(
        5,
        "동계 계절수업 폐강 안내",
        "1.폐강과목 : 첨부파일 참조\n2.폐강과목 환불은 MSI에서 신청",
        attachments=[{"name": "폐강과목.xlsx", "url": "https://www.mju.ac.kr/file"}],
    ),
    notice(6, "동계방학 교내근로 선발 결과 안내", "선발자 명단은 첨부와 같습니다.", personal_list=True),
]


def helper() -> NoticeHelper:
    return NoticeHelper(NOTICES, today=date(2026, 12, 16))


def test_content_words_drop_question_words_and_add_synonym():
    words = content_words("겨울 계절학기는 최대 몇 학점까지 들을 수 있어요?")
    assert {"겨울", "동계", "계절학기", "계절수업", "최대", "학점"} <= set(words)
    assert "까지" not in "".join(words) and "수" not in words


def test_query_terms_do_not_cross_words():
    assert query_terms(["겨울", "계절"]) == {"겨울", "계절"}  # "울계"는 만들지 않는다
    assert bigrams("계절 수업") == ["계절", "절수", "수업"]


def test_bm25_ranks_matching_title_first():
    index = BM25(["동계 계절수업 안내", "국가근로장학생 모집", "학점포기 신청 안내"])
    scores = index.scores(query_terms(["학점포기"]))
    assert scores.index(max(scores)) == 2


def test_answer_quotes_line_with_credit_count():
    result = helper().answer("계절학기는 최대 몇 학점까지 들을 수 있어요?")
    assert result.action == "답변" and result.article_id == 1
    assert "3. 수강신청 가능 학점: 최대 7학점" in result.lines


def test_answer_marks_past_schedule():
    result = helper().answer("겨울 계절수업 수강신청 언제 해요?")
    assert result.action == "답변"
    assert any("11. 30" in line for line in result.lines)
    assert "이미 지났어요" in result.message


def test_asks_campus_when_both_campus_notices_match():
    assert helper().answer("교내근로 지원서는 어디로 내요?").action == "되묻기"


def test_campus_in_question_filters_other_campus():
    result = helper().answer("자연캠 교내근로 지원서는 어디로 내요?")
    assert result.action == "답변" and result.article_id == 3
    assert any("Y1213" in line for line in result.lines)


def test_short_question_asks_back():
    assert helper().answer("수강신청 언제예요?").action == "되묻기"


def test_personal_question_is_held():
    assert helper().answer("저 교내근로 선발됐어요?").action == "보류"


def test_image_only_notice_is_held_with_link():
    result = helper().answer("예시 장학재단 장학생 지원 자격이 뭐예요?")
    assert result.action == "보류" and "이미지" in result.message
    assert NOTICES[3]["url"] in result.message


def test_list_only_in_attachment_is_held():
    result = helper().answer("계절수업 폐강 과목 목록 알려주세요")
    assert result.action == "보류" and "폐강과목.xlsx" in result.message


def test_no_matching_notice_is_held():
    assert helper().answer("도서관 좌석 예약은 어떻게 해요?").action == "보류"


def test_last_date_fills_missing_year():
    assert last_date(["2026. 11. 30.( 월 ) ~ 12. 4.( 금 )"], 2026) == date(2026, 12, 4)
    assert last_date(["2026. 12. 21.(월) ~ 2027. 1. 12.(화)"], 2026) == date(2027, 1, 12)
    assert last_date(["날짜 없음"], 2026) is None


def test_word_nae_in_middle_is_not_personal():
    # "학교 내"의 '내'는 개인을 묻는 말이 아니라서 보류하면 안 된다.
    assert helper().answer("캠퍼스 내 교내근로 지원서는 어디로 내요?").action == "되묻기"
