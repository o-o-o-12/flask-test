#figure out save button + how to go to next page

from flask import Blueprint, render_template, flash, redirect, request, session, url_for

step1 = Blueprint('step1', __name__)
import mysql.connector
db_config = {
    'host': 'localhost',
    'user': 'root',
    'password' : '111903',
    'database' : 'auditing'
}

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
import mysql.connector

step1 = Blueprint("step1", __name__)

ALLOWED_ACTIONS = {"start", "resume"}


def fetch_standard_names():
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT Name FROM Standards")
    standard_names = [row["Name"] for row in cursor.fetchall()]
    cursor.close()
    connection.close()
    return standard_names           

def fetch_save_ids():
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)
    cursor.execute("SELECT Save_ID, Complete FROM Save")
    save_ids = cursor.fetchall()
    cursor.close()
    connection.close()
    return save_ids            

@step1.route("/")
def selector():
    options = [{"name": name} for name in fetch_standard_names()]
    saves = fetch_save_ids()
    if saves:
        save_ids = [row["Save_ID"] for row in saves if row["Complete"] == 0]
    else:
        save_ids = []

    #saves = [{"Save_ID": save} for save in fetch_save_ids()]
    return render_template("step1.html", options=options, saves=save_ids, current_step=1)


@step1.route("/submit", methods=["POST"])
def submit():
    clicked_button = request.form.get('action')
    if clicked_button == "start":
        print("NOT HERE TEST")

        selected_standard = (request.form.get("category_id") or "").strip()
        action = (request.form.get("action") or "").strip()
        valid_standards = set(fetch_standard_names())

        if selected_standard not in valid_standards or action not in ALLOWED_ACTIONS:
            flash("Please choose a valid standard before continuing.")
            return redirect(url_for("step1.selector"))
        session["latest_selection"] = {"selection": selected_standard}
    elif clicked_button == "resume":
        print("ITS HERE TEST")

        selected_save = (request.form.get("category_id") or "").strip()
        action = (request.form.get("action") or "").strip()
        v = fetch_save_ids()
        valid_save = []
        for i in v:
            if i["Complete"] == 0:
                valid_save.append(i["Save_ID"])
        print(valid_save)
        #if selected_save not in valid_save or action not in ALLOWED_ACTIONS:
         #   flash("Please choose a valid save before continuing.")
          #  return redirect(url_for("step1.selector"))
        
        session["latest_save"] = {"save": selected_save}

    return redirect(url_for("second"))
