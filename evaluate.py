"""평가 질문으로 답변 기능을 채점한다.

    uv run python evaluate.py 평가/개발-30.json

- 동작: 기대한 동작(답변, 되묻기, 보류)과 같은지
- 근거: 답변 문항에서 고른 공지가 정답 근거 공지 중 하나인지
- 사실: 답변 문항에서 보여준 문장에 정답 사실(문자열)이 모두 들어 있는지
"""

import argparse
import json
from datetime import date
from pathlib import Path

from notice.answer import NoticeHelper, load_notices


def evaluate(questions: list[dict], helper: NoticeHelper) -> tuple[dict, list[dict]]:
    rows = []
    for q in questions:
        result = helper.answer(q["question"])
        # 띄어쓰기만 다른 경우("90,000 원")는 같은 사실로 본다.
        shown = "".join("".join(result.lines).split())
        row = {
            "id": q["id"],
            "question": q["question"],
            "expected": q["action"],
            "got": result.action,
            "action_ok": result.action == q["action"],
            "article_id": result.article_id,
        }
        if q["action"] == "답변":
            row["evidence_ok"] = result.article_id in q["evidence"]
            row["missing_facts"] = [fact for fact in q["facts"] if "".join(fact.split()) not in shown]
        rows.append(row)

    answers = [row for row in rows if row["expected"] == "답변"]
    summary = {
        "동작 일치": f"{sum(r['action_ok'] for r in rows)}/{len(rows)}",
        "답변 문항 근거 공지 일치": f"{sum(r['evidence_ok'] for r in answers)}/{len(answers)}",
        "답변 문항 사실 모두 포함": f"{sum(r['action_ok'] and not r['missing_facts'] for r in answers)}/{len(answers)}",
    }
    for action in ("답변", "되묻기", "보류"):
        part = [r for r in rows if r["expected"] == action]
        summary[f"{action} 문항 동작 일치"] = f"{sum(r['action_ok'] for r in part)}/{len(part)}"
    return summary, rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("questions", type=Path)
    parser.add_argument(
        "--today", default="2026-12-16", help="지난 일정을 판단할 기준일(결과를 다시 내도 같게 나오도록 고정)"
    )
    args = parser.parse_args()

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    helper = NoticeHelper(load_notices(), today=date.fromisoformat(args.today))
    summary, rows = evaluate(questions, helper)

    for key, value in summary.items():
        print(f"{key}: {value}")
    for row in rows:
        if not row["action_ok"] or row.get("missing_facts") or row.get("evidence_ok") is False:
            print(
                f"- {row['id']}. {row['question']} -> 기대 {row['expected']}, 결과 {row['got']}, 공지 {row['article_id']}"
            )

    out = args.questions.with_name(args.questions.stem.replace("-30", "") + "-결과.json")
    out.write_text(
        json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(f"문항별 결과: {out}")


if __name__ == "__main__":
    main()
