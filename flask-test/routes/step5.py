from contextlib import closing
from routes.answer_mapping import answer_rows
from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session, flash
import mysql.connector
import json

step5 = Blueprint('step5', __name__)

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

@step5.route("/report")
def report():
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

    not_met = [[rule, correction] for rule, answer, correction in rows if answer == "-2"]
    partly = [[rule, correction] for rule, answer, correction in rows if answer in {"0", "1"}]
    met = [rule for rule, answer, _ in rows if answer == "2"]
    unchecked = [rule for rule, answer, _ in rows if answer == "null"]
    return render_template(
        "step5.html",
        current_step=5,
        not_met=len(not_met),
        partly=len(partly),
        met=len(met),
        unchecked=len(unchecked),
        nmdesc=not_met,
        pdesc=partly,
        mdesc=met,
        udesc=unchecked,
        standard=standard,
    )
