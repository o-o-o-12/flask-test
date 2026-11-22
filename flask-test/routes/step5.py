from flask import Blueprint, render_template, request, jsonify, redirect, url_for, session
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
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)
    s_id = session.get("latest_result", {}).get("s_id")
    selected_standard = (session.get("latest_selection") or {}).get("selection")
    
    cursor.execute("SELECT Standard_ID From Standards WHERE Name = %s", (selected_standard,))
    
    id_num = cursor.fetchone()
    id_num = id_num["Standard_ID"]
    cursor.execute("SELECT r.Rule_ID, r.Description, r.Importance FROM Rules AS r INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s", (id_num,)) 
    rules = cursor.fetchall()
    cursor.execute("SELECT su.Rule_ID, su.Corrections FROM Remediations AS su INNER JOIN Standard_Rules AS sr USING (RULE_ID) WHERE sr.Standard_ID = %s", (id_num,)) #INNER JOIN Rules AS r USING (RULE_ID)
    remidiate = cursor.fetchall()

    if not s_id:
        return None
    cursor.execute(
        "SELECT Save_ID, Answer, Results, Complete FROM save WHERE Save_ID = %s",
        (s_id,)
    )
    save = cursor.fetchone()
    cursor.close()
    connection.close()
    return rules, save, remidiate, selected_standard

@step5.route("/report")
def report():
    RULES, SAVE, REMEDIATE, standard = database()
    result = session.get("latest_result")
    if not result:
        return redirect(url_for("survey_bp.start_survey"))

    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor()
    r_id = [rule["Rule_ID"] for rule in RULES]
    answers = SAVE["Answer"].split(",")

    not_met = 0
    partly = 0
    met = 0
    unchecked = 0
    
    nm_desc = []
    p_desc = []
    m_desc = []
    u_desc = []

    for i in answers:
        position = answers.index(i)
        match i:
            case "-2":
                not_met += 1
                if not_met >= 1:
                    nm_desc.append([RULES[position], REMEDIATE[position]["Corrections"]])
            case "0":
                partly += 1
                if partly >= 1:
                    p_desc.append([RULES[position], REMEDIATE[position]["Corrections"]])
            case "1":
                #
                partly += 1
                if partly >= 1:
                  p_desc.append([RULES[position], REMEDIATE[position]["Corrections"]]) 
            case "2":
                met += 1
                if met >= 1:
                    m_desc.append(RULES[position])
            case "null":
                unchecked +=1
                if unchecked >= 1:
                    u_desc.append(RULES[position])

    cursor.close()
    connection.close()
    return render_template(
        "step5.html", 
        current_step=5,
        not_met=not_met,
        partly=partly,
        met=met,
        unchecked=unchecked,
        nmdesc = nm_desc,
        pdesc = p_desc,
        mdesc = m_desc,
        udesc=u_desc,
        standard = standard
        )