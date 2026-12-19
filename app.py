
import os
import sqlite3

from dotenv import load_dotenv
from flask import (
    Flask,
    render_template,
    request,
    redirect,
    url_for,
    session
)
from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


# =====================================================
# CONFIGURATION
# =====================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Load local admin.env (only for local development).
# Render environment variables take priority.
ENV_FILE = os.path.join(BASE_DIR, "admin.env")
load_dotenv(ENV_FILE, override=False)

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
FLASK_SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "")

# Check which settings are missing.
missing_settings = []

if not ADMIN_USERNAME:
    missing_settings.append("ADMIN_USERNAME")

if not ADMIN_PASSWORD:
    missing_settings.append("ADMIN_PASSWORD")

if not FLASK_SECRET_KEY:
    missing_settings.append("FLASK_SECRET_KEY")

if missing_settings:
    raise RuntimeError(
        "Missing environment variables: "
        + ", ".join(missing_settings)
        + ". Add them in Render Dashboard > "
          "Your Web Service > Environment."
    )

# Hash admin password.
ADMIN_PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)

app = Flask(__name__)
app.secret_key = FLASK_SECRET_KEY

# Database location.
DATABASE = os.path.join(BASE_DIR, "donors.db")


# =====================================================
# DATABASE CONNECTION
# =====================================================

def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


# =====================================================
# CREATE DATABASE TABLES
# =====================================================

def create_table():

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS donors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            age INTEGER,
            blood_group TEXT,
            city TEXT,
            phone TEXT
        )
    """)

    cursor.execute("PRAGMA table_info(donors)")
    columns = [column[1] for column in cursor.fetchall()]

    if "availability" not in columns:
        cursor.execute("""
            ALTER TABLE donors
            ADD COLUMN availability TEXT DEFAULT 'Available'
        """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS blood_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT NOT NULL,
            blood_group TEXT NOT NULL,
            city TEXT NOT NULL,
            contact_number TEXT NOT NULL,
            units INTEGER NOT NULL,
            hospital TEXT,
            message TEXT,
            status TEXT DEFAULT 'Pending',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("PRAGMA table_info(blood_requests)")
    request_columns = [
        column[1] for column in cursor.fetchall()
    ]

    if "share_contact" not in request_columns:
        cursor.execute("""
            ALTER TABLE blood_requests
            ADD COLUMN share_contact INTEGER DEFAULT 0
        """)

    conn.commit()
    conn.close()

    print("Database initialized successfully!")


# =====================================================
# REMOVE DUPLICATES
# =====================================================

def remove_duplicates():

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        DELETE FROM donors
        WHERE id NOT IN (
            SELECT MIN(id)
            FROM donors
            GROUP BY name, phone
        )
    """)

    conn.commit()
    conn.close()

    print("Duplicate records removed!")


# =====================================================
# HOME PAGE
# =====================================================

@app.route("/")
def home():
    return render_template("index.html")


# =====================================================
# DONOR REGISTRATION
# =====================================================

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        age = request.form.get("age", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        city = request.form.get("city", "").strip()
        phone = request.form.get("phone", "").strip()

        if not all([name, age, blood_group, city, phone]):
            return "Please fill in all required fields."

        try:
            age_number = int(age)
        except ValueError:
            return "Please enter a valid age."

        if age_number < 18 or age_number > 65:
            return "Donor age must be between 18 and 65."

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT id FROM donors
            WHERE name = ? AND phone = ?
        """, (name, phone))

        existing_donor = cursor.fetchone()

        if existing_donor:
            conn.close()
            return "Donor already registered!"

        cursor.execute("""
            INSERT INTO donors
            (name, age, blood_group, city, phone, availability)
            VALUES (?, ?, ?, ?, ?, 'Available')
        """, (name, age_number, blood_group, city, phone))

        conn.commit()
        conn.close()

        return """
            <h2>Donor registered successfully!</h2>
            <a href="/">Go to Home Page</a>
        """

    return render_template("register.html")


# =====================================================
# SEARCH DONORS
# =====================================================

@app.route("/search", methods=["GET", "POST"])
def search():

    donors = []

    if request.method == "POST":

        blood_group = request.form.get("blood_group", "")
        city = request.form.get("city", "").strip()

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            SELECT name, age, blood_group, city
            FROM donors
            WHERE blood_group = ?
            AND city LIKE ?
            AND availability = 'Available'
        """, (blood_group, "%" + city + "%"))

        donors = cursor.fetchall()

        conn.close()

    return render_template("search.html", donors=donors)


# =====================================================
# ADMIN LOGIN
# =====================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():

    if request.method == "POST":

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if (
            username == ADMIN_USERNAME
            and check_password_hash(ADMIN_PASSWORD_HASH, password)
        ):

            session.clear()
            session["admin"] = True

            return redirect(url_for("admin_dashboard"))

        return render_template(
            "admin_login.html",
            error="Invalid username or password!"
        )

    return render_template("admin_login.html")


# =====================================================
# ADMIN DASHBOARD
# =====================================================

@app.route("/admin/dashboard")
def admin_dashboard():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    search = request.args.get("search", "").strip()
    blood_group = request.args.get("blood_group", "").strip()
    city = request.args.get("city", "").strip()

    page = request.args.get("page", 1, type=int)
    per_page = 5

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM donors")
    total_donors = cursor.fetchone()[0]

    cursor.execute("""
        SELECT blood_group, COUNT(*)
        FROM donors
        GROUP BY blood_group
    """)
    blood_stats = cursor.fetchall()

    cursor.execute("""
        SELECT city, COUNT(*)
        FROM donors
        GROUP BY city
    """)
    city_stats = cursor.fetchall()

    query = """
        SELECT id, name, age, blood_group, city, availability
        FROM donors
        WHERE name LIKE ?
    """

    values = ["%" + search + "%"]

    if blood_group:
        query += " AND blood_group = ?"
        values.append(blood_group)

    if city:
        query += " AND city = ?"
        values.append(city)

    query += " ORDER BY id DESC"

    cursor.execute(
        "SELECT COUNT(*) FROM (" + query + ")",
        values
    )

    total_filtered = cursor.fetchone()[0]

    total_pages = (
        (total_filtered + per_page - 1) // per_page
    )

    if total_pages == 0:
        page = 1
    else:
        page = max(1, min(page, total_pages))

    offset = (page - 1) * per_page

    cursor.execute(
        query + " LIMIT ? OFFSET ?",
        values + [per_page, offset]
    )

    donors = cursor.fetchall()

    cursor.execute("""
        SELECT DISTINCT blood_group
        FROM donors
        ORDER BY blood_group
    """)

    blood_groups = [
        row[0] for row in cursor.fetchall()
    ]

    cursor.execute("""
        SELECT DISTINCT city
        FROM donors
        ORDER BY city
    """)

    cities = [
        row[0] for row in cursor.fetchall()
    ]

    conn.close()

    return render_template(
        "admin_dashboard.html",
        total_pages=total_pages,
        current_page=page,
        total_filtered=total_filtered,
        total_donors=total_donors,
        blood_stats=blood_stats,
        city_stats=city_stats,
        donors=donors,
        blood_groups=blood_groups,
        cities=cities,
        search=search,
        selected_blood_group=blood_group,
        selected_city=city
    )


# =====================================================
# ADMIN LOGOUT
# =====================================================

@app.route("/admin/logout")
def admin_logout():

    session.clear()

    return redirect(url_for("admin_login"))


# =====================================================
# DELETE DONOR
# =====================================================

@app.route("/admin/delete/<int:donor_id>", methods=["POST"])
def delete_donor(donor_id):

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute(
        "DELETE FROM donors WHERE id = ?",
        (donor_id,)
    )

    conn.commit()
    conn.close()

    return redirect(url_for("admin_dashboard"))


# =====================================================
# EDIT DONOR
# =====================================================

@app.route("/admin/edit/<int:donor_id>", methods=["GET", "POST"])
def edit_donor(donor_id):

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == "POST":

        name = request.form["name"]
        age = request.form["age"]
        blood_group = request.form["blood_group"]
        city = request.form["city"]
        phone = request.form["phone"]

        cursor.execute("""
            UPDATE donors
            SET name = ?, age = ?, blood_group = ?,
                city = ?, phone = ?
            WHERE id = ?
        """, (name, age, blood_group, city, phone, donor_id))

        conn.commit()
        conn.close()

        return redirect(url_for("admin_dashboard"))

    cursor.execute(
        "SELECT * FROM donors WHERE id = ?",
        (donor_id,)
    )

    donor = cursor.fetchone()

    conn.close()

    if donor is None:
        return "Donor not found", 404

    return render_template("edit_donor.html", donor=donor)


# =====================================================
# TOGGLE DONOR AVAILABILITY
# =====================================================

@app.route("/admin/toggle_availability/<int:donor_id>", methods=["POST"])
def toggle_availability(donor_id):

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT availability FROM donors WHERE id = ?",
        (donor_id,)
    )

    donor = cursor.fetchone()

    if donor:

        new_status = (
            "Unavailable"
            if donor["availability"] == "Available"
            else "Available"
        )

        cursor.execute("""
            UPDATE donors
            SET availability = ?
            WHERE id = ?
        """, (new_status, donor_id))

        conn.commit()

    conn.close()

    return redirect(url_for("admin_dashboard"))


# =====================================================
# REQUEST BLOOD
# =====================================================

@app.route("/request-blood", methods=["GET", "POST"])
def request_blood():

    if request.method == "POST":

        patient_name = request.form.get("patient_name", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        city = request.form.get("city", "").strip()
        contact_number = request.form.get("contact_number", "").strip()
        units = request.form.get("units", "").strip()
        hospital = request.form.get("hospital", "").strip()
        message = request.form.get("message", "").strip()

        share_contact = (
            1 if request.form.get("share_contact") == "yes" else 0
        )

        if not all([
            patient_name, blood_group, city,
            contact_number, units
        ]):
            return "Please fill in all required fields."

        if not share_contact:
            return "You must agree to share your contact number."

        try:
            units_number = int(units)

            if units_number < 1:
                return "Units must be at least 1."

        except ValueError:
            return "Please enter a valid number of units."

        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("""
            INSERT INTO blood_requests
            (patient_name, blood_group, city,
             contact_number, units, hospital, message,
             share_contact)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            patient_name,
            blood_group,
            city,
            contact_number,
            units_number,
            hospital,
            message,
            share_contact
        ))

        conn.commit()
        conn.close()

        return """
            <h2>Blood request submitted successfully!</h2>
            <p>Your request has been saved.</p>
            <a href="/">Go to Home Page</a>
        """

    return render_template("request_blood.html")


# =====================================================
# PUBLIC BLOOD REQUESTS
# =====================================================

@app.route("/blood-requests")
def public_blood_requests():

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, patient_name, blood_group, city,
               units, hospital, message, status
        FROM blood_requests
        WHERE status = 'Verified'
        ORDER BY id DESC
    """)

    requests_list = cursor.fetchall()

    conn.close()

    return render_template(
        "blood_requests.html",
        requests=requests_list
    )


# =====================================================
# CONTACT REQUESTER
# =====================================================

@app.route("/contact-requester/<int:request_id>")
def contact_requester(request_id):

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT patient_name, contact_number,
               share_contact, status
        FROM blood_requests
        WHERE id = ?
    """, (request_id,))

    blood_request = cursor.fetchone()

    conn.close()

    if blood_request is None:
        return "Blood request not found.", 404

    patient_name = blood_request["patient_name"]
    phone = blood_request["contact_number"]
    permission = blood_request["share_contact"]
    status = blood_request["status"]

    if status in ("Completed", "Rejected"):
        return "This blood request is no longer active."

    if status != "Verified":
        return "This blood request has not been verified yet."

    if permission != 1:
        return "The requester has not permitted phone number sharing."

    return render_template(
        "contact_requester.html",
        patient_name=patient_name,
        phone=phone
    )


# =====================================================
# ADMIN BLOOD REQUESTS
# =====================================================

@app.route("/admin/requests")
def admin_requests():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, patient_name, blood_group, city,
               contact_number, units, hospital,
               message, status
        FROM blood_requests
        ORDER BY id DESC
    """)

    requests_list = cursor.fetchall()

    conn.close()

    return render_template(
        "admin_requests.html",
        requests=requests_list
    )


# =====================================================
# UPDATE BLOOD REQUEST STATUS
# =====================================================

@app.route(
    "/admin/update-request/<int:request_id>",
    methods=["POST"]
)
def update_request_status(request_id):

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    new_status = request.form.get("status")

    allowed_statuses = [
        "Verified",
        "Completed",
        "Rejected"
    ]

    if new_status not in allowed_statuses:
        return "Invalid request status.", 400

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE blood_requests
        SET status = ?
        WHERE id = ?
    """, (new_status, request_id))

    if new_status == "Verified":

        cursor.execute("""
            SELECT blood_group, city
            FROM blood_requests
            WHERE id = ?
        """, (request_id,))

        blood_request = cursor.fetchone()

        if blood_request:

            required_group = blood_request["blood_group"]
            required_city = blood_request["city"]

            cursor.execute("""
                SELECT name, phone, blood_group, city
                FROM donors
                WHERE blood_group = ?
                  AND LOWER(TRIM(city)) = LOWER(TRIM(?))
                  AND availability = 'Available'
            """, (required_group, required_city))

            matching_donors = cursor.fetchall()

            print("Matching donors:", matching_donors)

    conn.commit()
    conn.close()

    return redirect(url_for("admin_requests"))


# =====================================================
# INITIALIZE DATABASE
# =====================================================

create_table()


# =====================================================
# LOCAL DEVELOPMENT
# =====================================================

if __name__ == "__main__":

    print("Blood Donor Finder started successfully!")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
