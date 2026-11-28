from contextlib import closing
from flask import Blueprint, render_template, flash, redirect, request, session, url_for
from werkzeug.security import check_password_hash


step1 = Blueprint('step1', __name__)
import mysql.connector
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password' : '111903',
    'database' : 'auditing'
}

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
    selection = (request.form.get("category_id") or "").strip()
    if action not in ALLOWED_ACTIONS:
        flash("Please choose whether to start or resume an assessment.")
        return redirect(url_for("step1.selector"))
    if not valid_selection(action, selection) and action != "view":
        print(valid_selection(action, selection))
        flash("Please choose a valid standard or incomplete saved assessment before continuing.")
        return redirect(url_for("step1.selector"))
    if action == "start":
        session.pop("latest_save", None)
        session["latest_selection"] = {"selection": selection}
    else:
        entered_password = request.form.get("password")
        if action == "resume":
            selected_save = (request.form.get("category_id2") or "").strip() 
        else: 
            selected_save = (request.form.get("category_id3") or "").strip() 
            session["view"] = selected_save
            return redirect(url_for("step3.submit_assess"))
        
        if not(verify_password(selected_save, entered_password)):
            flash("Incorrect password.")
            return redirect(url_for("step1.selector"))                
        
        session.pop("latest_selection", None)
        session["latest_save"] = {"save": selection}
    session.pop("answers", None)
    session.pop("latest_result", None)
    return redirect(url_for("second"))


def valid_selection(action, selection):
    if action == "start":
        return selection in set(fetch_standard_names())
    if action == "view":
        valid_saves = {str(row["Save_ID"]) for row in fetch_save_ids() if row["Complete"] == 1}
        return selection in valid_saves
    valid_saves = {str(row["Save_ID"]) for row in fetch_save_ids() if row["Complete"] == 0}
    return selection in valid_saves
