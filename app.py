import json
import os
from datetime import date

# Load .env (if present) before anything else reads os.environ.
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover - dotenv is optional in production
    pass

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from io import BytesIO

import database as db
from calculations import build_full_calculations, validate_balances
from pdf_sacs import generate_sacs_pdf
from pdf_tcc import generate_tcc_pdf
import canva_client

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "aw-portal-demo-dev-key")


@app.context_processor
def _inject_canva():
    """Make Canva connection status available to every template."""
    return {"canva_status": canva_client.status()}


@app.before_request
def _init():
    if not getattr(app, "_db_ready", False):
        db.init_db()
        app._db_ready = True


@app.route("/")
def index():
    # If Canva redirected the OAuth response to "/" (because the developer
    # console only allows the bare origin URL with no path), forward it to
    # the proper callback handler so we still complete the flow.
    if request.args.get("code") and request.args.get("state"):
        return redirect(url_for("canva_callback", **request.args.to_dict(flat=True)))
    clients = db.list_clients()
    return render_template("index.html", clients=clients)


@app.route("/clients/new")
def client_new():
    return render_template("client_form.html", client=None, accounts=[])


@app.route("/clients/<int:client_id>")
def client_detail(client_id):
    data = db.get_client(client_id)
    if not data:
        flash("Client not found.", "error")
        return redirect(url_for("index"))
    client = data["client"]
    client["client1_age"] = db.age_from_dob(client.get("client1_dob"))
    client["client2_age"] = db.age_from_dob(client.get("client2_dob"))
    reports = db.list_reports_for_client(client_id)
    return render_template(
        "client_detail.html",
        client=client,
        accounts=data["accounts"],
        last_report=data["last_report"],
        reports=reports,
    )


@app.route("/clients/<int:client_id>/edit")
def client_edit(client_id):
    data = db.get_client(client_id)
    if not data:
        flash("Client not found.", "error")
        return redirect(url_for("index"))
    return render_template(
        "client_form.html", client=data["client"], accounts=data["accounts"]
    )


@app.route("/clients/save", methods=["POST"])
def client_save():
    payload = request.get_json() or {}
    client_id = payload.get("id")
    if client_id:
        client_id = int(client_id)
    try:
        cid = db.save_client(payload, client_id)
        return jsonify({"ok": True, "client_id": cid})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 400


@app.route("/clients/<int:client_id>/status", methods=["POST"])
def client_status(client_id):
    """Toggle a client between active and inactive. Active clients are
    protected from deletion; mark inactive first to enable the delete CTA."""
    target = (request.form.get("status") or "").strip().lower()
    if target not in ("active", "inactive"):
        flash("Invalid status.", "error")
        return redirect(url_for("client_detail", client_id=client_id))
    db.set_client_status(client_id, target)
    flash(f"Client marked as {target}.", "success")
    return redirect(request.referrer or url_for("client_detail", client_id=client_id))


@app.route("/clients/<int:client_id>/delete", methods=["POST"])
def client_delete(client_id):
    """Permanently delete a client (and their accounts + reports). Only
    works for inactive clients — see ``set_client_status``."""
    try:
        db.delete_client(client_id)
    except db.ClientActiveError as e:
        flash(str(e), "error")
        return redirect(url_for("client_detail", client_id=client_id))
    flash("Client deleted.", "success")
    return redirect(url_for("index"))


@app.route("/clients/<int:client_id>/report")
def report_form(client_id):
    data = db.get_client(client_id)
    if not data:
        flash("Client not found.", "error")
        return redirect(url_for("index"))
    last_balances = {}
    if data["last_report"]:
        last_balances = json.loads(data["last_report"]["balances_json"])
    return render_template(
        "report_form.html",
        client=data["client"],
        accounts=data["accounts"],
        last_balances=last_balances,
        today=date.today().isoformat(),
    )


@app.route("/api/calculate", methods=["POST"])
def api_calculate():
    body = request.get_json() or {}
    client_id = int(body["client_id"])
    balances = body.get("balances", {})
    data = db.get_client(client_id)
    if not data:
        return jsonify({"error": "Client not found"}), 404
    calcs = build_full_calculations(data["client"], data["accounts"], balances)
    return jsonify(calcs)


@app.route("/clients/<int:client_id>/report/generate", methods=["POST"])
def report_generate(client_id):
    data = db.get_client(client_id)
    if not data:
        flash("Client not found.", "error")
        return redirect(url_for("index"))

    report_date = request.form.get("report_date") or date.today().isoformat()
    balances = {}
    sacs_fields = (
        "private_reserve_balance",
        "schwab_brokerage_balance",
        "schwab_cash_balance",
        "trust_value",
    )
    for key in sacs_fields:
        val = request.form.get(key, "").strip()
        if val:
            balances[key] = val
    for key, val in request.form.items():
        if key.startswith("account_") and val.strip():
            balances[key] = val.strip()

    errors = validate_balances(data["accounts"], balances)
    if errors:
        for e in errors:
            flash(e, "error")
        return redirect(url_for("report_form", client_id=client_id))

    calcs = build_full_calculations(data["client"], data["accounts"], balances)
    report_id = db.save_report(client_id, report_date, balances, calcs)
    return redirect(url_for("report_result", report_id=report_id))


@app.route("/reports/<int:report_id>")
def report_result(report_id):
    report = db.get_report(report_id)
    if not report:
        flash("Report not found.", "error")
        return redirect(url_for("index"))
    data = db.get_client(report["client_id"])
    return render_template(
        "report_result.html",
        report=report,
        client=data["client"],
        accounts=data["accounts"],
        canva_enabled=canva_client.is_connected(),
        canva_configured=canva_client.is_configured(),
    )


@app.route("/reports/<int:report_id>/download/<report_type>")
def download_pdf(report_id, report_type):
    report = db.get_report(report_id)
    if not report:
        return "Not found", 404
    data = db.get_client(report["client_id"])
    client = data["client"]
    calcs = report["calculations"]
    report_date = report["report_date"]

    if report_type == "sacs":
        pdf_bytes = generate_sacs_pdf(client, calcs["sacs"], report_date)
        filename = f"SACS_{client['display_name'].replace(' ', '_')}_{report_date}.pdf"
    elif report_type == "tcc":
        pdf_bytes = generate_tcc_pdf(client, calcs["tcc"], report_date)
        filename = f"TCC_{client['display_name'].replace(' ', '_')}_{report_date}.pdf"
    else:
        return "Invalid type", 400

    return send_file(
        BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/canva/connect")
def canva_connect():
    """Kick off the Canva OAuth flow: stash a PKCE verifier + state in the
    session, then redirect to Canva's authorize URL."""
    if not canva_client.is_configured():
        flash("Canva is not configured (set CANVA_CLIENT_ID and CANVA_CLIENT_SECRET).", "error")
        return redirect(url_for("index"))
    state, verifier = canva_client.new_pkce_pair()
    session["canva_oauth_state"] = state
    session["canva_oauth_verifier"] = verifier
    session["canva_oauth_next"] = request.args.get("next") or url_for("index")
    try:
        url = canva_client.build_authorize_url(state, verifier)
    except canva_client.CanvaError as e:
        flash(f"Canva connect failed: {e}", "error")
        return redirect(url_for("index"))
    return redirect(url)


@app.route("/canva/callback")
def canva_callback():
    """OAuth redirect target. Verifies state, exchanges the code for tokens,
    and routes back to wherever the user started from."""
    next_url = session.pop("canva_oauth_next", None) or url_for("index")
    err = request.args.get("error")
    if err:
        desc = request.args.get("error_description", "")
        msg = f"Canva authorization denied: {err}" + (f" — {desc}" if desc else "")
        flash(msg, "error")
        app.logger.warning("Canva OAuth error: %s — %s", err, desc)
        return redirect(next_url)

    state = request.args.get("state", "")
    code = request.args.get("code", "")
    expected_state = session.pop("canva_oauth_state", None)
    verifier = session.pop("canva_oauth_verifier", None)
    if not (state and code and verifier and state == expected_state):
        flash("Canva connect failed: invalid state. Please try again.", "error")
        return redirect(next_url)

    try:
        canva_client.exchange_code(code, verifier)
    except canva_client.CanvaError as e:
        flash(f"Canva connect failed: {e}", "error")
        return redirect(next_url)

    flash("Connected to Canva.", "success")
    return redirect(next_url)


@app.route("/canva/disconnect", methods=["POST"])
def canva_disconnect():
    canva_client.disconnect()
    flash("Disconnected from Canva.", "success")
    return redirect(request.referrer or url_for("index"))


@app.route("/reports/<int:report_id>/canva/<report_type>", methods=["POST"])
def export_to_canva(report_id, report_type):
    """Optional: upload the generated SACS or TCC PDF to Canva and return a
    JSON ``{ ok, edit_url }``. Hidden in the UI when not connected."""
    if not canva_client.is_connected():
        return jsonify({"ok": False, "error": "Canva is not connected"}), 400

    report = db.get_report(report_id)
    if not report:
        return jsonify({"ok": False, "error": "Report not found"}), 404
    data = db.get_client(report["client_id"])
    client = data["client"]
    calcs = report["calculations"]
    report_date = report["report_date"]
    safe_name = client["display_name"].replace(" ", "_")

    if report_type == "sacs":
        pdf_bytes = generate_sacs_pdf(client, calcs["sacs"], report_date)
        filename = f"SACS_{safe_name}_{report_date}.pdf"
        title = f"SACS — {client['display_name']} ({report_date})"
    elif report_type == "tcc":
        pdf_bytes = generate_tcc_pdf(client, calcs["tcc"], report_date)
        filename = f"TCC_{safe_name}_{report_date}.pdf"
        title = f"TCC — {client['display_name']} ({report_date})"
    else:
        return jsonify({"ok": False, "error": "Invalid report type"}), 400

    try:
        result = canva_client.export_pdf_to_canva(pdf_bytes, filename, title)
    except canva_client.CanvaError as e:
        return jsonify({"ok": False, "error": str(e)}), 502

    return jsonify({"ok": True, **result})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5050))
    app.run(host="0.0.0.0", port=port, debug=True)
