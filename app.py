import sqlite3
import time
from pathlib import Path
from flask import Flask, render_template, request, redirect, url_for, session

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "online_testing.db"

app = Flask(__name__)
app.secret_key = "dev-secret-key-for-testing-module"


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                test_id INTEGER NOT NULL,
                order_num INTEGER NOT NULL,
                prompt TEXT NOT NULL,
                option_a TEXT NOT NULL,
                option_b TEXT NOT NULL,
                option_c TEXT NOT NULL,
                option_d TEXT NOT NULL,
                correct_option TEXT NOT NULL,
                points INTEGER NOT NULL DEFAULT 1,
                FOREIGN KEY (test_id) REFERENCES tests (id)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS test_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_name TEXT NOT NULL,
                test_id INTEGER NOT NULL,
                score INTEGER NOT NULL,
                max_score INTEGER NOT NULL,
                status TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (test_id) REFERENCES tests (id)
            )
            """
        )

        existing_test = conn.execute("SELECT id FROM tests LIMIT 1").fetchone()
        if not existing_test:
            cursor = conn.execute(
                "INSERT INTO tests (title, duration_seconds) VALUES (?, ?)",
                ("Тест № 1: Основи тестування ПЗ", 300),
            )
            test_id = cursor.lastrowid
            sample_questions = [
                (
                    test_id,
                    1,
                    "Яка головна мета тест-кейсу?",
                    "Описати дизайн інтерфейсу",
                    "Перевірити конкретну умову або сценарій роботи системи",
                    "Замінити технічне завдання",
                    "Прискорити компіляцію коду",
                    "B",
                    2,
                ),
                (
                    test_id,
                    2,
                    "Що містить план тестування?",
                    "Лише список багів у базі даних",
                    "Обсяг, підхід, ресурси, розклад та критерії тестування",
                    "Вихідний код вебсервера",
                    "Паролі адміністраторів",
                    "B",
                    2,
                ),
                (
                    test_id,
                    3,
                    "Який статус спроби має зафіксуватися після завершення тесту студентом?",
                    "Чернетка",
                    "Завершено",
                    "Видалено",
                    "Очікує оплати",
                    "B",
                    2,
                ),
                (
                    test_id,
                    4,
                    "Що має відбутися, якщо студент натискає 'Далі' без обраної відповіді за умови обов'язкового поля?",
                    "Тест автоматично анулюється",
                    "Система показує повідомлення про необхідність обрати варіант відповіді",
                    "Зберігається порожня відповідь як правильна",
                    "Сторінка закривається",
                    "B",
                    2,
                ),
            ]
            conn.executemany(
                """
                INSERT INTO questions (
                    test_id, order_num, prompt, option_a, option_b, option_c, option_d, correct_option, points
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                sample_questions,
            )
        conn.commit()


def calculate_attempt_score(conn, test_id, answers):
    questions = conn.execute(
        "SELECT id, correct_option, points FROM questions WHERE test_id = ? ORDER BY order_num",
        (test_id,),
    ).fetchall()
    score = 0
    max_score = 0
    details = []
    for q in questions:
        max_score += q["points"]
        chosen = answers.get(str(q["id"]))
        is_correct = chosen == q["correct_option"]
        if is_correct:
            score += q["points"]
        details.append(
            {
                "question_id": q["id"],
                "chosen": chosen,
                "correct_option": q["correct_option"],
                "is_correct": is_correct,
                "points": q["points"] if is_correct else 0,
                "max_points": q["points"],
            }
        )
    return score, max_score, details


@app.route("/", methods=["GET"])
def index():
    with get_db_connection() as conn:
        test = conn.execute("SELECT * FROM tests ORDER BY id LIMIT 1").fetchone()
        questions = conn.execute(
            "SELECT * FROM questions WHERE test_id = ? ORDER BY order_num",
            (test["id"],),
        ).fetchall()
        attempts = conn.execute(
            """
            SELECT test_attempts.*, tests.title AS test_title
            FROM test_attempts
            JOIN tests ON test_attempts.test_id = tests.id
            ORDER BY test_attempts.id DESC
            """
        ).fetchall()

    student_name = session.get("student_name", "")
    answers = session.get("answers", {})
    error_message = session.pop("error_message", None)
    start_ts = session.get("start_ts")

    elapsed = int(time.time() - start_ts) if start_ts else 0
    remaining_seconds = max(0, test["duration_seconds"] - elapsed)

    current_index = int(request.args.get("q", 0))
    if current_index < 0:
        current_index = 0
    if current_index >= len(questions):
        current_index = max(0, len(questions) - 1)

    current_question = questions[current_index] if questions else None

    return render_template(
        "test_runner.html",
        test=test,
        questions=questions,
        current_question=current_question,
        current_index=current_index,
        student_name=student_name,
        answers=answers,
        error_message=error_message,
        remaining_seconds=remaining_seconds,
        attempts=attempts,
        result=session.get("last_result"),
    )


@app.route("/start", methods=["POST"])
def start_attempt():
    student_name = request.form.get("student_name", "").strip()
    if not student_name:
        session["error_message"] = "Введіть ПІБ або ім'я студента перед початком тесту."
        return redirect(url_for("index"))

    session["student_name"] = student_name
    session["answers"] = {}
    session["start_ts"] = time.time()
    session.pop("last_result", None)
    return redirect(url_for("index", q=0))


@app.route("/answer", methods=["POST"])
def save_answer():
    student_name = session.get("student_name", "").strip()
    if not student_name:
        session["error_message"] = "Спочатку вкажіть ім'я студента та почніть спробу."
        return redirect(url_for("index"))

    question_id = request.form.get("question_id")
    selected_option = request.form.get("selected_option")
    current_index = int(request.form.get("current_index", 0))
    direction = request.form.get("direction", "next")

    with get_db_connection() as conn:
        test = conn.execute("SELECT * FROM tests ORDER BY id LIMIT 1").fetchone()
        questions = conn.execute(
            "SELECT * FROM questions WHERE test_id = ? ORDER BY order_num",
            (test["id"],),
        ).fetchall()

    if direction == "prev":
        if selected_option and question_id:
            answers = session.get("answers", {})
            answers[str(question_id)] = selected_option
            session["answers"] = answers
        return redirect(url_for("index", q=max(0, current_index - 1)))

    if not selected_option:
        session["error_message"] = "Оберіть варіант відповіді, щоб перейти далі."
        return redirect(url_for("index", q=current_index))

    answers = session.get("answers", {})
    answers[str(question_id)] = selected_option
    session["answers"] = answers

    next_index = min(len(questions) - 1, current_index + 1)
    return redirect(url_for("index", q=next_index))


@app.route("/submit", methods=["POST"])
def submit_attempt():
    student_name = session.get("student_name", "").strip()
    if not student_name:
        session["error_message"] = "Не вказано студента для завершення тесту."
        return redirect(url_for("index"))

    question_id = request.form.get("question_id")
    selected_option = request.form.get("selected_option")
    current_index = int(request.form.get("current_index", 0))

    answers = session.get("answers", {})
    if question_id and selected_option:
        answers[str(question_id)] = selected_option
        session["answers"] = answers

    with get_db_connection() as conn:
        test = conn.execute("SELECT * FROM tests ORDER BY id LIMIT 1").fetchone()
        questions = conn.execute(
            "SELECT * FROM questions WHERE test_id = ? ORDER BY order_num",
            (test["id"],),
        ).fetchall()

        unanswered = [q["order_num"] for q in questions if str(q["id"]) not in answers]
        if unanswered:
            session["error_message"] = (
                f"Не можна завершити тест: не надано відповіді на питання № {', '.join(map(str, unanswered))}."
            )
            return redirect(url_for("index", q=current_index))

        score, max_score, details = calculate_attempt_score(conn, test["id"], answers)
        status = "Завершено"
        conn.execute(
            """
            INSERT INTO test_attempts (student_name, test_id, score, max_score, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (student_name, test["id"], score, max_score, status, int(time.time())),
        )
        conn.commit()

    session["last_result"] = {
        "student_name": student_name,
        "test_title": test["title"],
        "score": score,
        "max_score": max_score,
        "status": status,
        "details": details,
    }
    session.pop("start_ts", None)
    return redirect(url_for("index", q=current_index))


@app.route("/reset", methods=["POST"])
def reset_attempt():
    session.pop("student_name", None)
    session.pop("answers", None)
    session.pop("start_ts", None)
    session.pop("last_result", None)
    session.pop("error_message", None)
    return redirect(url_for("index", q=0))


if __name__ == "__main__":
    init_db()
    app.run(debug=True)