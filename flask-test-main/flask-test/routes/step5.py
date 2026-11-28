from contextlib import closing
from routes.answer_mapping import finding_details, group_answer_rows, result_context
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
            return fetch_result_details(cursor, saved)

@step5.route("/report")
def report():
    context = load_result_context()
    if context is None:
        return redirect(url_for("step1.selector"))
    groups = group_answer_rows(context["rows"])

    return render_template(
        "step5.html",
        current_step=5,
        not_met=len(groups["not_met"]),
        partly=len(groups["partly"]),
        met=len(groups["met"]),
        unchecked=len(groups["unchecked"]),
        nmdesc=finding_details(groups["not_met"]),
        pdesc=finding_details(groups["partly"]),
        mdesc=[row[0] for row in groups["met"]],
        udesc=[row[0] for row in groups["unchecked"]],
        standard=context["standard"],
    )


def fetch_result_details(cursor, saved):
    standard_id = saved["Standard_ID"]
    cursor.execute("SELECT Name FROM Standards WHERE Standard_ID = %s", (standard_id,))
    standard = cursor.fetchone()
    if not standard:
        return None
    cursor.execute(
        "SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r "
        "INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s",
        (standard_id,),
    )
    rules = cursor.fetchall()
    cursor.execute(
        "SELECT su.Rule_ID, su.Corrections FROM Remediations AS su "
        "INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s",
        (standard_id,),
    )
    return rules, saved, cursor.fetchall(), standard["Name"]


def load_result_context():
    try:
        return result_context(session.get("latest_result"), database())
    except ValueError:
        flash("This saved assessment does not match the current rules. Please choose another assessment.")
        return None
