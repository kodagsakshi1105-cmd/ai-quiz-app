from flask import Flask, render_template, request, redirect, url_for, session, flash
from dotenv import load_dotenv
import os
from openai import OpenAI
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import json
import uuid  # 🔥 added for randomness

# -----------------------------
# LOAD ENV + OPENAI SETUP
# -----------------------------
load_dotenv()
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# -----------------------------
# FLASK SETUP
# -----------------------------
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "supersecretkey")

# -----------------------------
# DATABASE
# -----------------------------
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///scores.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(200), unique=True)
    password = db.Column(db.String(200))

class Score(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(200))
    language = db.Column(db.String(50))
    score = db.Column(db.Integer)

with app.app_context():
    db.create_all()

# -----------------------------
# ROUTES
# -----------------------------
@app.route("/")
def home():
    return render_template("login.html")

@app.route("/login", methods=["POST"])
def login():
    username = request.form.get("username")
    password = request.form.get("password")
    user = User.query.filter_by(username=username).first()
    if user and check_password_hash(user.password, password):
        session["username"] = username
        return redirect(url_for("dashboard"))
    flash("Invalid credentials")
    return redirect(url_for("home"))

@app.route("/signup")
def signup_page():
    return render_template("signup.html")

@app.route("/signup", methods=["POST"])
def signup_post():
    username = request.form.get("username")
    password = request.form.get("password")
    if User.query.filter_by(username=username).first():
        flash("Username already exists")
        return redirect(url_for("signup_page"))
    
    hashed_password = generate_password_hash(password)
    db.session.add(User(username=username, password=hashed_password))
    db.session.commit()
    flash("Signup successful. Please login.")
    return redirect(url_for("home"))

@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    if "username" not in session:
        return redirect(url_for("home"))

    languages = ["C", "C++", "C#", "Java", "Python"]

    # Scores and attempts for this user
    user_scores = {}
    for lang in languages:
        record = Score.query.filter_by(username=session["username"], language=lang).first()
        if record:
            attempts = record.score // 10  # each quiz = 10 questions
            user_scores[lang] = {"score": record.score, "attempts": attempts}
        else:
            user_scores[lang] = {"score": 0, "attempts": 0}

    if request.method == "POST":
        language = request.form.get("language")
        session["language"] = language
        session["score"] = 0
        session["question_number"] = 0
        return redirect(url_for("start_quiz"))

    return render_template("dashboard.html", languages=languages, user_scores=user_scores)

# -----------------------------
# GENERATE AI QUESTION (UPDATED)
# -----------------------------
def generate_question(language):
    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=1.0,  # 🔥 randomness added
            messages=[
                {
                    "role": "system",
                    "content": (
                        f"You are a quiz generator. Always generate a NEW and UNIQUE MCQ. "
                        f"Never repeat a previous question. "
                        f"Generate an MCQ in {language}.\n"
                        f"Random seed: {uuid.uuid4()}\n\n"
                        "Return ONLY valid JSON:\n"
                        '{ "question": "...", "options": ["opt1","opt2","opt3","opt4"], "answer": "A" }'
                    )
                }
            ]
        )

        raw = response.choices[0].message.content.strip()

        raw = raw.strip("` \n")
        if raw.startswith("json"):
            raw = raw[4:].strip()

        return json.loads(raw)

    except Exception as e:
        print("Question generation failed:", e)
        return {
            "question": "Error generating question. Please try again.",
            "options": ["Option A", "Option B", "Option C", "Option D"],
            "answer": "A"
        }

# -----------------------------
# QUIZ ROUTES
# -----------------------------
@app.route("/start_quiz")
def start_quiz():
    if "username" not in session or "language" not in session:
        return redirect(url_for("dashboard"))

    if session.get("question_number", 0) >= 10:
        return redirect(url_for("finish_quiz"))

    q = generate_question(session["language"])
    session["current_question"] = q
    session["question_number"] = session.get("question_number", 0) + 1

    letters = ["A", "B", "C", "D"]
    option_pairs = list(zip(letters, q["options"]))

    return render_template(
        "quiz.html",
        q=q,
        option_pairs=option_pairs,
        score=session.get("score", 0),
        qnum=session["question_number"]
    )

@app.route("/submit_answer", methods=["POST"])
def submit_answer():
    selected = request.form.get("option")
    q = session.get("current_question")

    if not q:
        return redirect(url_for("dashboard"))

    if selected == q.get("answer"):
        session["score"] += 1

    return redirect(url_for("start_quiz"))

@app.route("/finish_quiz", methods=["POST", "GET"])
def finish_quiz():
    if "username" not in session or "language" not in session:
        return redirect(url_for("dashboard"))

    existing_score = Score.query.filter_by(
        username=session["username"], language=session["language"]
    ).first()

    if existing_score:
        existing_score.score += session.get("score", 0)
    else:
        db.session.add(Score(
            username=session["username"],
            language=session["language"],
            score=session.get("score", 0)
        ))

    db.session.commit()

    flash(f"Quiz finished! Your score: {session.get('score', 0)}")

    session.pop("current_question", None)
    session.pop("language", None)
    session.pop("score", None)
    session.pop("question_number", None)

    return redirect(url_for("dashboard"))

@app.route("/scores")
def scores():
    if "username" not in session:
        return redirect(url_for("home"))

    all_scores = Score.query.filter_by(username=session["username"]).all()
    return render_template("scores.html", results=all_scores)

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully")
    return redirect(url_for("home"))

# -----------------------------
# RUN APP
# -----------------------------
if __name__ == "__main__":
    import os

    # Get the port Render assigns, default to 5000 locally
    port = int(os.environ.get("PORT", 5000))
    
    # Run the app on all network interfaces
    app.run(host="0.0.0.0", port=port)

