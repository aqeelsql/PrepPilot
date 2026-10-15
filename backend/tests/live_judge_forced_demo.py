"""Manual-test helper for the question judge (dev only; real Groq judge
calls, throwaway Mongo database `prepPilot_selfcheck`, dropped at the end).

  1. Forces the first two generated questions off-topic: expect two
     QUESTION REJECTED log lines and the third (real) question returned.
  2. Forces all 5 attempts off-topic: expect a silent fallback question and
     a JUDGE EXHAUSTED warning; then the next question is generated and
     judged normally.
  3. Times the FIRST question of a new session (no prefetch: keyword
     extraction + generation + judge all happen in the setup request).
  4. Runs the README mongosh queries' pipelines against the records.

Run from backend/:  py tests/live_judge_forced_demo.py
"""

import sys
import time
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

OFF_TOPIC = [
    "What is the capital of Australia?",
    "Which camera do you use for your photography?",
    "How would you plan the seating chart for a wedding with 200 guests?",
    "What is your favourite pizza topping?",
    "How many planets are in the solar system?",
]
ROLE = "Backend Developer"
JD = "Build payment services. Requirements: Python, PostgreSQL, Kafka event streaming, REST API design, Kubernetes."
RESUME = "Built a payment reconciliation service in Django and PostgreSQL during an internship at FinPay."


def main():
    from bson import ObjectId
    from pymongo import MongoClient

    from app import database
    from app.config import settings

    client = MongoClient(settings.MONGO_URI.rsplit("/", 1)[0])
    db_name = "prepPilot_selfcheck"
    client.drop_database(db_name)
    database._client, database._db = client, client[db_name]
    db = database._db

    from app.modules.interview import service as interview_service
    from app.modules.interview.repository import InterviewSessionRepository
    from app.modules.question_gen import judge
    from app.modules.question_gen import service as generator

    real_generate = generator.generate_question_result

    def forced(n_off_topic):
        calls = {"n": 0}

        def fake(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] <= n_off_topic:
                return OFF_TOPIC[calls["n"] - 1], False
            return real_generate(*args, **kwargs)
        return fake

    print("\n== 1. first two generations forced off-topic ==")
    with mock.patch.object(generator, "generate_question_result", side_effect=forced(2)):
        question = judge.generate_checked_question(ROLE, JD, [], RESUME, session_id="demo-1", question_index=1)
    print("USER SEES:", question)
    print("Mongo attempts stored:", db.question_judgements.count_documents({"session_id": "demo-1"}))

    print("\n== 2. all 5 attempts forced off-topic, then the next question ==")
    with mock.patch.object(generator, "generate_question_result", side_effect=forced(5)):
        fallback = judge.generate_checked_question(ROLE, JD, [question], RESUME, session_id="demo-1", question_index=2)
    print("USER SEES (silent fallback):", fallback)
    following = judge.generate_checked_question(ROLE, JD, [question, fallback], RESUME, session_id="demo-1", question_index=3)
    print("NEXT QUESTION (fresh loop):", following)

    print("\n== 3. first question of a new session (no prefetch) ==")
    user = {"_id": ObjectId()}
    session = InterviewSessionRepository.create({"userId": user["_id"], "jobRole": ROLE, "jobDescription": JD, "resumeSummary": RESUME, "status": "setup"})
    started = time.perf_counter()
    first = interview_service.get_questions(user, str(session["_id"]))
    print(f"first question ready in {round((time.perf_counter() - started) * 1000)} ms "
          f"(keyword extraction + generation + judge): {first[0]['questionText']}")
    started = time.perf_counter()
    interview_service.prefetch_next_question(user, str(session["_id"]), 1, first[0]["questionId"])
    print(f"background prefetch of question 2 took {round((time.perf_counter() - started) * 1000)} ms (hidden behind answering question 1)")

    print("\n== 4. stats queries (same pipelines as the mongosh queries) ==")
    trail = list(db.question_judgements.find({"session_id": "demo-1"}, {"_id": 0, "question_index": 1, "attempt": 1, "question": 1, "passed": 1, "reason": 1, "error": 1, "judge_exhausted": 1}).sort([("question_index", 1), ("created_at", 1)]))
    for row in trail:
        print("  trail:", row)
    print("  rejections:", db.question_judgements.count_documents({"passed": False}))
    print("  stats:", list(db.question_judgements.aggregate(STATS_PIPELINE)))
    client.drop_database(db_name)


STATS_PIPELINE = [
    {"$facet": {
        "counts": [{"$group": {
            "_id": None,
            "passed": {"$sum": {"$cond": [{"$eq": ["$passed", True]}, 1, 0]}},
            "rejected": {"$sum": {"$cond": [{"$eq": ["$passed", False]}, 1, 0]}},
            "fail_open": {"$sum": {"$cond": [{"$gt": ["$error", None]}, 1, 0]}},
            "rate_limited": {"$sum": {"$cond": [{"$eq": ["$error", "rate_limited"]}, 1, 0]}},
            "exhausted_with_fallback": {"$sum": {"$cond": [{"$eq": ["$judge_exhausted", True]}, 1, 0]}},
        }}],
        "attempts_needed": [
            {"$group": {"_id": {"s": "$session_id", "q": "$question_index"}, "attempts": {"$max": "$attempt"}}},
            {"$group": {"_id": "$attempts", "questions": {"$sum": 1}}},
            {"$sort": {"_id": 1}},
        ],
    }},
]

if __name__ == "__main__":
    main()
