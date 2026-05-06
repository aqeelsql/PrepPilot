import bcrypt

from app import create_app
from app.extensions import get_db
from app.services.question_generator import generate_question_set
from app.utils import now_utc


def hash_password(password):
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def run():
    app = create_app()
    with app.app_context():
        db = get_db()
        email = "test@preppilot.com"
        db.users.delete_one({"email": email})

        user = {
            "fullName": "Test User",
            "firstName": "Test",
            "lastName": "User",
            "email": email,
            "password": hash_password("password123"),
            "isActive": True,
            "aiCredits": 47,
            "targetJobRole": "Software Engineer",
            "linkedIn": "https://www.linkedin.com/in/test-user",
            "avatarUrl": None,
            "profilePicture": None,
            "resume": {
                "fileName": None,
                "fileSize": None,
                "uploadedAt": None,
                "isActive": False,
                "url": None,
                "summary": "",
                "charactersExtracted": 0,
            },
            "createdAt": now_utc(),
            "updatedAt": now_utc(),
        }
        user_id = db.users.insert_one(user).inserted_id

        sample_roles = ["Software Engineer", "Data Analyst", "Product Manager", "Cybersecurity Analyst", "Frontend Developer"]
        for index, role in enumerate(sample_roles):
            score = 68 + index * 5
            session = {
                "userId": user_id,
                "jobRole": role,
                "jobDescription": f"Practice session for a {role} role.",
                "resumeRef": None,
                "resumeSummary": "",
                "resumeTextCharacters": 0,
                "contextUsed": "job role only",
                "mode": "mock" if index % 2 else "tutor",
                "status": "completed",
                "duration": 520 + index * 80,
                "overallScore": score,
                "confidenceScore": score - 2,
                "communicationScore": score + 1,
                "answerQuality": score,
                "speechPace": 122 + index * 3,
                "fillerWordCount": max(2, 11 - index),
                "eyeContactScore": 62 + index * 6,
                "postureScore": 70 + index * 4,
                "weakAreas": [
                    {
                        "area": "Filler words" if index < 3 else "Answer structure",
                        "severity": "critical" if index < 2 else "warning",
                        "description": "Reduce filler phrases and use cleaner pauses."
                        if index < 3
                        else "Use situation, action, and result to tighten answers.",
                    }
                ],
                "emotionDistribution": {"neutral": 40, "confident": 35, "nervous": 20, "stressed": 5},
                "questions": [],
                "answers": [],
                "createdAt": now_utc(),
                "updatedAt": now_utc(),
            }
            session_id = db.interviewsessions.insert_one(session).inserted_id
            question_ids = []
            answer_ids = []
            for order, text in enumerate(generate_question_set(role, total=4), start=1):
                question_id = db.questions.insert_one(
                    {"sessionId": session_id, "order": order, "questionText": text, "createdAt": now_utc(), "updatedAt": now_utc()}
                ).inserted_id
                answer_id = db.answers.insert_one(
                    {
                        "sessionId": session_id,
                        "questionId": question_id,
                        "answerText": "I used a structured example, explained my actions, and described the impact clearly.",
                        "score": score,
                        "confidenceScore": score - 2,
                        "feedbackNote": "Good structure. Add more measurable outcomes next time.",
                        "duration": 75,
                        "createdAt": now_utc(),
                        "updatedAt": now_utc(),
                    }
                ).inserted_id
                question_ids.append(question_id)
                answer_ids.append(answer_id)
            db.interviewsessions.update_one({"_id": session_id}, {"$set": {"questions": question_ids, "answers": answer_ids}})

        print("Seed complete.")
        print("Email: test@preppilot.com")
        print("Password: password123")


if __name__ == "__main__":
    run()
