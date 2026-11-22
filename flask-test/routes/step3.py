from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session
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
def database():
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    selected_standard = (session.get("latest_selection") or {}).get("selection")
    selected_save = (session.get("latest_save") or {}).get("save")
    if selected_standard:
        print("NOT HERE TEST")
        cursor.execute("SELECT Standard_ID From Standards WHERE Name = %s", (selected_standard,))

        id_num = cursor.fetchone()
        id_num = id_num["Standard_ID"]

            
        cursor.execute("SELECT COUNT(*) FROM Standard_Rules WHERE Standard_Id = %s", (id_num,))
        result = cursor.fetchone()

        cursor.execute("SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s", (id_num,))
        rules = cursor.fetchall()
        cursor.close()
        connection.close()
        return rules, id_num
    elif selected_save:
        print("HERE TEST")

        cursor.execute("SELECT Standard_ID From Saves WHERE Save_ID = %s", (selected_save,))
        id_num = cursor.fetchone()
        id_num = id_num["Standard_ID"]

        cursor.execute("SELECT Answer From Saves WHERE Save_ID = %s", (selected_save,))
        answers = cursor.fetchone()
             
        cursor.execute("SELECT COUNT(*) FROM Standard_Rules WHERE Standard_Id = %s", (id_num,))
        result = cursor.fetchone()
        
        cursor.execute("SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s", (id_num,)) 
        rules = cursor.fetchall()
        cursor.close()
        connection.close()
        
        return rules, id_num


@step3.route("/start")
def start():
    global RULES;
    RULES, num = database()
    session["answers"] = {}
    return redirect(url_for("step3.survey_section", step=0))

@step3.route("/section/<int:step>", methods=["GET", "POST"])
def survey_section(step):
    global RULES;
    RULES, id_num = database()
    total_steps = len(RULES)

    if step < 0 or step >= total_steps:
        return redirect(url_for("step3.survey_section", step=0))

    saved_answers = session.get("answers", {})

    if request.method == "POST":
        current_id = str(RULES[step]["Rule_ID"])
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

    desc = [rule["Description"] for rule in RULES]
    reas = [reasons["Importance"] for reasons in RULES]
    return render_template(
        "step3.html",
        current_step=3,
        rule=RULES[step],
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

    global RULES;
    RULES, id_num = database()
    r_id = [rule["Rule_ID"] for rule in RULES]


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
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor()

    query = "INSERT INTO save (Standard_ID, Answer, Results, Complete) VALUES (%s, %s,%s, %s)"
    cursor.execute(query, (id_num, answers_csv,total_score, complete))
    connection.commit()

    save_id = cursor.lastrowid
    cursor.close()
    connection.close()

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

    global RULES;
    RULES, id_num = database()
    r_id = [rule["Rule_ID"] for rule in RULES]
    
    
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
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor()
    
    query = "INSERT INTO save (Standard_ID, Answer, Results, Complete) VALUES (%s, %s,%s, %s)"
    cursor.execute(query, (id_num, answers_csv,total_score, complete))
    connection.commit()
    
    save_id = cursor.lastrowid
    cursor.close()
    connection.close()
    return render_template(
        "exit.html"
    )