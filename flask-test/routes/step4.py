from contextlib import closing
from routes.answer_mapping import finding_details, first_finding, group_answer_rows, result_context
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
            return fetch_result_details(cursor, saved)

@step4.route("/results")
def show_results():
    context = load_result_context()
    if context is None:
        return redirect(url_for("step1.selector"))
    groups = group_answer_rows(context["rows"])

    return render_template(
        "step4.html",
        current_step=4,
        score=context["result"]["score"],
        max_score=context["result"]["max_score"],
        r_id=[rule["Rule_ID"] for rule in context["rules"]],
        answers=[row[1] for row in context["rows"]],
        not_met=len(groups["not_met"]),
        partly=len(groups["partly"]),
        met=len(groups["met"]),
        unchecked=len(groups["unchecked"]),
        total=len(context["rows"]),
        nmdesc=first_finding(groups["not_met"]),
        pdesc=first_finding(groups["partly"]),
        udesc=first_finding(groups["unchecked"]),
    )

@step4.route("/notmet")
def notmet_results():
    context = load_result_context()
    if context is None:
        return redirect(url_for("step1.selector"))
    groups = group_answer_rows(context["rows"])

    return render_template(
        "notmet.html",
        current_step=4,
        nmdesc=finding_details(groups["not_met"]),
        standard=context["standard"],
    )

@step4.route("/partly")
def partly_results():
    context = load_result_context()
    if context is None:
        return redirect(url_for("step1.selector"))
    groups = group_answer_rows(context["rows"])

    return render_template(
        "partly.html",
        current_step=4,
        pdesc=finding_details(groups["partly"]),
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
