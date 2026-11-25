from contextlib import closing
from routes.answer_mapping import answer_rows
from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session, flash
import mysql.connector
import json

step4 = Blueprint('step4', __name__)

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

def database():
    s_id = session.get("latest_result", {}).get("s_id")
    if not s_id:
        return None
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                "SELECT Save_ID, Standard_ID, Answer, Results, Complete FROM Save WHERE Save_ID = %s",
                (s_id,),
            )
            saved = cursor.fetchone()
            if not saved:
                return None
            id_num = saved["Standard_ID"]
            cursor.execute("SELECT Name FROM Standards WHERE Standard_ID = %s", (id_num,))
            standard = cursor.fetchone()
            if not standard:
                return None
            cursor.execute(
                "SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r "
                "INNER JOIN Standard_Rules AS sr USING (RULE_ID) "
                "WHERE sr.Standard_ID = %s",
                (id_num,),
            )
            rules = cursor.fetchall()
            cursor.execute(
                "SELECT su.Rule_ID, su.Corrections FROM Remediations AS su "
                "INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s",
                (id_num,),
            )
            remediations = cursor.fetchall()
    return rules, saved, remediations, standard["Name"]

@step4.route("/results")
def show_results():
    result = session.get("latest_result")
    if not result:
        return redirect(url_for("step1.selector"))
    data = database()
    if not data:
        return redirect(url_for("step1.selector"))
    rules, saved, remediations, standard = data
    try:
        rows = answer_rows(rules, saved["Answer"], remediations)
    except ValueError:
        flash("This saved assessment does not match the current rules. Please choose another assessment.")
        return redirect(url_for("step1.selector"))

    not_met = [row for row in rows if row[1] == "-2"]
    partly = [row for row in rows if row[1] in {"0", "1"}]
    met = [row for row in rows if row[1] == "2"]
    unchecked = [row for row in rows if row[1] == "null"]
    return render_template(
        "step4.html",
        current_step=4,
        score=result["score"],
        max_score=result["max_score"],
        r_id=[rule["Rule_ID"] for rule in rules],
        answers=[row[1] for row in rows],
        not_met=len(not_met),
        partly=len(partly),
        met=len(met),
        unchecked=len(unchecked),
        total=len(rows),
        nmdesc=[not_met[0][0], not_met[0][2]] if not_met else [],
        pdesc=[partly[0][0], partly[0][2]] if partly else [],
        udesc=[unchecked[0][0], unchecked[0][2]] if unchecked else [],
    )

@step4.route("/notmet")
def notmet_results():
    result = session.get("latest_result")
    if not result:
        return redirect(url_for("step1.selector"))
    data = database()
    if not data:
        return redirect(url_for("step1.selector"))
    rules, saved, remediations, standard = data
    try:
        rows = answer_rows(rules, saved["Answer"], remediations)
    except ValueError:
        flash("This saved assessment does not match the current rules. Please choose another assessment.")
        return redirect(url_for("step1.selector"))

    findings = [[rule, correction] for rule, answer, correction in rows if answer == "-2"]
    return render_template(
        "notmet.html",
        current_step=4,
        nmdesc=findings,
        standard=standard,
    )

@step4.route("/partly")
def partly_results():
    result = session.get("latest_result")
    if not result:
        return redirect(url_for("step1.selector"))
    data = database()
    if not data:
        return redirect(url_for("step1.selector"))
    rules, saved, remediations, standard = data
    try:
        rows = answer_rows(rules, saved["Answer"], remediations)
    except ValueError:
        flash("This saved assessment does not match the current rules. Please choose another assessment.")
        return redirect(url_for("step1.selector"))

    findings = [[rule, correction] for rule, answer, correction in rows if answer in {"0", "1"}]
    return render_template(
        "partly.html",
        current_step=4,
        pdesc=findings,
        standard=standard,
    )
