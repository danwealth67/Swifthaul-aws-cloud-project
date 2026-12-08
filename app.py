import os
import boto3

from uuid import uuid4
from werkzeug.utils import secure_filename
from botocore.exceptions import BotoCoreError, ClientError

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
from models import (
    Shipment,
    AdminUser,
    ShipmentStatusHistory,
    RiderApplication,
)
app = Flask(__name__)
app.config.from_object(Config)

db.init_app(app)
# AWS S3 CONFIGURATION

s3_client = boto3.client(
    "s3",
    region_name=app.config["AWS_REGION"],
)

S3_BUCKET = app.config["S3_BUCKET"]
# RIDER DOCUMENT UPLOAD CONFIGURATION

app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024  # 10 MB maximum

ALLOWED_RIDER_FILES = {
    "passport_photo": {"jpg", "jpeg", "png", "webp"},
    "id_document": {"jpg", "jpeg", "png", "pdf"},
}


def upload_rider_document(uploaded_file, application_folder, document_type):

    if not uploaded_file or not uploaded_file.filename:
        raise ValueError("No document was selected.")

    filename = secure_filename(uploaded_file.filename)

    if "." not in filename:
        raise ValueError("Invalid document filename.")

    extension = filename.rsplit(".", 1)[1].lower()

    allowed_extensions = ALLOWED_RIDER_FILES.get(document_type)

    if not allowed_extensions or extension not in allowed_extensions:
        raise ValueError(f"Unsupported {document_type} file format.")

    content_types = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp",
        "pdf": "application/pdf",
    }

    object_key = (
        f"riders/applications/{application_folder}/"
        f"{document_type}.{extension}"
    )

    s3_client.upload_fileobj(
        uploaded_file,
        S3_BUCKET,
        object_key,
        ExtraArgs={
            "ContentType": content_types[extension],
            "ServerSideEncryption": "AES256",
        },
    )

    return object_key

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

    # RIDER APPLICATION ROUTE

@app.route("/rider-application", methods=["GET", "POST"])
def rider_application():

    if request.method == "POST":

        # Collect applicant information
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        address = request.form.get("address", "").strip()
        operating_location = request.form.get("operating_location", "").strip()
        vehicle_type = request.form.get("vehicle_type", "").strip()
        experience = request.form.get("experience", "").strip()

        # Check required information
        required_fields = [
            full_name,
            email,
            phone,
            address,
            operating_location,
            vehicle_type,
        ]

        if not all(required_fields):
            flash("Please complete all required fields.", "error")
            return redirect(url_for("rider_application"))

        passport_photo = request.files.get("passport_photo")
        id_document = request.files.get("id_document")

        application_folder = uuid4().hex
        uploaded_keys = []

        try:
            # Upload passport photograph
            passport_photo_key = upload_rider_document(
                passport_photo,
                application_folder,
                "passport_photo",
            )
            uploaded_keys.append(passport_photo_key)

            # Upload identification document
            id_document_key = upload_rider_document(
                id_document,
                application_folder,
                "id_document",
            )
            uploaded_keys.append(id_document_key)

            # Create database record
            application = RiderApplication(
                full_name=full_name,
                email=email,
                phone=phone,
                address=address,
                operating_location=operating_location,
                vehicle_type=vehicle_type,
                experience=experience,
                passport_photo_key=passport_photo_key,
                id_document_key=id_document_key,
                status="Pending",
            )

            db.session.add(application)
            db.session.commit()

            flash(
                "Your rider application has been submitted successfully!",
                "success",
            )

            return redirect(url_for("rider_application"))

        except (ValueError, ClientError, BotoCoreError):
            db.session.rollback()

            # Remove uploaded files if submission fails
            for object_key in uploaded_keys:
                try:
                    s3_client.delete_object(
                        Bucket=S3_BUCKET,
                        Key=object_key,
                    )
                except (ClientError, BotoCoreError):
                    app.logger.exception("Could not clean up an S3 upload.")

            flash(
                "We could not process your application. Please check your documents and try again.",
                "error",
            )

        except Exception:
            db.session.rollback()

            for object_key in uploaded_keys:
                try:
                    s3_client.delete_object(
                        Bucket=S3_BUCKET,
                        Key=object_key,
                    )
                except (ClientError, BotoCoreError):
                    app.logger.exception("Could not clean up an S3 upload.")

            app.logger.exception("Rider application submission failed.")

            flash(
                "Something went wrong while submitting your application.",
                "error",
            )

        return redirect(url_for("rider_application"))

    return render_template("rider_application.html")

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

    # SHIPMENT STATISTICS
    total_shipments = Shipment.query.count()

    in_transit = Shipment.query.filter_by(
        status="In Transit"
    ).count()

    delivered = Shipment.query.filter_by(
        status="Delivered"
    ).count()

    # RIDER APPLICATION STATISTICS
    total_applications = RiderApplication.query.count()

    pending_riders = RiderApplication.query.filter_by(
        status="Pending"
    ).count()

    approved_riders = RiderApplication.query.filter_by(
        status="Approved"
    ).count()

    # RECENT SHIPMENTS
    shipments = (
        Shipment.query
        .order_by(Shipment.created_at.desc())
        .limit(20)
        .all()
    )

    # RECENT RIDER APPLICATIONS
    rider_applications = (
        RiderApplication.query
        .order_by(RiderApplication.created_at.desc())
        .limit(20)
        .all()
    )

    return render_template(
        "admin_dashboard.html",
        total_shipments=total_shipments,
        in_transit=in_transit,
        delivered=delivered,
        total_applications=total_applications,
        pending_riders=pending_riders,
        approved_riders=approved_riders,
        shipments=shipments,
        rider_applications=rider_applications,
        statuses=SHIPMENT_STATUSES,
    )


# APPROVE OR REJECT RIDER APPLICATIONS

@app.route(
    "/admin/riders/<int:application_id>/review",
    methods=["POST"],
)
@login_required
def review_rider(application_id):
    application = db.session.get(RiderApplication, application_id)

    if application is None:
        flash("Rider application not found.", "error")
        return redirect(url_for("admin_dashboard"))

    decision = request.form.get("decision", "").strip()

    if decision not in ["Approved", "Rejected"]:
        flash("Invalid application decision.", "error")
        return redirect(url_for("admin_dashboard"))

    application.status = decision
    db.session.commit()

    flash(
        f"{application.full_name}'s application has been "
        f"{decision.lower()}.",
        "success",
    )

    return redirect(url_for("admin_dashboard"))


# SECURE RIDER DOCUMENT VIEWING

@app.route(
    "/admin/riders/<int:application_id>/documents/<document_type>"
)
@login_required
def view_rider_document(application_id, document_type):
    application = db.session.get(RiderApplication, application_id)

    if application is None:
        flash("Rider application not found.", "error")
        return redirect(url_for("admin_dashboard"))

    document_fields = {
        "passport": application.passport_photo_key,
        "id": application.id_document_key,
    }

    document_key = document_fields.get(document_type)

    if not document_key:
        flash("Requested document was not found.", "error")
        return redirect(url_for("admin_dashboard"))

    try:
        document_url = s3_client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": S3_BUCKET,
                "Key": document_key,
            },
            ExpiresIn=300,
        )

        return redirect(document_url)

    except (ClientError, BotoCoreError):
        app.logger.exception("Could not generate rider document link.")
        flash("Unable to open this document right now.", "error")
        return redirect(url_for("admin_dashboard"))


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