"""Mortgage Analysis web app.

Choose an analysis and filters, click Analyze Data: the server pulls the matching applications out
of SQLite with SQL, applies the underwriting business rules with Pandas, and returns the report
both as plain text (for Copy / Download) and as blocks the page draws as boxes and tables.
The database is built with 100 synthetic applicants on first run (python seed_data.py rebuilds it).
"""
from flask import Flask, jsonify, render_template, request

import analysis
import config
import db

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html", opts=analysis.form_options())


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    params = request.get_json(force=True) or {}
    try:
        return jsonify(analysis.run_analysis(params))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/database")
def api_database():
    with db.session() as conn:
        return jsonify(db.table_counts(conn))


db.ensure_database()

if __name__ == "__main__":
    app.run(host=config.HOST, port=config.PORT, debug=False)
