from contextlib import closing
from flask import Blueprint, render_template, flash, redirect, request, session, url_for
from werkzeug.security import check_password_hash


step1 = Blueprint('step1', __name__)
import mysql.connector
from settings import db_config

step1 = Blueprint("step1", __name__)

ALLOWED_ACTIONS = {"start", "resume", "view"}

def verify_password(save, password):
    if not save or not password:
        return False

    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            cursor.execute(
                "SELECT Password FROM Save WHERE Save_ID = %s", (save,))
            stored_pass = cursor.fetchone()
            if stored_pass and stored_pass["Password"]:
                return check_password_hash(stored_pass["Password"], password)
            return False

def fetch_standard_names():
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            cursor.execute("SELECT Name FROM Standards")
            return [row["Name"] for row in cursor.fetchall()]

def fetch_save_ids():
    with closing(mysql.connector.connect(**db_config)) as connection:
        with closing(connection.cursor(dictionary=True)) as cursor:
            cursor.execute("SELECT Save_ID, Complete FROM Save")
            return cursor.fetchall()

@step1.route("/")
def selector():
    options = [{"name": name} for name in fetch_standard_names()]
    saves = fetch_save_ids()
    if saves:
        save_ids = [row["Save_ID"] for row in saves if row["Complete"] == 0]
        complete_save_ids = [row["Save_ID"] for row in saves if row["Complete"] == 1]
    else:
        save_ids = []
        complete_save_ids = []
    return render_template("step1.html", options=options, saves=save_ids, completed=complete_save_ids, current_step=1)


@step1.route("/submit", methods=["POST"])
def submit():
    action = (request.form.get("action") or "").strip()
    fields = {"start": "category_id", "resume": "category_id2", "view": "category_id3"}
    if action not in ALLOWED_ACTIONS:
        flash("Please choose whether to start, resume, or view an assessment.")
        return redirect(url_for("step1.selector"))
    selection = (request.form.get(fields[action]) or "").strip()
    if not valid_selection(action, selection):
        flash("Please choose an available standard or saved assessment before continuing.")
        return redirect(url_for("step1.selector"))
    if action != "start" and not verify_password(selection, request.form.get("password")):
        flash("Incorrect password.")
        return redirect(url_for("step1.selector"))

    for key in ("view", "latest_save", "latest_selection", "answers", "latest_result", "password_hash"):
        session.pop(key, None)
    if action == "start":
        session["latest_selection"] = {"selection": selection}
    elif action == "resume":
        session["latest_save"] = {"save": selection}
    else:
        session["view"] = selection
        return redirect(url_for("step3.submit_assess"))
    return redirect(url_for("second"))


def valid_selection(action, selection):
    if action == "start":
        return selection in set(fetch_standard_names())
    if action == "view":
        valid_saves = {str(row["Save_ID"]) for row in fetch_save_ids() if row["Complete"] == 1}
        return selection in valid_saves
    valid_saves = {str(row["Save_ID"]) for row in fetch_save_ids() if row["Complete"] == 0}
    return selection in valid_saves
