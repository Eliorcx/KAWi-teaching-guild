
import os
import base64
import json
from datetime import datetime
from flask import Flask, request, jsonify, render_template, session
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from groq import Groq
import requests

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-secret")

database_url = os.getenv("DATABASE_URL", "sqlite:///kawi.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

db = SQLAlchemy(app)

groq_client = Groq(api_key=os.getenv("GROQ_API_KEY")) if os.getenv("GROQ_API_KEY") else None

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    category = db.Column(db.String(100), default="General Learning")
    points = db.Column(db.Integer, default=0)
    answered = db.Column(db.Integer, default=0)
    responses = db.Column(db.Integer, default=0)
    image_uploads = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Chat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    message = db.Column(db.Text, nullable=False)
    reply = db.Column(db.Text, nullable=False)
    chat_group = db.Column(db.String(100), default="default")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def current_user():
    if not session.get("user_id"):
        return None
    return db.session.get(User, session["user_id"])

def ai_reply(messages, model=None):
    if not groq_client:
        raise RuntimeError("GROQ_API_KEY is not configured.")

    result = groq_client.chat.completions.create(
        model=model or os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        messages=messages,
        temperature=0.7,
        max_tokens=1500
    )
    return result.choices[0].message.content

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    confirm = data.get("confirm_password") or ""

    if not name or not email or not password:
        return jsonify(error="Complete all required fields."), 400
    if password != confirm:
        return jsonify(error="Passwords do not match."), 400
    if len(password) < 8:
        return jsonify(error="Password must be at least 8 characters."), 400
    if User.query.filter_by(email=email).first():
        return jsonify(error="This email is already registered."), 409

    user = User(
        name=name,
        email=email,
        password=generate_password_hash(password)
    )
    db.session.add(user)
    db.session.commit()
    session["user_id"] = user.id

    return jsonify(success=True, name=user.name, category=user.category)

@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    user = User.query.filter_by(email=email).first()
    if not user or not check_password_hash(user.password, password):
        return jsonify(error="Incorrect email or password."), 401

    session["user_id"] = user.id
    return jsonify(success=True, name=user.name, category=user.category)

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify(success=True)

@app.route("/api/me")
def me():
    user = current_user()
    if not user:
        return jsonify(logged_in=False)

    return jsonify(
        logged_in=True,
        name=user.name,
        email=user.email,
        category=user.category,
        points=user.points,
        answered=user.answered,
        responses=user.responses,
        image_uploads=user.image_uploads
    )

@app.route("/api/category", methods=["POST"])
def change_category():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401

    category = (request.get_json() or {}).get("category", "").strip()
    if not category:
        return jsonify(error="Choose a learning category."), 400

    user.category = category
    db.session.commit()
    return jsonify(success=True, category=category)

@app.route("/api/chat", methods=["POST"])
def chat():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401
    if not groq_client:
        return jsonify(error="AI service is not configured."), 503
    if user.responses >= 15:
        return jsonify(error="Your free quota has expired."), 403

    data = request.get_json() or {}
    message = (data.get("message") or "").strip()
    chat_group = (data.get("chat_group") or "default")[:100]
    image = data.get("image")

    if not message and not image:
        return jsonify(error="Enter a message or upload an image."), 400

    if image and user.image_uploads >= 5:
        return jsonify(error="Your free image upload quota has expired."), 403

    history = Chat.query.filter_by(
        user_id=user.id,
        chat_group=chat_group
    ).order_by(Chat.created_at.desc()).limit(10).all()
    history.reverse()

    messages = [{
        "role": "system",
        "content": (
            "You are KAWI Study Guild, a patient, friendly and knowledgeable "
            "teacher. Teach step by step, explain concepts clearly, use examples "
            "and adapt to the student's level. The student's learning category is "
            + user.category + ". Never pretend generated questions are official past questions."
        )
    }]

    for item in history:
        messages.append({"role": "user", "content": item.message})
        messages.append({"role": "assistant", "content": item.reply})

    if image:
        if not image.startswith("data:image/"):
            return jsonify(error="Invalid image format."), 400

        content = [
            {"type": "text", "text": message or "Please explain this image."},
            {"type": "image_url", "image_url": {"url": image}}
        ]
        messages.append({"role": "user", "content": content})
        model = os.getenv(
            "GROQ_VISION_MODEL",
            "meta-llama/llama-4-scout-17b-16e-instruct"
        )
    else:
        messages.append({"role": "user", "content": message})
        model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

    try:
        answer = ai_reply(messages, model)
    except Exception:
        app.logger.exception("Groq request failed")
        return jsonify(error="The AI could not complete that request. Please try again."), 503

    user.responses += 1
    if image:
        user.image_uploads += 1

    db.session.add(Chat(
        user_id=user.id,
        message=message or "[Image uploaded]",
        reply=answer,
        chat_group=chat_group
    ))
    db.session.commit()

    return jsonify(reply=answer, responses=user.responses)

@app.route("/api/history")
def history():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401

    group = request.args.get("chat_group", "default")
    chats = Chat.query.filter_by(
        user_id=user.id,
        chat_group=group
    ).order_by(Chat.created_at.asc()).all()

    return jsonify(chats=[
        {"message": c.message, "reply": c.reply}
        for c in chats
    ])

@app.route("/api/manual", methods=["POST"])
def manual():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401
    if user.responses >= 15:
        return jsonify(error="Your free quota has expired."), 403

    topic = (request.get_json() or {}).get("topic", "").strip()
    if not topic:
        return jsonify(error="Enter a topic."), 400

    try:
        answer = ai_reply([
            {
                "role": "system",
                "content": "Write a clear, detailed study manual with headings, examples, definitions and a short summary. Do not use voice or audio."
            },
            {
                "role": "user",
                "content": f"Create a study manual for {user.category}: {topic}"
            }
        ])
    except Exception:
        app.logger.exception("Manual generation failed")
        return jsonify(error="Could not create the manual. Please try again."), 503

    user.responses += 1
    db.session.commit()
    return jsonify(manual=answer, responses=user.responses)

@app.route("/api/question", methods=["POST"])
def question():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401
    if user.responses >= 15:
        return jsonify(error="Your free quota has expired."), 403

    topic = ((request.get_json() or {}).get("topic") or "general revision").strip()

    try:
        answer = ai_reply([
            {
                "role": "system",
                "content": (
                    "Create exactly one original exam-style practice question. "
                    "Return JSON only with keys question, options (array of four), "
                    "correct_answer (A, B, C or D), and explanation. "
                    "Do not claim it is an official past question."
                )
            },
            {
                "role": "user",
                "content": f"Category: {user.category}. Topic: {topic}"
            }
        ])

        question_data = json.loads(answer)
        if not all(k in question_data for k in [
            "question", "options", "correct_answer", "explanation"
        ]):
            raise ValueError("Invalid question response")

    except Exception:
        app.logger.exception("Question generation failed")
        return jsonify(error="Could not generate a question. Please try again."), 503

    user.responses += 1
    db.session.commit()
    return jsonify(question=question_data, responses=user.responses)

@app.route("/api/answer", methods=["POST"])
def answer_question():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401

    data = request.get_json() or {}
    correct = str(data.get("answer", "")).upper()
    expected = str(data.get("correct_answer", "")).upper()

    if correct not in ["A", "B", "C", "D"] or expected not in ["A", "B", "C", "D"]:
        return jsonify(error="Invalid answer."), 400

    is_correct = correct == expected
    user.points += 10 if is_correct else -10
    user.answered += 1
    db.session.commit()

    return jsonify(
        correct=is_correct,
        points=user.points,
        answered=user.answered
    )

@app.route("/api/voice", methods=["POST"])
def voice():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401

    data = request.get_json() or {}
    text = (data.get("text") or "").strip()
    api_key = os.getenv("ELEVENLABS_API_KEY")
    voice_id = os.getenv("ELEVENLABS_VOICE_ID")

    if not api_key or not voice_id:
        return jsonify(error="Voice service is not configured yet."), 503
    if not text:
        return jsonify(error="No text to speak."), 400

    try:
        response = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            headers={
                "xi-api-key": api_key,
                "Content-Type": "application/json",
                "Accept": "audio/mpeg"
            },
            json={
                "text": text[:4000],
                "model_id": "eleven_multilingual_v2",
                "voice_settings": {
                    "stability": 0.45,
                    "similarity_boost": 0.8,
                    "style": 0.35,
                    "use_speaker_boost": True
                }
            },
            timeout=60
        )
        response.raise_for_status()
        audio = base64.b64encode(response.content).decode("utf-8")
        return jsonify(audio=audio, content_type="audio/mpeg")
    except Exception:
        app.logger.exception("ElevenLabs voice request failed")
        return jsonify(error="Voice generation failed."), 503

@app.route("/api/dashboard")
def dashboard():
    user = current_user()
    if not user:
        return jsonify(error="Please log in."), 401

    return jsonify(
        name=user.name,
        points=user.points,
        category=user.category,
        answered=user.answered,
        responses=user.responses,
        image_uploads=user.image_uploads
    )

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 5000)))
