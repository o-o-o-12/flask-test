from contextlib import closing
from routes.answer_mapping import answered_values, serialize_answers, validated_answers
from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session, flash
import mysql.connector
from werkzeug.security import generate_password_hash


step3 = Blueprint('step3', __name__)

from settings import db_config

SCORING = [
    {"value": -2, "label": "No"},
    {"value": 0, "label": "Not sure"},
    {"value": 1, "label": "Partly"},
    {"value": 2, "label": "Yes"}
]

SCORING_LOOKUP ={option["label"].strip().lower(): option["value"] for option in SCORING}
def database():
    rules, standard_id, _ = load_assessment()
    return rules, standard_id


@step3.route("/start")
def start():
    endpoint, parameters = initialize_assessment()
    return redirect(url_for(endpoint, **parameters))

@step3.route("/section/<int:step>", methods=["GET", "POST"])
def survey_section(step):
    rules, id_num = database()
    total_steps = len(rules)
    if not total_steps:
        return redirect(url_for("step1.selector"))

    if not 0 <= step < total_steps:
        return redirect(url_for("step3.survey_section", step=0))

    saved_answers = session.get("answers", {})

    if request.method == "POST":
        current_id = str(rules[step]["Rule_ID"])
        if current_id in request.form:
            saved_answers[current_id] = request.form[current_id]

        session["answers"] = saved_answers
        session.modified = True

        action = request.form.get("action")

        if action in ("save", "submit"):
            plain_password = request.form.get("password")
            if not plain_password:
                return redirect(url_for("step3.survey_section", step=step))
            session["password_hash"] = generate_password_hash(plain_password)

        if action == "back":
            return redirect(url_for("step3.survey_section", step=step - 1))
        elif action == "save":
            return redirect(url_for("step3.save"))
        elif action == "next":
            return redirect(url_for("step3.survey_section", step=step + 1))
        elif action == "submit":
            return redirect(url_for("step3.submit_assess"))

    desc = [rule["Description"] for rule in rules]
    reas = [reasons["Importance"] for reasons in rules]
    return render_template(
        "step3.html",
        current_step=3,
        rule=rules[step],
        step=step,
        total_steps=total_steps,
        options=SCORING,
        saved_answers=saved_answers,
        desc=desc,
        reason=reas
    )


def get_result_tier(score, max_score):
    score = int(score)
    max_score = int(max_score)

    if max_score == 0:
        return "N/A"

    percentage = (score / max_score) * 100

    if percentage >= 80:
        return "High"
    elif percentage >= 50:
        return "Medium"
    else:
        return "Low"


@step3.route("/submit")
def submit_assess():
    view = session.pop("view", None)
    if view is not None:
        result = load_save(view)
        if result is None:
            flash("This completed assessment is unavailable or does not match the current questions.")
            return redirect(url_for("step1.selector"))
        session["latest_result"] = result
        return redirect(url_for("step4.show_results"))
    
    result = store_assessment()
    if result is None:
        return redirect(url_for("step3.start"))
    session["latest_result"] = result
    session.pop("answers", None)
    return redirect(url_for("step4.show_results"))

@step3.route("/save")
def save():
    if store_assessment() is None:
        return redirect(url_for("step3.start"))
    return render_template("exit.html")


def assessment_selection():
    selected_save = (session.get("latest_save") or {}).get("save")
    if selected_save:
        return "save", selected_save
    return "standard", (session.get("latest_selection") or {}).get("selection")


def selected_assessment(cursor, kind, selection):
    if kind == "save":
        cursor.execute("SELECT Standard_ID, Answer, Complete FROM Save WHERE Save_ID = %s", (selection,))
        saved = cursor.fetchone()
        if not saved or saved["Complete"] != 0:
            return None, None
        return saved["Standard_ID"], saved
    cursor.execute("SELECT Standard_ID FROM Standards WHERE Name = %s", (selection,))
    standard = cursor.fetchone()
    if not standard:
        return None, None
    return standard["Standard_ID"], None


def load_assessment():
    kind, selection = assessment_selection()
    if not selection:
        return [], None, None
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            standard_id, saved = selected_assessment(cursor, kind, selection)
            if standard_id is None:
                return [], None, None
            cursor.execute(
                "SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r "
                "INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s",
                (standard_id,),
            )
            return cursor.fetchall(), standard_id, saved


def restore_answers(rules, saved):
    if saved is None or "answers" in session:
        return
    answers = validated_answers(rules, saved["Answer"])
    session["answers"] = answered_values(rules, answers)


def initialize_assessment():
    """Initialize the chosen assessment and return the next workflow destination."""
    rules, _, saved = load_assessment()
    if not rules:
        return "step1.selector", {}
    try:
        restore_answers(rules, saved)
    except ValueError:
        flash("This saved assessment does not match the current rules. Please choose another assessment.")
        return "step1.selector", {}
    session.setdefault("answers", {})
    return "step3.survey_section", {"step": 0}


def store_assessment():
    rules, standard_id = database()
    user_answers = session.get("answers", {})
    if not rules or not user_answers:
        return None
    answers_csv, total_score, complete = serialize_answers(rules, user_answers)
    hashed_pass = session.get("password_hash")
    if not hashed_pass:
        return None
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor()) as cursor:
            cursor.execute(
                "INSERT INTO Save (Standard_ID, Answer, Results, Complete, Password) VALUES (%s, %s,%s, %s, %s)",
                (standard_id, answers_csv, total_score, complete, hashed_pass),
            )
            connection.commit()
            save_id = cursor.lastrowid
    max_score = len(user_answers) * max(item["value"] for item in SCORING)
    session.pop("password_hash", None)
    return {
        "s_id": save_id,
        "score": total_score,
        "max_score": max_score,
        "tier": get_result_tier(total_score, max_score),
    }

def load_save(save_id):
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                "SELECT Save_ID, Standard_ID, Answer, Results, Complete FROM Save "
                "WHERE Save_ID = %s AND Complete = 1", (save_id,),
            )
            saved = cursor.fetchone()
            if saved is None:
                return None
            cursor.execute(
                "SELECT r.Rule_ID FROM Rules AS r "
                "INNER JOIN Standard_Rules AS sr USING (Rule_ID) WHERE sr.Standard_ID = %s",
                (saved["Standard_ID"],),
            )
            rules = cursor.fetchall()
    try:
        answers = validated_answers(rules, saved["Answer"])
    except ValueError:
        return None
    if not rules or "null" in answers:
        return None
    total_score = sum(int(answer) for answer in answers)
    max_score = len(rules) * max(item["value"] for item in SCORING)
    return {
        "s_id": saved["Save_ID"],
        "score": total_score,
        "max_score": max_score,
        "tier": get_result_tier(total_score, max_score),
    }
