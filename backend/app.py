import os
from pathlib import Path
from datetime import datetime, timedelta
from functools import wraps
import hmac
from urllib.parse import urlparse

from flask import Flask, flash, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = str(Path(__file__).resolve().parent.parent)
BACKEND_DIR = str(Path(__file__).resolve().parent)

app = Flask(
    __name__,
    template_folder=os.path.join(BASE_DIR, "frontend", "templates"),
    static_folder=os.path.join(BASE_DIR, "frontend", "static"),
)

app.secret_key = os.getenv("SECRET_KEY")
if not app.secret_key:
    if os.getenv("RENDER"):
        raise RuntimeError("SECRET_KEY must be configured for the deployed application.")
    app.secret_key = "local-development-only-change-before-deployment"

database_url = os.getenv("DATABASE_URL", "sqlite:///property.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.getenv("RENDER", "") != ""
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
db = SQLAlchemy(app)


class Accounts(db.Model):
    sno = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), nullable=False, unique=True)
    password = db.Column(db.String(256), nullable=False)
    re_password = db.Column(db.String(256))
    date = db.Column(db.DateTime, default=datetime.utcnow)
    role = db.Column(db.String(20), nullable=False)


class Details(db.Model):
    sno = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    location = db.Column(db.String(120), nullable=False)
    contact_no = db.Column(db.String(20), nullable=False)
    area = db.Column(db.Integer)
    price = db.Column(db.Integer)
    img = db.Column(db.String(255))
    surround = db.Column(db.String(120))
    type = db.Column(db.String(20))
    owner = db.Column(db.String(20))
    debt = db.Column(db.String(20))
    subject = db.Column(db.String(500))
    date = db.Column(db.DateTime, default=datetime.utcnow)
    owner_id = db.Column(db.Integer, db.ForeignKey("accounts.sno"), nullable=True)
    owner_account = db.relationship("Accounts", backref="listings")


class Contacts(db.Model):
    sno = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), nullable=False)
    contact_no = db.Column(db.String(20), nullable=True)
    address = db.Column(db.String(255), nullable=False)
    date = db.Column(db.DateTime, default=datetime.utcnow)


with app.app_context():
    db.create_all()


def logged_in():
    return current_account() is not None


def current_account():
    account_id = session.get("account_id")
    if account_id is None:
        return None
    account = db.session.get(Accounts, account_id)
    if account is None:
        session.clear()
    return account


@app.context_processor
def inject_account_context():
    account = current_account()
    return {
        "current_user": account,
        "logged_in": account is not None,
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_account() is None:
            flash("Please sign in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            account = current_account()
            if account is None:
                flash("Please sign in to continue.", "error")
                return redirect(url_for("login"))
            if account.role not in roles:
                flash("This area is not available for your account.", "error")
                return redirect(url_for("account"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


@app.route("/")
def index():
    query = request.args.get("q", "").strip()
    type_filter = request.args.get("type", "").strip()
    listings = Details.query
    if query:
        listings = listings.filter(
            db.or_(
                Details.name.ilike(f"%{query}%"),
                Details.location.ilike(f"%{query}%"),
                Details.subject.ilike(f"%{query}%"),
            )
        )
    if type_filter:
        listings = listings.filter(Details.type.ilike(type_filter))
    detai = listings.order_by(Details.date.desc()).all()
    return render_template(
        "index.html",
        detai=detai,
        query=query,
        type_filter=type_filter,
        logged_in=logged_in(),
    )


@app.route("/index2")
def index2():
    detai = Details.query.order_by(Details.date.desc()).all()
    return render_template("index2.html", detai=detai, logged_in=logged_in())


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("passw", "")
        account = Accounts.query.filter_by(email=email).first()
        if (
            account
            and account.role == "Landlord"
            and check_password_hash(account.password, password)
        ):
            session.clear()
            session["account_id"] = account.sno
            session.permanent = True
            flash("Welcome back!", "success")
            return redirect(url_for("account"))
        flash("Invalid landlord credentials. Tenant accounts should use tenant sign in.", "error")
    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("passw", "")
        re_password = request.form.get("re_password", "")
        if not name or not email or len(password) < 6:
            flash("Enter a name, email, and a password of at least 6 characters.", "error")
        elif password != re_password:
            flash("Passwords do not match.", "error")
        elif Accounts.query.filter_by(email=email).first():
            flash("An account already exists with this email.", "error")
        else:
            account = Accounts(
                name=name,
                email=email,
                password=generate_password_hash(password),
                re_password="",
                role="Landlord",
            )
            db.session.add(account)
            db.session.commit()
            flash("Registration complete. Please sign in.", "success")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/register2", methods=["GET", "POST"])
def register2():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("passw", "")
        re_password = request.form.get("re_password", "")
        if not name or not email or len(password) < 6:
            flash("Enter a name, email, and a password of at least 6 characters.", "error")
        elif password != re_password:
            flash("Passwords do not match.", "error")
        elif Accounts.query.filter_by(email=email).first():
            flash("An account already exists with this email.", "error")
        else:
            account = Accounts(
                name=name,
                email=email,
                password=generate_password_hash(password),
                re_password="",
                role="Tenant",
            )
            db.session.add(account)
            db.session.commit()
            flash("Registration complete. Please sign in.", "success")
            return redirect(url_for("userlogin"))
    return render_template("register2.html")


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/account")
@login_required
def account():
    account = current_account()
    listings = []
    if account.role == "Landlord":
        listings = Details.query.filter_by(owner_id=account.sno).order_by(Details.date.desc()).all()
    return render_template(
        "account.html",
        account=account,
        listings=listings,
        role=account.role,
        logged_in=True,
    )


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    account = current_account()
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        current_password = request.form.get("current_password", "")
        new_password = request.form.get("new_password", "")
        confirm_password = request.form.get("confirm_password", "")
        duplicate_email = Accounts.query.filter(
            Accounts.email == email,
            Accounts.sno != account.sno,
        ).first()

        if not check_password_hash(account.password, current_password):
            flash("Enter your current password to confirm profile changes.", "error")
        elif (
            not name
            or len(name) > 80
            or not email
            or len(email) > 120
            or email.count("@") != 1
            or "." not in email.rsplit("@", 1)[1]
        ):
            flash("Enter a valid name and email address.", "error")
        elif duplicate_email:
            flash("That email address is already associated with another account.", "error")
        elif new_password and len(new_password) < 6:
            flash("New passwords must be at least 6 characters long.", "error")
        elif new_password != confirm_password:
            flash("New passwords do not match.", "error")
        else:
            account.name = name
            account.email = email
            if new_password:
                account.password = generate_password_hash(new_password)
                account.re_password = ""
            db.session.commit()
            if new_password:
                session.clear()
                flash("Your password has been updated. Please sign in again.", "success")
                return redirect(url_for("login"))
            flash("Your profile has been updated.", "success")
            return redirect(url_for("profile"))

    return render_template("profile.html", account=account, logged_in=True)


@app.route("/properties/<int:property_id>")
def property_detail(property_id):
    listing = db.get_or_404(Details, property_id)
    return render_template("property_detail.html", listing=listing, logged_in=logged_in())


@app.route("/properties/<int:property_id>/delete", methods=["POST"])
@login_required
@role_required("Landlord")
def delete_property(property_id):
    listing = db.get_or_404(Details, property_id)
    if listing.owner_id != session["account_id"] and not session.get("admin"):
        flash("You can only delete your own listings.", "error")
        return redirect(url_for("account"))
    db.session.delete(listing)
    db.session.commit()
    flash("Listing deleted.", "success")
    return redirect(url_for("account"))


@app.route("/price")
def price():
    detai = Details.query.filter(Details.price <= 10000).order_by(Details.price.asc()).all()
    return render_template("price.html", detai=detai)


@app.route("/newoffer")
def newoffer():
    return render_template("newoffer.html")


@app.route("/newoffer2")
def newoffer2():
    return render_template("newoffer2.html")


@app.route("/landlord", methods=["GET", "POST"])
@login_required
@role_required("Landlord")
def landlord():
    if request.method == "POST":
        required = ["name", "location", "contact_no", "area", "price", "subject"]
        if any(not request.form.get(field, "").strip() for field in required):
            flash("Please complete all required listing fields.", "error")
        else:
            try:
                area = int(request.form["area"])
                price = int(request.form["price"])
            except ValueError:
                flash("Area and monthly rent must be whole numbers.", "error")
            else:
                image_url = request.form.get("img", "").strip()
                parsed_image_url = urlparse(image_url)
                if area <= 0 or price <= 0:
                    flash("Area and monthly rent must be greater than zero.", "error")
                elif image_url and (
                    parsed_image_url.scheme not in {"http", "https"}
                    or not parsed_image_url.netloc
                ):
                    flash("Photo URL must start with http:// or https://.", "error")
                else:
                    listing = Details(
                        name=request.form["name"].strip(),
                        location=request.form["location"].strip(),
                        contact_no=request.form["contact_no"].strip(),
                        area=area,
                        price=price,
                        surround=request.form.get("surround", "").strip(),
                        owner=request.form.get("owner", "").strip(),
                        debt=request.form.get("debt", "").strip(),
                        type=request.form.get("type", "").strip(),
                        subject=request.form["subject"].strip(),
                        img=image_url,
                        owner_id=session["account_id"],
                    )
                    db.session.add(listing)
                    db.session.commit()
                    flash("Your property listing was published.", "success")
                    return redirect(url_for("index2"))
    return render_template("landlord.html", logged_in=logged_in())


@app.route("/userlogin", methods=["GET", "POST"])
def userlogin():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("passw", "")
        account = Accounts.query.filter_by(email=email).first()
        if (
            account
            and account.role == "Tenant"
            and check_password_hash(account.password, password)
        ):
            session.clear()
            session["account_id"] = account.sno
            session.permanent = True
            flash("Welcome back!", "success")
            return redirect(url_for("account"))
        flash("Invalid tenant credentials. Landlord accounts should use landlord sign in.", "error")
    return render_template("userlogin.html")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        address = request.form.get("address", "").strip()
        if not all([name, email, address]):
            flash("Please complete every contact field.", "error")
        else:
            db.session.add(
                Contacts(name=name, email=email, contact_no="", address=address)
            )
            db.session.commit()
            flash("Thank you. We received your message.", "success")
            return redirect(url_for("contact"))
    return render_template("contact.html")


@app.route("/properties")
def soil_properties(soil_type=None):
    return redirect(url_for("index"))


@app.route("/clay")
def clay():
    detai = Details.query.filter(db.func.lower(Details.type) == "clay").all()
    return render_template("newoffer.html", detai=detai, soil_type="clay")


@app.route("/black")
def black():
    detai = Details.query.filter(db.func.lower(Details.type) == "black").all()
    return render_template("newoffer.html", detai=detai, soil_type="black")


@app.route("/red")
def red():
    detai = Details.query.filter(db.func.lower(Details.type) == "red").all()
    return render_template("newoffer.html", detai=detai, soil_type="red")


@app.route("/loamy")
def loamy():
    detai = Details.query.filter(db.func.lower(Details.type) == "loamy").all()
    return render_template("newoffer.html", detai=detai, soil_type="loamy")


@app.route("/dashboard", methods=["GET", "POST"])
def dashboard():
    admin_email = os.getenv("ADMIN_EMAIL", "Admin")
    admin_password = os.getenv("ADMIN_PASSWORD")
    if request.method == "POST":
        username = request.form.get("email")
        userpass = request.form.get("passw")
        if (
            username
            and hmac.compare_digest(username.encode("utf-8"), admin_email.encode("utf-8"))
            and admin_password
            and userpass
            and hmac.compare_digest(userpass.encode("utf-8"), admin_password.encode("utf-8"))
        ):
            session.clear()
            session["admin"] = True
            session["role"] = "Admin"
            flash("Admin dashboard unlocked.", "success")
        else:
            flash("Invalid admin credentials.", "error")
            return redirect(url_for("dashboard"))
    if not session.get("admin") or session.get("role") != "Admin":
        return render_template("admin.html", logged_in=False)
    return render_template(
        "dashboard.html",
        contacts=Contacts.query.order_by(Contacts.date.desc()).all(),
        accounts=Accounts.query.order_by(Accounts.date.desc()).all(),
        details=Details.query.order_by(Details.date.desc()).all(),
        logged_in=False,
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
