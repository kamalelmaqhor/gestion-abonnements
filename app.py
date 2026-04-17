from flask import Flask, render_template, request, redirect, session, url_for
import sqlite3
import calendar
from datetime import datetime
import os
from twilio.rest import Client
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__, template_folder=".")
app.secret_key = os.getenv("FLASK_SECRET_KEY", "secret_key")

SITE_PASSWORD = os.getenv("SITE_PASSWORD", "123456789")

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM")
NOTIFICATION_WHATSAPP_TO = os.getenv("NOTIFICATION_WHATSAPP_TO")

RESPONSABLE_NAME = "EL MAQHOR KAMAL"

SUBSCRIPTION_TYPES = [
    "Internet Bureau",
    "Internet Domicile",
    "Téléphonie Mobile",
    "Internet Mobile",
    "Logiciel",
    "Cloud / Stockage",
    "Sécurité / Antivirus",
    "Autre"
]

client = None
if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)


def get_connection():
    conn = sqlite3.connect("abonnements.db")
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS abonnements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            type TEXT NOT NULL,
            montant REAL NOT NULL,
            jour_echeance INTEGER NOT NULL,
            notified INTEGER DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()


init_db()


def is_logged():
    return session.get("logged_in") is True


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        password = request.form.get("password", "")
        if password == SITE_PASSWORD:
            session["logged_in"] = True
            return redirect(url_for("tableau"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def send_whatsapp(message: str):
    if client is None:
        print("Twilio client is not configured.")
        return

    try:
        client.messages.create(
            body=message,
            from_=TWILIO_WHATSAPP_FROM,
            to=NOTIFICATION_WHATSAPP_TO
        )
        print("WhatsApp message sent successfully.")
    except Exception as e:
        print("WhatsApp Error:", e)


def get_status_from_due_day(due_day: int):
    today = datetime.now().day
    diff = due_day - today

    if diff == 0:
        return "Échéance aujourd'hui"
    elif diff == 1:
        return "Échéance demain"
    elif diff in [2, 3]:
        return f"Échéance dans {diff} jours"
    elif diff in [4, 5, 6, 7]:
        return f"Échéance dans {diff} jours"
    elif diff < 0:
        return "Échéance dépassée"
    else:
        return "En attente"


def get_all_abonnements():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM abonnements ORDER BY jour_echeance ASC, id ASC")
    rows = cursor.fetchall()
    conn.close()

    abonnements = []
    for row in rows:
        due_day = int(row["jour_echeance"])
        abonnements.append({
            "id": row["id"],
            "nom": row["nom"],
            "type": row["type"],
            "montant": float(row["montant"]),
            "jour_echeance": due_day,
            "date": f"{due_day:02d} de chaque mois",
            "statut": get_status_from_due_day(due_day),
            "notified": int(row["notified"] or 0)
        })

    return abonnements


def check_and_send_notifications():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM abonnements")
    data = cursor.fetchall()

    today = datetime.now().day

    for ab in data:
        ab_id = ab["id"]
        name = ab["nom"]
        sub_type = ab["type"]
        amount = ab["montant"]
        due_day = int(ab["jour_echeance"])
        notified = int(ab["notified"] or 0)

        days_left = due_day - today

        if days_left in [3, 4] and notified == 0:
            message = f"""Payment Reminder

Subscription: {name}
Type: {sub_type}
Amount: {amount} DH
Due date: {due_day:02d} of this month

Remaining time: {days_left} day(s)

Please proceed with the payment on time.
"""
            send_whatsapp(message)

            cursor.execute(
                "UPDATE abonnements SET notified = 1 WHERE id = ?",
                (ab_id,)
            )
            conn.commit()

    conn.close()


def build_stats(abonnements):
    today = datetime.now().day

    stats = {
        "alertes_7": 0,
        "alertes_3": 0,
        "alertes_jour_j": 0,
        "payes": 0,
        "actifs": len(abonnements),
        "total_mensuel": 0,
        "total_annuel": 0,
    }

    for ab in abonnements:
        due_day = int(ab["jour_echeance"])
        amount = float(ab["montant"])
        diff = due_day - today

        stats["total_mensuel"] += amount

        if diff == 0:
            stats["alertes_jour_j"] += 1
        elif diff in [1, 2, 3]:
            stats["alertes_3"] += 1
        elif diff in [4, 5, 6, 7]:
            stats["alertes_7"] += 1

    stats["total_annuel"] = stats["total_mensuel"] * 12
    return stats


def build_factures(abonnements):
    current_month = datetime.now().month
    current_year = datetime.now().year
    today = datetime.now().day

    factures = []

    for ab in abonnements:
        due_day = int(ab["jour_echeance"])
        etat = "En attente"

        if due_day < today:
            etat = "Échue"
        elif due_day == today:
            etat = "À payer aujourd’hui"

        factures.append({
            "reference": f"FAC-{ab['id']:04d}",
            "abonnement": ab["nom"],
            "type": ab["type"],
            "montant": ab["montant"],
            "date_echeance": f"{due_day:02d}/{current_month:02d}/{current_year}",
            "etat": etat
        })

    return factures


def build_calendrier(abonnements, year_value=None):
    if year_value is None:
        year_value = datetime.now().year

    months_fr = {
        1: "Janvier", 2: "Février", 3: "Mars", 4: "Avril",
        5: "Mai", 6: "Juin", 7: "Juillet", 8: "Août",
        9: "Septembre", 10: "Octobre", 11: "Novembre", 12: "Décembre"
    }

    cal = calendar.Calendar(firstweekday=0)
    months_data = []

    for month in range(1, 13):
        weeks = cal.monthdayscalendar(year_value, month)
        weeks_details = []

        for week in weeks:
            days = []
            for day in week:
                if day == 0:
                    days.append({"jour": 0, "abonnements": []})
                else:
                    due_items = []
                    for ab in abonnements:
                        if int(ab["jour_echeance"]) == day:
                            due_items.append({
                                "nom": ab["nom"],
                                "type": ab["type"],
                                "montant": ab["montant"]
                            })

                    days.append({
                        "jour": day,
                        "abonnements": due_items
                    })
            weeks_details.append(days)

        months_data.append({
            "nom": months_fr[month],
            "semaines": weeks_details
        })

    return {
        "annee": year_value,
        "jours_header": ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"],
        "mois_data": months_data
    }


@app.route("/")
def home():
    if not is_logged():
        return redirect(url_for("login"))
    return redirect(url_for("tableau"))


@app.route("/tableau")
def tableau():
    if not is_logged():
        return redirect(url_for("login"))

    abonnements = get_all_abonnements()
    stats = build_stats(abonnements)

    return render_template(
        "index.html",
        abonnements=abonnements,
        stats=stats,
        responsable_nom=RESPONSABLE_NAME,
        active_page="tableau"
    )


@app.route("/abonnements", methods=["GET", "POST"])
def abonnements():
    if not is_logged():
        return redirect(url_for("login"))

    conn = get_connection()
    cursor = conn.cursor()

    if request.method == "POST":
        nom = request.form.get("nom", "").strip()
        sub_type = request.form.get("type", "").strip()
        montant = request.form.get("montant", "").strip()
        jour = request.form.get("jour_echeance", "").strip()

        if nom and sub_type and montant and jour:
            cursor.execute("""
                INSERT INTO abonnements (nom, type, montant, jour_echeance, notified)
                VALUES (?, ?, ?, ?, 0)
            """, (nom, sub_type, float(montant), int(jour)))
            conn.commit()

        conn.close()
        return redirect(url_for("abonnements"))

    conn.close()

    check_and_send_notifications()
    data = get_all_abonnements()

    return render_template(
        "abonnements.html",
        abonnements=data,
        subscription_types=SUBSCRIPTION_TYPES,
        responsable_nom=RESPONSABLE_NAME,
        active_page="abonnements"
    )


@app.route("/delete/<int:abonnement_id>")
def delete_abonnement(abonnement_id):
    if not is_logged():
        return redirect(url_for("login"))

    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM abonnements WHERE id = ?", (abonnement_id,))
    conn.commit()
    conn.close()

    return redirect(url_for("abonnements"))


@app.route("/factures")
def factures():
    if not is_logged():
        return redirect(url_for("login"))

    abonnements = get_all_abonnements()
    factures_data = build_factures(abonnements)

    return render_template(
        "factures.html",
        factures=factures_data,
        responsable_nom=RESPONSABLE_NAME,
        active_page="factures"
    )


@app.route("/historique")
def historique():
    if not is_logged():
        return redirect(url_for("login"))

    return render_template(
        "historique.html",
        responsable_nom=RESPONSABLE_NAME,
        active_page="historique"
    )


@app.route("/notifications")
def notifications():
    if not is_logged():
        return redirect(url_for("login"))

    return render_template(
        "notifications.html",
        responsable_nom=RESPONSABLE_NAME,
        active_page="notifications"
    )


@app.route("/calendrier")
def calendrier():
    if not is_logged():
        return redirect(url_for("login"))

    abonnements = get_all_abonnements()
    year_value = request.args.get("annee", default=datetime.now().year, type=int)
    calendrier_data = build_calendrier(abonnements, year_value)

    return render_template(
        "calendrier.html",
        calendrier=calendrier_data,
        responsable_nom=RESPONSABLE_NAME,
        active_page="calendrier",
        prev_year=year_value - 1,
        next_year=year_value + 1
    )


if __name__ == "__main__":
    app.run(debug=True)
