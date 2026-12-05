import os
from uuid import uuid4

try:
    from dotenv import load_dotenv  # pyright: ignore[reportMissingImports]
except ImportError:
    def load_dotenv():
        return False

load_dotenv()

from flask import (  # pyright: ignore[reportMissingImports]
    Flask,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_wtf.csrf import CSRFProtect  # pyright: ignore[reportMissingImports]
from flask_login import (  # pyright: ignore[reportMissingImports]
    LoginManager,
    login_user,
    logout_user,
    login_required,
    current_user,
)

from config import Config
from extensions import db
from models import Shipment, AdminUser, ShipmentStatusHistory


app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)

csrf = CSRFProtect(app)

# Configure administrator authentication
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "admin_login"
login_manager.login_message = "Please log in to access the admin dashboard."


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(AdminUser, int(user_id))


def make_tracking_id():
    """Create a readable, unique shipment tracking reference."""
    return f"SH-{uuid4().hex[:10].upper()}"


# Allowed shipment statuses
SHIPMENT_STATUSES = [
    "Booked",
    "Picked Up",
    "In Transit",
    "Arrived at Sorting Facility",
    "Out for Delivery",
    "Delivered",
    "Delivery Failed",
]


# CUSTOMER ROUTES

@app.route("/")
def home():
    recent_shipments = (
        Shipment.query
        .order_by(Shipment.created_at.desc())
        .limit(3)
        .all()
    )
    return render_template("index.html", recent_shipments=recent_shipments)


@app.route("/shipments/new", methods=["GET", "POST"])
def register_shipment():
    if request.method == "POST":
        sender_name = request.form.get("sender_name", "").strip()
        recipient_name = request.form.get("recipient_name", "").strip()
        origin = request.form.get("origin", "").strip()
        destination = request.form.get("destination", "").strip()
        recipient_email = request.form.get("recipient_email", "").strip()

        required_values = [
            sender_name,
            recipient_name,
            origin,
            destination,
        ]

        if not all(required_values):
            flash("Please complete all required fields.", "error")
            return render_template("register_shipment.html")

        if any(len(value) > 120 for value in required_values):
            flash("Please keep names and locations under 120 characters.", "error")
            return render_template("register_shipment.html")

        shipment = Shipment(
            tracking_id=make_tracking_id(),
            sender_name=sender_name,
            recipient_name=recipient_name,
            recipient_email=recipient_email or None,
            origin=origin,
            destination=destination,
            status="Booked",
        )

        db.session.add(shipment)
        db.session.commit()

        return render_template(
            "shipment_created.html",
            shipment=shipment,
        )

    return render_template("register_shipment.html")


@app.route("/track", methods=["GET", "POST"])
def track_shipment():
    if request.method == "POST":
        tracking_id = request.form.get(
            "tracking_id", ""
        ).strip().upper()

        if not tracking_id:
            flash("Enter a tracking reference to continue.", "error")
            return render_template("track_shipment.html")

        return redirect(
            url_for("shipment_details", tracking_id=tracking_id)
        )

    return render_template("track_shipment.html")


@app.route("/track/<tracking_id>")
def shipment_details(tracking_id):
    shipment = Shipment.query.filter_by(
        tracking_id=tracking_id.upper()
    ).first()

    if shipment is None:
        flash(
            "We couldn't find a shipment with that tracking reference.",
            "error",
        )
        return redirect(url_for("track_shipment"))

    return render_template(
        "shipment_details.html",
        shipment=shipment,
    )


# ADMIN ROUTES

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if current_user.is_authenticated:
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        admin = AdminUser.query.filter_by(
            username=username
        ).first()

        if admin and admin.check_password(password):
            login_user(admin)
            flash("Welcome to the admin dashboard.", "success")
            return redirect(url_for("admin_dashboard"))

        flash("Invalid username or password.", "error")

    return render_template("admin_login.html")


@app.route("/admin")
@login_required
def admin_dashboard():
    total_shipments = Shipment.query.count()

    in_transit = Shipment.query.filter_by(
        status="In Transit"
    ).count()

    delivered = Shipment.query.filter_by(
        status="Delivered"
    ).count()

    shipments = (
        Shipment.query
        .order_by(Shipment.created_at.desc())
        .limit(20)
        .all()
    )

    return render_template(
        "admin_dashboard.html",
        total_shipments=total_shipments,
        in_transit=in_transit,
        delivered=delivered,
        shipments=shipments,
        statuses=SHIPMENT_STATUSES,
    )


@app.route(
    "/admin/shipments/<int:shipment_id>/update",
    methods=["POST"],
)
@login_required
def update_shipment(shipment_id):
    shipment = db.session.get(Shipment, shipment_id)

    if shipment is None:
        flash("Shipment not found.", "error")
        return redirect(url_for("admin_dashboard"))

    new_status = request.form.get("status", "").strip()

    if new_status not in SHIPMENT_STATUSES:
        flash("Invalid shipment status.", "error")
        return redirect(url_for("admin_dashboard"))

    previous_status = shipment.status

    if previous_status == new_status:
        flash("The shipment already has this status.", "info")
        return redirect(url_for("admin_dashboard"))

    history = ShipmentStatusHistory(
        shipment_id=shipment.id,
        admin_id=current_user.id,
        previous_status=previous_status,
        new_status=new_status,
    )

    shipment.status = new_status

    db.session.add(history)
    db.session.commit()

    flash("Shipment status updated successfully.", "success")

    return redirect(url_for("admin_dashboard"))


@app.route("/admin/logout", methods=["POST"])
@login_required
def admin_logout():
    logout_user()
    flash("You have been logged out.", "success")
    return redirect(url_for("admin_login"))


# HEALTH CHECK

@app.route("/health")
def health():
    return {"status": "healthy"}, 200


# ERROR HANDLER

@app.errorhandler(404)
def page_not_found(_error):
    return render_template("404.html"), 404


# DATABASE INITIALIZATION

with app.app_context():
    os.makedirs(app.instance_path, exist_ok=True)
    db.create_all()


# ADMIN ACCOUNT CREATION COMMAND

@app.cli.command("create-admin")
def create_admin():
    """Create an administrator account."""
    import getpass

    username = input("Enter admin username: ").strip()
    email = input("Enter admin email: ").strip().lower()
    password = getpass.getpass("Enter admin password: ")
    confirm_password = getpass.getpass("Confirm admin password: ")

    if not username or not email:
        print("Username and email are required.")
        return

    if len(password) < 12:
        print("Password must be at least 12 characters.")
        return

    if password != confirm_password:
        print("Passwords do not match.")
        return

    existing_user = AdminUser.query.filter(
        (AdminUser.username == username)
        | (AdminUser.email == email)
    ).first()

    if existing_user:
        print("Username or email already exists.")
        return

    admin = AdminUser(
        username=username,
        email=email,
    )

    admin.set_password(password)

    db.session.add(admin)
    db.session.commit()

    print(f"Administrator '{username}' created successfully.")


if __name__ == "__main__":
    app.run(debug=app.config["DEBUG"])

from flask import Flask, flash, redirect, render_template, request, url_for

from flask_wtf.csrf import CSRFProtect