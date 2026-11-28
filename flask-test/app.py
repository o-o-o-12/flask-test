from flask import Flask, Blueprint, render_template, session
from routes.step1 import step1
from routes.step2 import step2
from routes.step3 import step3
from routes.step4 import step4
from routes.step5 import step5
from settings import SECRET_KEY

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

app.register_blueprint(step1)
app.register_blueprint(step2)
app.register_blueprint(step3)
app.register_blueprint(step4)
app.register_blueprint(step5)

@app.route("/")
def start():
    step1.selector()
    return

@app.route("/scan")
def second():
    return render_template("step2.html", current_step=2)

@app.route("/start")
def third():
    step3.load()
    return

@app.route("/results")
def fourth():
    step4.show_results()
    return

@app.route("/report")
def fifth():
    step5.report()
    return


if __name__ == "__main__":
    app.run()
