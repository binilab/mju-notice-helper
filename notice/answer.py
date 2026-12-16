"""모은 공지만 근거로 질문에 답한다. 근거가 없거나 애매하면 답하지 않고 되묻거나 보류한다.

    uv run python -m notice.answer "계절학기 최대 몇 학점까지 들을 수 있어요?"

답변은 공지 문장을 그대로 보여준다. 모델이 문장을 새로 쓰지 않으니 날짜나 금액을
지어낼 일은 없지만, 대신 질문에 맞는 줄을 고르는 규칙이 틀리면 엉뚱한 줄이 나온다.
"""

import argparse
import json
import math
import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .search import BM25, bigrams, content_words, query_terms

NOTICE_FILE = Path(__file__).resolve().parent.parent / "data" / "notices.jsonl"

# 질문 유형별로 (질문에 나오는 말, 답이 있는 줄에 나오는 패턴, 있으면 조금 더 쳐주는 말)
DATE = (
    r"\d{4}\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}|\d{1,2}\s*\.\s*\d{1,2}\s*\.?\s*\(|\d{1,2}월\s*\d{1,2}일"
    r"|\d{1,2}\s*\.\s*중순|\d+\s*(주|일|개월)\s*(전|이내|후)"
)
# 줄 끝이 이렇게 끝나지 않으면 문장이 줄바꿈으로 잘린 것으로 본다.
SENTENCE_END = re.compile(r"[.!?)\]:]$|[다요음함됨임]$")
HEADING = re.compile(r"^\s*(\(\d+\)|\d+\s*\.|■)")
LIST_MARK = re.compile(r"^\s*([0-9]+[.)]|[가-하][.)]|\(\d+\)|[※\-•▶■☞①-⑳*])")
INTENTS = [
    (r"언제|기간|마감|며칠|날짜|일정", DATE, r"기간|마감|까지|일정|일시|부터|~|∼"),
    (r"얼마|금액|비용|시급|시간당", r"\d[\d,]*\s*원|\d+\s*만\s*원", r"수강료|등록금|금액|지급"),
    (r"몇\s*학점", r"\d+\s*학점", r"최대|가능"),
    (r"몇\s*명", r"\d+\s*명", r"인원|미만|이상"),
    (r"몇\s*시간", r"\d+\s*시간", r"최소|최대"),
    (r"몇\s*주", r"\d+\s*주", r"이상|미만"),
    (r"어디", r"팀|센터|사무실|[A-Z]\d{3,}|\d+층", r"방문|접수|장소|제출"),
    (r"어떻게|방법", r"방법|MSI|학생정보시스템|방문|접수", r"신청"),
    (r"자격|대상|조건|누가", r"자격|대상|조건|이상인", r"신청"),
    (r"성적|평점|몇\s*점", r"[A-F][+0]|\d\.\d|\d+\s*점", r"성적|평점|최고"),
    (r"되나요|돼요|있나요|가능|할\s*수", r"불가|가능|금지|없|않", r"반드시|경우"),
]
# 첨부파일에만 있는 내용을 묻는 질문
ASKS_LIST = re.compile(r"목록|명단|리스트|시간표|양식")
SEMESTER = re.compile(r"(20\d{2})\s*(?:학년도|년)?\s*(\d)\s*학기")
# "학교 내 시설"처럼 '내'가 개인을 뜻하지 않는 경우가 있어서 '제·내'는 질문 맨 앞일 때만 본다.
PERSONAL = re.compile(r"(^|\s)(저|제가|내가)\s|^(제|내)\s|선발됐|합격했|붙었|입금됐")
CAMPUSES = ("인문", "자연")
ATTACHMENT_ONLY = re.compile(r"첨부\s*(파일)?\s*(참조|참고)|붙임\s*참조")
NOT_YET = re.compile(r"추후\s*(공지|안내)")
NO_EVIDENCE = "모은 공지에서 근거를 찾지 못했어요. 학교 홈페이지 공지사항에서 직접 확인해 주세요."
# 질문 글자 조합 중 이 비율 이상이 공지에 있어야 그 공지를 근거로 본다(개발용 질문을 보고 정함).
MIN_COVERAGE = 0.3


@dataclass
class Answer:
    action: str  # 답변, 되묻기, 보류
    message: str
    article_id: int | None = None
    lines: list[str] = field(default_factory=list)
    candidates: list[int] = field(default_factory=list)


def load_notices(path: Path = NOTICE_FILE) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def campus_of(notice: dict) -> str | None:
    # 캠퍼스 공지는 제목 앞에 "[인문캠퍼스-교내근로]"처럼 붙어 있어서 앞부분만 본다.
    for campus in CAMPUSES:
        if campus in notice["title"][:15]:
            return campus
    return None


def last_date(lines: list[str], fallback_year: int) -> date | None:
    """줄에 나온 날짜 중 가장 늦은 날짜. '2026. 11. 30. ~ 12. 4.'처럼 연도가 빠지면 앞의 연도를 쓴다."""
    found = []
    for line in lines:
        year = fallback_year
        for match in re.finditer(r"(?:(\d{4})\s*\.\s*)?(\d{1,2})\s*\.\s*(\d{1,2})\s*\.", line):
            year = int(match[1]) if match[1] else year
            try:
                found.append(date(year, int(match[2]), int(match[3])))
            except ValueError:
                continue
    return max(found) if found else None


class NoticeHelper:
    def __init__(self, notices: list[dict], today: date | None = None):
        self.notices = notices
        self.today = today or date.today()
        self.title_index = BM25([notice["title"] for notice in notices])
        self.body_index = BM25([notice["title"] + " " + notice["text"] for notice in notices])

    def rank(self, question: str) -> list[tuple[float, int]]:
        terms = query_terms(content_words(question))
        title_scores = self.title_index.scores(terms)
        body_scores = self.body_index.scores(terms)
        ranked = []
        for i, notice in enumerate(self.notices):
            campus = campus_of(notice)
            # 질문에 캠퍼스가 있으면 다른 캠퍼스 공지는 뺀다.
            if campus and any(c in question for c in CAMPUSES) and campus not in question:
                continue
            ranked.append((2 * title_scores[i] + body_scores[i], i))
        return sorted(ranked, reverse=True)

    def pick_lines(self, question: str, notice: dict) -> list[str]:
        """질문 유형마다 점수가 가장 높은 줄을 고른다.

        공지는 이미 질문 주제로 골랐으니, 줄을 고를 때는 주제어가 겹치는지보다
        날짜·금액처럼 질문이 묻는 형태가 있는지를 더 크게 본다. 긴 줄(표 전체가
        한 줄로 들어간 경우)이 겹치는 글자가 많다는 이유로 뽑히지 않게 길이로 나눈다.
        """
        query = query_terms(content_words(question))
        intents = [(pattern, hint) for asks, pattern, hint in INTENTS if re.search(asks, question)]
        semester = SEMESTER.search(question)
        lines = list(dict.fromkeys(notice["text"].splitlines()))
        line_terms = [set(bigrams(line)) for line in lines]
        # 공지 안에서 거의 모든 줄에 나오는 말("계절수업" 같은 주제어)은 줄을 고르는 데 덜 쓴다.
        weight = {term: math.log(1 + len(lines) / (1 + sum(term in terms for terms in line_terms))) for term in query}

        def overlap(terms: set[str]) -> float:
            if not terms:
                return 0.0
            return sum(weight[term] for term in query & terms) / math.sqrt(len(terms))

        def score(i: int, pattern: str | None = None, hint: str | None = None) -> float:
            line = lines[i]
            value = overlap(line_terms[i])
            # 표 행은 첫 칸이 그 행의 이름이라("등록 | 기간 | ..."), 첫 칸이 질문과 겹치면 더 쳐준다.
            label = line.split(" | ")[0]
            if " | " in line and len(label) <= 15:
                value += min(1.0, overlap(set(bigrams(label))))
            if pattern and re.search(pattern, line):
                value += 2.0
            if hint:
                value += min(1.0, 0.5 * len(set(re.findall(hint, line))))
            # "2027학년도 1학기"처럼 학기를 짚어 물으면 그 학기가 적힌 줄을 먼저 본다.
            if semester and semester[1] in line and f"{semester[2]}학기" in line:
                value += 1.5
            return value

        # 바로 위 두 줄에 질문 주제어가 있으면 더 쳐준다. 소제목("5. 수강신청 기간")이면 아래 표 행의
        # 제목이나 마찬가지라 그대로 더하고, 일반 문장이면 절반만 더한다.
        def with_context(i: int, pattern: str | None, hint: str | None) -> float:
            bonus = sum(
                (1.0 if HEADING.match(lines[j]) else 0.5) * overlap(line_terms[j]) for j in range(max(0, i - 2), i)
            )
            return score(i, pattern, hint) + bonus

        picked = []
        for pattern, hint in intents or [(None, None)]:
            ranked = sorted(((with_context(i, pattern, hint), i) for i in range(len(lines))), reverse=True)
            if not ranked or ranked[0][0] <= 0.2:
                continue
            best = ranked[0][0]
            for value, i in ranked[:2]:
                if value >= best * 0.9 and i not in [j for _, j in picked]:
                    picked.append((value, i))
        picked.sort(reverse=True)

        result = []
        for rank, (_, i) in enumerate(picked[:4]):
            result.append(i)
            line = lines[i]
            # 문장이 줄바꿈으로 잘렸으면 다음 줄을 붙인다.
            if (
                len(line) >= 25
                and not SENTENCE_END.search(line)
                and i + 1 < len(lines)
                and not LIST_MARK.match(lines[i + 1])
            ):
                result.append(i + 1)
            # 가장 위에 뽑힌 줄이 "(2) 폐강과목의 환불을 원하는 경우" 같은 소제목 아래에 있으면
            # 그 소제목 아래 줄을 함께 보여준다(다섯 줄 이하일 때만).
            if rank == 0:
                result += self.section(lines, i)
        return [lines[i] for i in dict.fromkeys(result)]

    @staticmethod
    def section(lines: list[str], i: int) -> list[int]:
        start = i
        while start > 0 and not HEADING.match(lines[start]) and i - start < 5:
            start -= 1
        if not HEADING.match(lines[start]):
            return []
        end = start + 1
        while end < len(lines) and not HEADING.match(lines[end]) and end - start <= 5:
            end += 1
        if end - start > 5:
            return []
        return list(range(start, end))

    def answer(self, question: str) -> Answer:
        if PERSONAL.search(question):
            return Answer(
                "보류",
                "개인별 결과나 정보는 공지로 확인할 수 없어요. 학생정보시스템(MSI)이나 담당 부서에서 확인해 주세요.",
            )

        ranked = self.rank(question)
        words = content_words(question)
        if not ranked or ranked[0][0] == 0:
            return Answer("보류", NO_EVIDENCE)
        top_score, top = ranked[0]
        if self.body_index.coverage(query_terms(words), top) < MIN_COVERAGE:
            return Answer("보류", NO_EVIDENCE)

        close = [i for score, i in ranked[1:4] if score >= top_score * 0.75]
        candidates = [top] + close

        # 인문·자연 캠퍼스 공지가 둘 다 걸리면 캠퍼스부터 묻는다.
        campuses = {campus_of(self.notices[i]) for i in candidates} - {None}
        if len(campuses) == 2 and not any(c in question for c in CAMPUSES):
            return Answer(
                "되묻기",
                "인문캠퍼스와 자연캠퍼스 공지가 따로 있어요. 어느 캠퍼스인지 알려 주세요.",
                candidates=candidates,
            )

        # "휴학 신청은 어떻게 해요?"처럼 내용이 짧으면 어떤 공지를 말하는지 먼저 확인한다.
        if len("".join(dict.fromkeys(words))) <= 5:
            titles = "\n".join(f"- {self.notices[i]['title']}" for i in candidates)
            return Answer(
                "되묻기",
                f"어떤 내용을 찾는지 조금 더 알려 주세요. 이런 공지가 있어요.\n{titles}",
                candidates=candidates,
            )

        notice = self.notices[top]
        link = f"원문: {notice['url']}"
        if notice.get("personal_list"):
            return Answer("보류", f"개인 명단이 담긴 공지라 내용을 보여주지 않아요.\n{link}", notice["article_id"])
        if not notice["text"] and notice.get("images"):
            return Answer(
                "보류",
                f"「{notice['title']}」 공지는 본문이 이미지라 읽지 못했어요. 원문에서 확인해 주세요.\n{link}",
                notice["article_id"],
            )

        # 목록·명단·양식을 묻는데 공지에 "첨부파일 참조"가 있으면 첨부에만 있는 내용으로 본다.
        terms = query_terms(words)
        if ASKS_LIST.search(question):
            for line in notice["text"].splitlines():
                if ATTACHMENT_ONLY.search(line) and terms & set(bigrams(line)):
                    files = ", ".join(file["name"] for file in notice.get("attachments", [])) or "첨부파일"
                    return Answer(
                        "보류",
                        f"이 내용은 첨부파일({files})에만 있어서 아직 읽지 못해요.\n> {line}\n{link}",
                        notice["article_id"],
                        [line],
                    )

        lines = self.pick_lines(question, notice)
        if not lines:
            return Answer(
                "보류",
                f"「{notice['title']}」 공지에서 질문에 맞는 문장을 찾지 못했어요.\n{link}",
                notice["article_id"],
            )
        if NOT_YET.search(lines[0]):
            return Answer(
                "보류",
                f"공지에 아직 '추후 공지 예정'이라고만 적혀 있어요.\n> {lines[0]}\n{link}",
                notice["article_id"],
                lines,
            )

        quoted = "\n".join(f"> {line}" for line in lines)
        message = f"「{notice['title']}」({notice['posted_at']}) 공지에 이렇게 나와 있어요.\n{quoted}"
        end = last_date(lines, int(notice["posted_at"][:4]))
        if end and end < self.today:
            message += f"\n※ 공지에 적힌 날짜({end:%Y-%m-%d})가 이미 지났어요."
        return Answer("답변", f"{message}\n{link}", notice["article_id"], lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question")
    args = parser.parse_args()
    result = NoticeHelper(load_notices()).answer(args.question)
    print(f"[{result.action}]\n{result.message}")


if __name__ == "__main__":
    main()
