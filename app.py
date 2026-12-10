"""
app.py
Flask backend for the vending web app.

Run locally:
    pip install -r requirements.txt
    python app.py

Production:
    gunicorn app:app --bind 0.0.0.0:$PORT
"""
import os
import logging
import functools
import re
import sqlite3
import uuid
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

from flask import Flask, jsonify, request, session, render_template
from werkzeug.security import check_password_hash, generate_password_hash

import database as db
import mpesa
import notifications

logger = logging.getLogger(__name__)

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "vending123")
VALID_STATUSES = {"pending", "preparing", "ready", "completed", "cancelled"}
ADMIN_PERMISSIONS = {"orders", "menu"}

BUSINESS_NAME = os.environ.get("BUSINESS_NAME", "snackslot")
BUSINESS_TAGLINE = os.environ.get("BUSINESS_TAGLINE", "Vending, reimagined")
CURRENCY_SYMBOL = os.environ.get("CURRENCY_SYMBOL", "KES ")


def create_app():
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    app.config["JSON_SORT_KEYS"] = False

    with app.app_context():
        db.init_db(seed=True)

    @app.context_processor
    def inject_branding():
        return {
            "business_name": BUSINESS_NAME,
            "business_tagline": BUSINESS_TAGLINE,
            "currency_symbol": CURRENCY_SYMBOL,
            "mpesa_enabled": mpesa.is_configured(),
        }

    register_routes(app)
    return app


def _current_admin_user():
    if not session.get("is_admin"):
        return None
    if session.get("is_superadmin"):
        return {
            "username": session.get("username", ADMIN_USERNAME),
            "is_superadmin": True,
            "permissions": sorted(ADMIN_PERMISSIONS),
        }

    user_id = session.get("admin_user_id")
    user = db.get_admin_user(user_id) if user_id else None
    if not user or not user["is_active"]:
        session.clear()
        return None
    user["is_superadmin"] = False
    return user


def permission_required(permission):
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            user = _current_admin_user()
            if not user:
                return jsonify({"error": "Authentication required"}), 401
            if not user["is_superadmin"] and permission not in user["permissions"]:
                return jsonify({"error": "You do not have permission to access this resource"}), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator


def superadmin_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = _current_admin_user()
        if not user:
            return jsonify({"error": "Authentication required"}), 401
        if not user["is_superadmin"]:
            return jsonify({"error": "Administrator access required"}), 403
        return view(*args, **kwargs)
    return wrapped


def _validated_permissions(value):
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        return None
    if not value or len(value) != len(set(value)) or not set(value).issubset(ADMIN_PERMISSIONS):
        return None
    return sorted(value)


def _public_admin_user(user):
    return {
        "id": user["id"],
        "username": user["username"],
        "permissions": user["permissions"],
        "is_active": user["is_active"],
    }


def register_routes(app):

    # ---------- Pages ----------

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/admin")
    def admin():
        return render_template("admin.html")

    # ---------- Public API: products ----------

    @app.route("/api/products", methods=["GET"])
    def api_list_products():
        category = request.args.get("category")
        only_available = request.args.get("available_only", "false").lower() == "true"
        products = db.list_products(category=category, only_available=only_available)
        return jsonify({"products": products})

    @app.route("/api/categories", methods=["GET"])
    def api_categories():
        products = db.list_products()
        seen = []
        for p in products:
            if p["category"] not in seen:
                seen.append(p["category"])
        return jsonify({"categories": seen})

    @app.route("/api/config", methods=["GET"])
    def api_config():
        """Lets the frontend know what payment/notification options are live
        without exposing any secrets."""
        hero_image = db.get_setting("hero_image")
        return jsonify({
            "business_name": BUSINESS_NAME,
            "business_tagline": BUSINESS_TAGLINE,
            "currency_symbol": CURRENCY_SYMBOL,
            "mpesa_enabled": mpesa.is_configured(),
            "hero_image": f"/static/hero_images/{hero_image}" if hero_image else "",
        })

    # ---------- Public API: orders ----------

    @app.route("/api/orders", methods=["POST"])
    def api_create_order():
        payload = request.get_json(force=True, silent=True) or {}
        customer_name = (payload.get("customer_name") or "").strip()
        phone = (payload.get("phone") or "").strip()
        email = (payload.get("email") or "").strip()
        notes = (payload.get("notes") or "").strip()
        cart_items = payload.get("items") or []
        payment_method = payload.get("payment_method") or "pay_at_pickup"

        if payment_method not in ("pay_at_pickup", "mpesa"):
            return jsonify({"error": "Invalid payment method"}), 400
        if not customer_name or not phone:
            return jsonify({"error": "Name and phone are required"}), 400
        if not cart_items:
            return jsonify({"error": "Cart is empty"}), 400
        if payment_method == "mpesa" and not mpesa.is_configured():
            return jsonify({"error": "M-Pesa payment isn't set up yet. Choose pay at pickup instead."}), 400

        resolved_items = []
        total = 0.0
        for item in cart_items:
            product = db.get_product(item.get("product_id"))
            quantity = int(item.get("quantity", 0))
            if not product:
                return jsonify({"error": f"Product {item.get('product_id')} not found"}), 404
            if quantity <= 0:
                return jsonify({"error": f"Invalid quantity for {product['name']}"}), 400
            if not product["is_available"] or product["stock"] < quantity:
                return jsonify({"error": f"{product['name']} is out of stock"}), 409

            line_total = round(product["price"] * quantity, 2)
            total += line_total
            resolved_items.append({
                "product_id": product["id"],
                "name": product["name"],
                "slot_code": product["slot_code"],
                "unit_price": product["price"],
                "quantity": quantity,
                "line_total": line_total,
            })

        total = round(total, 2)
        order = db.create_order(
            customer_name, phone, notes, resolved_items, total,
            email=email, payment_method=payment_method,
        )
        db.decrement_stock([{"product_id": i["product_id"], "quantity": i["quantity"]} for i in resolved_items])

        if payment_method == "mpesa":
            try:
                stk_response = mpesa.stk_push(
                    phone=phone,
                    amount=total,
                    account_reference=order["order_code"],
                    description="Vending order",
                )
                checkout_request_id = stk_response.get("CheckoutRequestID", "")
                db.set_mpesa_checkout_id(order["id"], checkout_request_id)
                order["mpesa_checkout_request_id"] = checkout_request_id
            except mpesa.MpesaError as exc:
                # Order still exists as "pay at pickup fallback" — let the customer know STK failed.
                logger.warning("STK push failed for order %s: %s", order["order_code"], exc)
                return jsonify({
                    "order": order,
                    "mpesa_error": str(exc),
                }), 502
            except Exception:
                logger.exception("Unexpected error sending STK push for order %s", order["order_code"])
                return jsonify({
                    "order": order,
                    "mpesa_error": "Unexpected error contacting M-Pesa. Please pay at pickup.",
                }), 502

        notifications.notify_order_placed(order)
        return jsonify({"order": order}), 201

    @app.route("/api/orders/<int:order_id>/payment-status", methods=["GET"])
    def api_order_payment_status(order_id):
        order = db.get_order(order_id=order_id)
        if not order:
            return jsonify({"error": "Order not found"}), 404
        return jsonify({
            "payment_status": order["payment_status"],
            "mpesa_receipt": order.get("mpesa_receipt") or None,
        })

    @app.route("/api/orders/track/<order_code>", methods=["GET"])
    def api_track_order(order_code):
        order = db.get_order(order_code=order_code.upper())
        if not order:
            return jsonify({"error": "Order not found"}), 404
        return jsonify({"order": order})

    # ---------- M-Pesa callback (Safaricom -> our server) ----------

    @app.route("/api/mpesa/callback", methods=["POST"])
    def api_mpesa_callback():
        payload = request.get_json(force=True, silent=True) or {}
        logger.info("M-Pesa callback received: %s", payload)
        result = mpesa.parse_callback(payload)
        checkout_request_id = result.get("checkout_request_id")
        if not checkout_request_id:
            return jsonify({"ResultCode": 0, "ResultDesc": "Ignored"}), 200

        if result["success"]:
            order = db.update_payment_status(
                checkout_request_id=checkout_request_id,
                payment_status="paid",
                mpesa_receipt=result.get("receipt"),
            )
            if order:
                notifications.notify_payment_confirmed(order)
        else:
            order = db.update_payment_status(
                checkout_request_id=checkout_request_id,
                payment_status="failed",
            )
            if order:
                notifications.notify_payment_failed(order)

        # Safaricom expects a 200 with this exact shape regardless of outcome.
        return jsonify({"ResultCode": 0, "ResultDesc": "Accepted"}), 200

    # ---------- Admin: auth ----------

    @app.route("/api/admin/login", methods=["POST"])
    def api_admin_login():
        payload = request.get_json(force=True, silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify({"error": "Invalid credentials"}), 401
        username = payload.get("username", "")
        password = payload.get("password", "")
        if not isinstance(username, str) or not isinstance(password, str):
            return jsonify({"error": "Invalid credentials"}), 401

        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session.clear()
            session.update({
                "is_admin": True,
                "is_superadmin": True,
                "username": ADMIN_USERNAME,
            })
            return jsonify({"success": True})

        user = db.get_admin_user_by_username(username.strip())
        if user and user["is_active"] and check_password_hash(user["password_hash"], password):
            session.clear()
            session.update({
                "is_admin": True,
                "is_superadmin": False,
                "admin_user_id": user["id"],
                "username": user["username"],
            })
            return jsonify({"success": True})
        return jsonify({"error": "Invalid credentials"}), 401

    @app.route("/api/admin/logout", methods=["POST"])
    def api_admin_logout():
        session.clear()
        return jsonify({"success": True})

    @app.route("/api/admin/session", methods=["GET"])
    def api_admin_session():
        user = _current_admin_user()
        if not user:
            return jsonify({"is_admin": False, "authenticated": False})
        return jsonify({
            "is_admin": True,
            "authenticated": True,
            "username": user["username"],
            "is_superadmin": user["is_superadmin"],
            "permissions": user["permissions"],
        })

    @app.route("/api/admin/users", methods=["GET"])
    @superadmin_required
    def api_admin_list_users():
        return jsonify({"users": db.list_admin_users()})

    @app.route("/api/admin/users", methods=["POST"])
    @superadmin_required
    def api_admin_create_user():
        payload = request.get_json(force=True, silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify({"error": "Expected a JSON object"}), 400
        username = payload.get("username")
        password = payload.get("password")
        permissions = _validated_permissions(payload.get("permissions"))

        if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{3,40}", username.strip()):
            return jsonify({"error": "Username must be 3-40 letters, numbers, dots, underscores, or hyphens"}), 400
        username = username.strip()
        if username.lower() == ADMIN_USERNAME.lower():
            return jsonify({"error": "This username is reserved for the primary administrator"}), 409
        if not isinstance(password, str) or len(password) < 10:
            return jsonify({"error": "Password must be at least 10 characters"}), 400
        if permissions is None:
            return jsonify({"error": "Select valid permissions"}), 400

        try:
            user = db.create_admin_user(
                username, generate_password_hash(password), permissions
            )
        except sqlite3.IntegrityError:
            return jsonify({"error": "A user with this username already exists"}), 409
        return jsonify({"user": _public_admin_user(user)}), 201

    @app.route("/api/admin/users/<int:user_id>", methods=["PUT"])
    @superadmin_required
    def api_admin_update_user(user_id):
        user = db.get_admin_user(user_id)
        if not user:
            return jsonify({"error": "User not found"}), 404

        payload = request.get_json(force=True, silent=True) or {}
        if not isinstance(payload, dict):
            return jsonify({"error": "Expected a JSON object"}), 400
        updates = {}
        if "username" in payload:
            username = payload["username"]
            if not isinstance(username, str) or not re.fullmatch(
                r"[A-Za-z0-9_.-]{3,40}", username.strip()
            ):
                return jsonify({"error": "Username must be 3-40 letters, numbers, dots, underscores, or hyphens"}), 400
            username = username.strip()
            if username.lower() == ADMIN_USERNAME.lower():
                return jsonify({"error": "This username is reserved for the primary administrator"}), 409
            updates["username"] = username

        if "password" in payload and payload["password"] != "":
            password = payload["password"]
            if not isinstance(password, str) or len(password) < 10:
                return jsonify({"error": "Password must be at least 10 characters"}), 400
            updates["password_hash"] = generate_password_hash(password)

        if "permissions" in payload:
            permissions = _validated_permissions(payload["permissions"])
            if permissions is None:
                return jsonify({"error": "Select valid permissions"}), 400
            updates["permissions"] = permissions

        if "is_active" in payload:
            if not isinstance(payload["is_active"], bool):
                return jsonify({"error": "is_active must be a boolean"}), 400
            updates["is_active"] = payload["is_active"]

        try:
            user = db.update_admin_user(user_id, updates)
        except sqlite3.IntegrityError:
            return jsonify({"error": "A user with this username already exists"}), 409
        return jsonify({"user": _public_admin_user(user)}), 200

    @app.route("/api/admin/users/<int:user_id>", methods=["DELETE"])
    @superadmin_required
    def api_admin_delete_user(user_id):
        if not db.get_admin_user(user_id):
            return jsonify({"error": "User not found"}), 404
        db.delete_admin_user(user_id)
        return jsonify({"success": True})

    # ---------- Admin: products ----------

    @app.route("/api/admin/products", methods=["POST"])
    @permission_required("menu")
    def api_admin_create_product():
        payload = request.get_json(force=True, silent=True) or {}
        required = ("name", "price", "category")
        missing = [f for f in required if not payload.get(f) and payload.get(f) != 0]
        if missing:
            return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400
        product = db.create_product(payload)
        return jsonify({"product": product}), 201

    @app.route("/api/admin/products/<int:product_id>", methods=["PUT"])
    @permission_required("menu")
    def api_admin_update_product(product_id):
        if not db.get_product(product_id):
            return jsonify({"error": "Product not found"}), 404
        payload = request.get_json(force=True, silent=True) or {}
        product = db.update_product(product_id, payload)
        return jsonify({"product": product})

    @app.route("/api/admin/products/<int:product_id>", methods=["DELETE"])
    @permission_required("menu")
    def api_admin_delete_product(product_id):
        if not db.get_product(product_id):
            return jsonify({"error": "Product not found"}), 404
        db.delete_product(product_id)
        return jsonify({"success": True})

    @app.route("/api/admin/product-images", methods=["GET"])
    @permission_required("menu")
    def api_admin_product_images():
        """Lists image files already dropped into static/product_images/ so the
        admin dashboard can offer them as a picker instead of free-typing a filename."""
        folder = os.path.join(app.static_folder, "product_images")
        os.makedirs(folder, exist_ok=True)
        files = sorted(
            f for f in os.listdir(folder)
            if f.lower().endswith((".png", ".jpg", ".jpeg", ".webp", ".gif"))
        )
        return jsonify({"images": files})

    @app.route("/api/admin/hero-image", methods=["POST", "DELETE"])
    @permission_required("menu")
    def api_admin_hero_image():
        folder = os.path.join(app.static_folder, "hero_images")
        os.makedirs(folder, exist_ok=True)

        if request.method == "DELETE":
            db.set_setting("hero_image", "")
            return jsonify({"hero_image": ""})

        uploaded = request.files.get("image")
        if not uploaded or not uploaded.filename:
            return jsonify({"error": "Choose an image to upload"}), 400

        extension = os.path.splitext(uploaded.filename)[1].lower()
        if extension not in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
            return jsonify({"error": "Upload a PNG, JPG, WEBP, or GIF image"}), 400

        content = uploaded.stream.read(5 * 1024 * 1024 + 1)
        if len(content) > 5 * 1024 * 1024:
            return jsonify({"error": "Image must be 5 MB or smaller"}), 400
        if not content:
            return jsonify({"error": "The selected image is empty"}), 400
        valid_image = (
            (extension == ".png" and content.startswith(b"\x89PNG\r\n\x1a\n"))
            or (extension in {".jpg", ".jpeg"} and content.startswith(b"\xff\xd8\xff"))
            or (extension == ".gif" and content.startswith((b"GIF87a", b"GIF89a")))
            or (extension == ".webp" and content.startswith(b"RIFF") and content[8:12] == b"WEBP")
        )
        if not valid_image:
            return jsonify({"error": "The selected file doesn't match its image type"}), 400

        filename = f"{uuid.uuid4().hex}{extension}"
        path = os.path.join(folder, filename)
        with open(path, "wb") as image_file:
            image_file.write(content)
        db.set_setting("hero_image", filename)
        return jsonify({"hero_image": f"/static/hero_images/{filename}"})

    # ---------- Admin: orders ----------

    @app.route("/api/admin/orders", methods=["GET"])
    @permission_required("orders")
    def api_admin_list_orders():
        status = request.args.get("status")
        orders = db.list_orders(status=status)
        return jsonify({"orders": orders})

    @app.route("/api/admin/orders/<int:order_id>/status", methods=["PATCH"])
    @permission_required("orders")
    def api_admin_update_order_status(order_id):
        payload = request.get_json(force=True, silent=True) or {}
        status = payload.get("status")
        if status not in VALID_STATUSES:
            return jsonify({"error": f"Status must be one of {sorted(VALID_STATUSES)}"}), 400
        if not db.get_order(order_id=order_id):
            return jsonify({"error": "Order not found"}), 404
        order = db.update_order_status(order_id, status)
        notifications.notify_status_change(order)
        return jsonify({"order": order})

    @app.route("/api/admin/stats", methods=["GET"])
    @permission_required("orders")
    def api_admin_stats():
        return jsonify(db.order_stats())

    # ---------- Error handling ----------

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Not found"}), 404
        return render_template("index.html"), 200

    @app.errorhandler(500)
    def server_error(e):
        return jsonify({"error": "Internal server error"}), 500


app = create_app()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("FLASK_DEBUG", "false").lower() == "true"
    app.run(host="0.0.0.0", port=port, debug=debug)
