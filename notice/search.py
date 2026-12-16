"""공지 검색. 글자 2-gram으로 BM25 점수를 계산한다.

공지 문장은 띄어쓰기가 들쭉날쭉하고 조사가 붙어 있어서, 형태소 분석기 없이
공백을 지운 뒤 글자 두 개씩 잘라 비교했다("계절수업" -> 계절, 절수, 수업).
"""

import math
import re
from collections import Counter

# 질문에서 검색에 도움이 안 되는 말. 질문 유형은 answer.py에서 따로 본다.
QUESTION_WORDS = [
    "알려주세요",
    "알려줘",
    "보여주세요",
    "주세요",
    "언제",
    "어떻게",
    "어디로",
    "어디에",
    "어디서",
    "어디",
    "얼마",
    "뭐예요",
    "뭔가요",
    "무엇",
    "뭐",
    "몇",
    "해야",
    "하나요",
    "되나요",
    "돼요",
    "되요",
    "있어요",
    "있나요",
    "인가요",
    "예요",
    "이에요",
    "까지",
    "부터",
    "해요",
    "하면",
    "이번",
]
# 한 글자 조사 중 '가, 로, 의, 도'는 떼면 "평가", "근로", "강의", "제도"가 망가져서 뺐다.
PARTICLES = ("에서", "으로", "이랑", "하고", "은", "는", "을", "를", "이")
# "졸업하려면" -> "졸업", "폐강됐는데" -> "폐강"처럼 질문에 자주 붙는 끝말. 긴 것부터 확인한다.
ENDINGS = (
    "하려면",
    "되려면",
    "했는데",
    "됐는데",
    "됐어요",
    "했어요",
    "려면",
    "는데",
    "인데",
    "해서",
    "해도",
    "어야",
    "아야",
    "어요",
    "아요",
    "나요",
    "까요",
    "한",
    "할",
    "면",
)
# 학생들이 쓰는 말과 공지에 쓰인 말이 다른 경우
SYNONYMS = {
    "겨울": "동계",
    "동계": "겨울",
    "여름": "하계",
    "하계": "여름",
    "계절학기": "계절수업",
    "계절수업": "계절학기",
    "취소": "철회",
    "철회": "취소",
}


def normalize(text: str) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", text.lower())


def bigrams(text: str) -> list[str]:
    text = normalize(text)
    if len(text) < 2:
        return [text] if text else []
    return [text[i : i + 2] for i in range(len(text) - 1)]


def query_terms(words: list[str]) -> set[str]:
    """단어마다 따로 2-gram을 만든다. 단어 경계를 넘는 조합("울계" 같은 것)은 만들지 않는다."""
    return {term for word in words for term in bigrams(word)}


def content_words(question: str) -> list[str]:
    """질문에서 의문사와 조사를 떼고 내용 단어만 남긴다."""
    words = []
    for word in re.findall(r"[0-9a-zA-Z가-힣·]+", question):
        for stop in QUESTION_WORDS:
            word = word.replace(stop, "")
        for suffix in ENDINGS + PARTICLES:
            if len(word) > len(suffix) + 1 and word.endswith(suffix):
                word = word[: -len(suffix)]
                break
        # 한 글자만 남은 건("수", "총", "받") 검색에 도움이 안 돼서 버린다.
        if len(word) >= 2 or word.isdigit():
            words.append(word)
            if word in SYNONYMS:
                words.append(SYNONYMS[word])
    return words


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.counts = [Counter(bigrams(doc)) for doc in docs]
        self.lengths = [sum(count.values()) for count in self.counts]
        self.avg_length = sum(self.lengths) / max(len(self.lengths), 1) or 1
        df = Counter()
        for count in self.counts:
            df.update(count.keys())
        n = len(docs)
        self.idf = {term: math.log(1 + (n - freq + 0.5) / (freq + 0.5)) for term, freq in df.items()}
        # 공지 어디에도 없는 글자 조합은 가장 드문 조합과 같은 가중치로 본다.
        self.max_idf = math.log(1 + (n + 0.5) / 0.5)

    def scores(self, terms: set[str]) -> list[float]:
        result = []
        for count, length in zip(self.counts, self.lengths, strict=True):
            score = 0.0
            for term in terms:
                freq = count.get(term, 0)
                if freq:
                    norm = self.k1 * (1 - self.b + self.b * length / self.avg_length)
                    score += self.idf[term] * freq * (self.k1 + 1) / (freq + norm)
            result.append(score)
        return result

    def coverage(self, terms: set[str], index: int) -> float:
        """질문의 글자 조합 중 공지에 실제로 있는 비율(드문 조합일수록 크게 침)."""
        if not terms:
            return 0.0
        total = sum(self.idf.get(term, self.max_idf) for term in terms)
        found = sum(self.idf[term] for term in terms if term in self.counts[index])
        return found / total
