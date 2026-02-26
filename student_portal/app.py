from flask import Flask, request, jsonify, render_template, session, redirect, url_for
from flask_cors import CORS
import mysql.connector
import os
from dotenv import load_dotenv
from PyPDF2 import PdfReader
import requests
from config import DB_CONFIG

# ------------------ LOAD ENV ------------------
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "super-secret-key")
CORS(app, supports_credentials=True)

# ------------------ GROQ API KEY ------------------
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise RuntimeError("❌ GROQ_API_KEY not found")

# ------------------ GROQ HELPER ------------------
def groq_chat(messages):
    response = requests.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {GROQ_API_KEY}",
            "Content-Type": "application/json"
        },
        json={
            "model": "openai/gpt-oss-120b",
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 256
        },
        timeout=30
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"].strip()

# ------------------ DATABASE ------------------
def get_db_connection():
    return mysql.connector.connect(**DB_CONFIG)

# ------------------ HOME ------------------
@app.route("/home")
def home():
    if "student_id" not in session:
        return redirect("/login")

    return render_template("index.html", username=session.get("first_name"))

# ------------------ LOGIN ------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        student_id = request.form.get("student_id")
        password = request.form.get("password")

        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT student_id, first_name
            FROM students
            WHERE student_id = %s AND password = %s
        """, (student_id, password))

        student = cursor.fetchone()
        cursor.close()
        conn.close()

        if student:
            session["student_id"] = student["student_id"]
            session["first_name"] = student["first_name"]
            return redirect(url_for("home"))

        return "❌ Invalid Student ID or Password"

    return render_template("login.html")

# ------------------ LOGOUT -------------------
@app.route("/logout", methods=["POST"])
def logout():
    session.clear()   # 🔐 clears login + pdf + all session data
    return redirect("/login")

# ------------------ CHAT API ------------------
@app.route("/api/chat", methods=["POST"])
def chat():
    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()
    # 🔐 GET STUDENT ID FROM LOGIN SESSION
    student_id = session.get("student_id")

    if not student_id:
        return jsonify({"error": "User not logged in"}), 401

    data = request.get_json(silent=True) or {}
    user_message = data.get("message", "").strip()

    if not user_message:
        return jsonify({"error": "Message is required"}), 400

    # ---------- INTENT CLASSIFICATION ----------
    intent_prompt = (
        "Return ONLY ONE word:\n"
        "check_fee, exam_date, timetable, admission, faq, unknown\n\n"
        f"Message: {user_message}"
    )

    try:
        intent_raw = groq_chat([
            {"role": "user", "content": intent_prompt}
        ])
        intent = intent_raw.lower().split()[0]  # ✅ SAFE PARSING
    except Exception as e:
        return jsonify({"error": f"Groq API error: {str(e)}"}), 500

    reply_text = "Sorry, I could not understand your question."
    conn = cursor = None

    try:
        conn = get_db_connection()
        cursor = conn.cursor(dictionary=True)

        # ================= FEES =================
        if intent == "check_fee":
            if not student_id:
                reply_text = "Please provide your student ID to check fees."
            else:
                cursor.execute("""
                    SELECT total_fee, paid_amount, due_amount, status, due_date
                    FROM fees WHERE student_id = %s
                """, (student_id,))
                row = cursor.fetchone()

                reply_text = (
                    f"Total Fee: ₹{row['total_fee']}\n"
                    f"Paid: ₹{row['paid_amount']}\n"
                    f"Due: ₹{row['due_amount']}\n"
                    f"Status: {row['status']}\n"
                    f"Due Date: {row['due_date']}"
                    if row else "No fee details found for your account."
                )

        # ================= EXAMS =================
        elif intent == "exam_date":
            cursor.execute("""
                SELECT subject, exam_date, start_time, end_time, hall_number
                FROM exams ORDER BY exam_date ASC LIMIT 1
            """)
            row = cursor.fetchone()

            reply_text = (
                f"Next Exam:\n{row['subject']} on {row['exam_date']}\n"
                f"Time: {row['start_time']} - {row['end_time']}\n"
                f"Hall: {row['hall_number']}"
                if row else "No upcoming exams found."
            )

        # ================= TIMETABLE =================
        elif intent == "timetable":
            cursor.execute("""
                SELECT subject, day_of_week, start_time, end_time, classroom
                FROM timetable LIMIT 5
            """)
            rows = cursor.fetchall()

            reply_text = (
                "Your timetable:\n" + "\n".join(
                    f"{r['subject']} | {r['day_of_week']} "
                    f"{r['start_time']} - {r['end_time']} ({r['classroom']})"
                    for r in rows
                )
                if rows else "Timetable not available."
            )

        # ================= FAQ =================
        elif intent == "faq":
            cursor.execute("SELECT question, answer FROM faqs")
            faqs = cursor.fetchall()

            reply_text = "No relevant answer found."
            for faq in faqs:
                if any(word.lower() in faq["question"].lower() for word in user_message.split()):
                    reply_text = faq["answer"]
                    break

        # ================= ADMISSION =================
        elif intent == "admission":
            cursor.execute("""
                SELECT applicant_name, application_status
                FROM admissions ORDER BY applied_date DESC LIMIT 1
            """)
            row = cursor.fetchone()

            reply_text = (
                f"{row['applicant_name']}'s admission status is {row['application_status']}."
                if row else "No admission records found."
            )

    except Exception as e:
        return jsonify({"error": str(e)}), 500

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    # ---------- FINAL AI RESPONSE ----------
    try:
        final_reply = groq_chat([
            {"role": "system", "content": "You are a helpful student portal assistant, and also guide the student education exam tips and genral tips for student " },
            {"role": "user", "content": reply_text}
        ])
    except Exception:
        final_reply = reply_text

    return jsonify({
        "intent": intent,
        "reply": final_reply.replace("*", "")
    })

# ------------------ PDF SUMMARY ------------------
@app.route("/api/pdf-summary", methods=["POST"])
def pdf_summary():
    if "student_id" not in session:
        return jsonify({"error": "User not logged in"}), 401

    if "pdf" not in request.files:
        return jsonify({"error": "No PDF uploaded"}), 400

    pdf_file = request.files["pdf"]
    reader = PdfReader(pdf_file)

    text = ""
    for page in reader.pages:
        extracted = page.extract_text()
        if extracted:
            text += extracted + "\n"

    if not text.strip():
        return jsonify({"error": "PDF text extraction failed"}), 400

    # ✅ STORE PDF FOR CHAT
    session["pdf_text"] = text[:12000]

    summary = groq_chat([{
        "role": "user",
        "content": f"""
Summarize this document in simple student language.
No bullets, no stars.

{text[:6000]}
"""
    }])

    return jsonify({"summary": summary.replace("*", "")})

# ------------------ CHAT WITH PDF ------------------
@app.route("/api/pdf-chat", methods=["POST"])
def pdf_chat():
    if "student_id" not in session:
        return jsonify({"error": "User not logged in"}), 401

    pdf_text = session.get("pdf_text")
    if not pdf_text:
        return jsonify({"error": "Upload a PDF first"}), 400

    question = request.json.get("question", "").strip()
    if not question:
        return jsonify({"error": "Question required"}), 400

    answer = groq_chat([{
        "role": "user",
        "content": f"""
Answer ONLY from the PDF content.
If not found, say "Not found in the document".

PDF:
{pdf_text}

Question:
{question}
"""
    }])

    return jsonify({"reply": answer.replace("*", "")})

# ------------------ RUN ------------------
if __name__ == "__main__":
    app.run(debug=True, port=5000)