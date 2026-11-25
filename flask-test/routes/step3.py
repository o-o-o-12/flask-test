from contextlib import closing
from routes.answer_mapping import validated_answers
from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session, flash
import mysql.connector
import json

step3 = Blueprint('step3', __name__)

Blueprint.secret_key = "replace_with_a_secure_key"

db_config = {
    'host': 'localhost',
    'user': 'root',
    'password' : '111903',
    'database' : 'auditing'
}

SCORING = [
    {"value": -2, "label": "No"},
    {"value": 0, "label": "Not sure"},
    {"value": 1, "label": "Partly"},
    {"value": 2, "label": "Yes"}
]

SCORING_LOOKUP ={option["label"].strip().lower(): option["value"] for option in SCORING}
def database(restore_answers=False):
    selected_standard = (session.get("latest_selection") or {}).get("selection")
    selected_save = (session.get("latest_save") or {}).get("save")
    if not selected_standard and not selected_save:
        return [], None

    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            saved = None
            if selected_save:
                cursor.execute("SELECT Standard_ID, Answer, Complete FROM Save WHERE Save_ID = %s", (selected_save,))
                saved = cursor.fetchone()
                if not saved or saved["Complete"] != 0:
                    return [], None
                id_num = saved["Standard_ID"]
            else:
                cursor.execute("SELECT Standard_ID FROM Standards WHERE Name = %s", (selected_standard,))
                standard = cursor.fetchone()
                if not standard:
                    return [], None
                id_num = standard["Standard_ID"]

            cursor.execute(
                "SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r "
                "INNER JOIN Standard_Rules AS sr USING (RULE_ID) "
                "WHERE sr.Standard_ID = %s",
                (id_num,),
            )
            rules = cursor.fetchall()

    if saved and restore_answers and "answers" not in session:
        answers = validated_answers(rules, saved["Answer"])
        session["answers"] = {
            str(rule["Rule_ID"]): answer
            for rule, answer in zip(rules, answers) if answer != "null"
        }
    return rules, id_num


@step3.route("/start")
def start():
    try:
        rules, _ = database(restore_answers=True)
    except ValueError:
        flash("This saved assessment does not match the current rules. Please choose another assessment.")
        return redirect(url_for("step1.selector"))
    if not rules:
        return redirect(url_for("step1.selector"))
    session.setdefault("answers", {})
    return redirect(url_for("step3.survey_section", step=0))

@step3.route("/section/<int:step>", methods=["GET", "POST"])
def survey_section(step):
    rules, id_num = database()
    total_steps = len(rules)
    if not total_steps:
        return redirect(url_for("step1.selector"))

    if step < 0 or step >= total_steps:
        return redirect(url_for("step3.survey_section", step=0))

    saved_answers = session.get("answers", {})

    if request.method == "POST":
        current_id = str(rules[step]["Rule_ID"])
        if current_id in request.form:
            saved_answers[current_id] = request.form[current_id]

        session["answers"] = saved_answers
        session.modified = True

        action = request.form.get("action")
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

    rules, id_num = database()
    r_id = [rule["Rule_ID"] for rule in rules]


    user_answer = session.get("answers", {})
    if not user_answer:
        return redirect(url_for("step3.start"))

    converted_values = []

    csv_parts = []
    complete = 0

    for ids in r_id:
        ans = user_answer.get(str(ids))
        if ans is None or str(ans).strip() == "":
            csv_parts.append("null")
        else:
            val = int(ans)
            converted_values.append(val)
            csv_parts.append(str(val))
            complete += 1

    if complete != len(r_id):
        complete = 0
    else:
        complete = 1

    answers_csv = ",".join(csv_parts)
    total_score = sum(converted_values)

    max_score = len(user_answer) * max(item["value"] for item in SCORING)
    tier = get_result_tier(total_score, max_score)
    #max_score = len(user_answer) * max(SCORING_LOOKUP.values())
    #tier = get_result_tier(total_score, max_score)
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor()) as cursor:

            query = "INSERT INTO Save (Standard_ID, Answer, Results, Complete) VALUES (%s, %s,%s, %s)"
            cursor.execute(query, (id_num, answers_csv,total_score, complete))
            connection.commit()

            save_id = cursor.lastrowid

    session["latest_result"] = {
    "s_id": save_id,
    "score": total_score,
    "max_score": max_score,
    "tier": tier,
    }
    session.pop("answers", None)
    return redirect(url_for("step4.show_results"))

@step3.route("/save")
def save():

    rules, id_num = database()
    r_id = [rule["Rule_ID"] for rule in rules]


    user_answer = session.get("answers", {})
    if not user_answer:
        return redirect(url_for("step3.start"))

    converted_values = []

    csv_parts = []
    complete = 0

    for ids in r_id:
        ans = user_answer.get(str(ids))
        if ans is None or str(ans).strip() == "":
            csv_parts.append("null")
        else:
            val = int(ans)
            converted_values.append(val)
            csv_parts.append(str(val))
            complete +=1

    if complete != len(r_id):
        complete = 0
    else:
        complete = 1
    answers_csv = ",".join(csv_parts)
    total_score = sum(converted_values)

    #max_score = len(user_answer) * max(item["value"] for item in SCORING)
    #tier = get_result_tier(total_score, max_score)
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor()) as cursor:

            query = "INSERT INTO Save (Standard_ID, Answer, Results, Complete) VALUES (%s, %s,%s, %s)"
            cursor.execute(query, (id_num, answers_csv,total_score, complete))
            connection.commit()

            save_id = cursor.lastrowid
    return render_template(
        "exit.html"
    )
