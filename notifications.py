"""
notifications.py
Sends SMS (Twilio) and email (Gmail SMTP) notifications when an order is
placed, paid, or changes status. Both channels are optional and independent
of each other — if only one is configured, only that one fires. If neither
is configured, calls become no-ops so the app still works without them.

Environment variables (see .env.example):
    TWILIO_ACCOUNT_SID
    TWILIO_AUTH_TOKEN
    TWILIO_FROM_NUMBER        e.g. +15005550006 (Twilio number, E.164 format)

    SMTP_EMAIL                Gmail address to send from
    SMTP_APP_PASSWORD         Gmail App Password (not your normal password —
                               generate one at https://myaccount.google.com/apppasswords)
    SMTP_FROM_NAME            Display name on outgoing emails (default: business name)

    BUSINESS_NAME             Used in message templates (default: "Our Vending Machine")
"""
import os
import smtplib
import logging
from email.mime.text import MIMEText

logger = logging.getLogger(__name__)

TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
TWILIO_FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")

SMTP_EMAIL = os.environ.get("SMTP_EMAIL", "")
SMTP_APP_PASSWORD = os.environ.get("SMTP_APP_PASSWORD", "")
SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 587

BUSINESS_NAME = os.environ.get("BUSINESS_NAME", "Our Vending Machine")
SMTP_FROM_NAME = os.environ.get("SMTP_FROM_NAME", BUSINESS_NAME)


def sms_is_configured():
    return bool(TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN and TWILIO_FROM_NUMBER)


def email_is_configured():
    return bool(SMTP_EMAIL and SMTP_APP_PASSWORD)


def _to_e164(phone):
    """Best-effort conversion to E.164 for Twilio. Assumes Kenyan numbers
    when no country code is present — adjust here if you serve another country."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if phone.strip().startswith("+"):
        return "+" + digits
    if digits.startswith("254"):
        return "+" + digits
    if digits.startswith("0") and len(digits) == 10:
        return "+254" + digits[1:]
    if len(digits) == 9 and digits[0] in ("7", "1"):
        return "+254" + digits
    return "+" + digits


def send_sms(to_phone, message):
    if not sms_is_configured():
        logger.info("SMS skipped (Twilio not configured): %s", message)
        return False
    try:
        from twilio.rest import Client
        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        client.messages.create(body=message, from_=TWILIO_FROM_NUMBER, to=_to_e164(to_phone))
        return True
    except Exception:
        logger.exception("Failed to send SMS to %s", to_phone)
        return False


def send_email(to_email, subject, body):
    if not email_is_configured():
        logger.info("Email skipped (SMTP not configured): %s", subject)
        return False
    if not to_email:
        return False
    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"] = f"{SMTP_FROM_NAME} <{SMTP_EMAIL}>"
        msg["To"] = to_email

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.starttls()
            server.login(SMTP_EMAIL, SMTP_APP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception:
        logger.exception("Failed to send email to %s", to_email)
        return False


# ---------- Order event templates ----------

STATUS_MESSAGES = {
    "pending": "We've received your order and it's queued up.",
    "preparing": "Your order is being prepared now.",
    "ready": "Your order is ready for pickup!",
    "completed": "Thanks for your order — enjoy!",
    "cancelled": "Your order has been cancelled. Contact us if this is unexpected.",
}


def notify_order_placed(order):
    code = order["order_code"]
    total = order["total"]
    if order.get("payment_method") == "mpesa":
        sms_body = (
            f"{BUSINESS_NAME}: Order {code} received (KES {total:.2f}). "
            f"Check your phone to complete M-Pesa payment."
        )
    else:
        sms_body = (
            f"{BUSINESS_NAME}: Order {code} confirmed! Total KES {total:.2f}, "
            f"pay at pickup. Show this code at the machine."
        )
    send_sms(order["phone"], sms_body)

    if order.get("email"):
        items_lines = "\n".join(f"  {i['quantity']}x {i['name']} — {i['line_total']:.2f}" for i in order["items"])
        body = (
            f"Hi {order['customer_name']},\n\n"
            f"Your order {code} has been received.\n\n"
            f"{items_lines}\n\n"
            f"Total: KES {total:.2f}\n"
            f"Payment: {'M-Pesa (check your phone)' if order.get('payment_method') == 'mpesa' else 'Pay at pickup'}\n\n"
            f"Show your order code ({code}) when you collect your order.\n\n"
            f"— {BUSINESS_NAME}"
        )
        send_email(order["email"], f"Order {code} confirmed — {BUSINESS_NAME}", body)


def notify_payment_confirmed(order):
    code = order["order_code"]
    receipt = order.get("mpesa_receipt") or ""
    send_sms(
        order["phone"],
        f"{BUSINESS_NAME}: Payment received for order {code} (M-Pesa ref {receipt}). We're on it!",
    )
    if order.get("email"):
        send_email(
            order["email"],
            f"Payment confirmed for order {code} — {BUSINESS_NAME}",
            f"Hi {order['customer_name']},\n\nWe've received your M-Pesa payment for order {code} "
            f"(receipt {receipt}). Your order is now being processed.\n\n— {BUSINESS_NAME}",
        )


def notify_payment_failed(order):
    code = order["order_code"]
    send_sms(
        order["phone"],
        f"{BUSINESS_NAME}: M-Pesa payment for order {code} was not completed. "
        f"You can pay at pickup instead, or place a new order to retry.",
    )


def notify_status_change(order):
    code = order["order_code"]
    status = order["status"]
    friendly = STATUS_MESSAGES.get(status, f"Order status updated to {status}.")

    send_sms(order["phone"], f"{BUSINESS_NAME}: Order {code} — {friendly}")

    if order.get("email"):
        send_email(
            order["email"],
            f"Order {code} — {status.capitalize()} — {BUSINESS_NAME}",
            f"Hi {order['customer_name']},\n\nOrder {code}: {friendly}\n\n— {BUSINESS_NAME}",
        )
