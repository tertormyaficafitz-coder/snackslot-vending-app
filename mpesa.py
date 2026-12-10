"""
mpesa.py
Safaricom M-Pesa Daraja API integration (STK Push / Lipa Na M-Pesa Online).

This lets a customer pay by receiving a prompt on their phone at checkout,
as an alternative to "pay at pickup". Works against the Daraja sandbox by
default; flip MPESA_ENV to "production" once you have live credentials from
https://developer.safaricom.co.ke.

Required environment variables (see .env.example):
    MPESA_ENV                 "sandbox" or "production" (default: sandbox)
    MPESA_CONSUMER_KEY
    MPESA_CONSUMER_SECRET
    MPESA_SHORTCODE           Paybill/Till number (sandbox default: 174379)
    MPESA_PASSKEY              Lipa Na M-Pesa Online passkey
    MPESA_CALLBACK_URL         Public HTTPS URL Safaricom will POST results to,
                                e.g. https://yourdomain.com/api/mpesa/callback
"""
import os
import base64
import requests
from datetime import datetime

MPESA_ENV = os.environ.get("MPESA_ENV", "sandbox")
CONSUMER_KEY = os.environ.get("MPESA_CONSUMER_KEY", "")
CONSUMER_SECRET = os.environ.get("MPESA_CONSUMER_SECRET", "")
SHORTCODE = os.environ.get("MPESA_SHORTCODE", "174379")
PASSKEY = os.environ.get("MPESA_PASSKEY", "")
CALLBACK_URL = os.environ.get("MPESA_CALLBACK_URL", "")

BASE_URL = (
    "https://sandbox.safaricom.co.ke" if MPESA_ENV == "sandbox" else "https://api.safaricom.co.ke"
)


class MpesaError(Exception):
    pass


def is_configured():
    return bool(CONSUMER_KEY and CONSUMER_SECRET and PASSKEY and CALLBACK_URL)


def _get_access_token():
    if not CONSUMER_KEY or not CONSUMER_SECRET:
        raise MpesaError("M-Pesa is not configured (missing consumer key/secret).")
    try:
        resp = requests.get(
            f"{BASE_URL}/oauth/v1/generate?grant_type=client_credentials",
            auth=(CONSUMER_KEY, CONSUMER_SECRET),
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()["access_token"]
    except requests.RequestException as exc:
        raise MpesaError(f"Could not reach M-Pesa (auth step): {exc}") from exc
    except (KeyError, ValueError) as exc:
        raise MpesaError("M-Pesa auth response was unexpected — check credentials.") from exc


def _password_and_timestamp():
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    raw = f"{SHORTCODE}{PASSKEY}{timestamp}".encode("utf-8")
    password = base64.b64encode(raw).decode("utf-8")
    return password, timestamp


def normalize_phone(phone):
    """Convert common Kenyan phone formats to the 2547XXXXXXXX / 2541XXXXXXXX
    format Daraja expects."""
    digits = "".join(ch for ch in phone if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        return "254" + digits[1:]
    if digits.startswith("254"):
        return digits
    if digits.startswith("7") or digits.startswith("1"):
        return "254" + digits
    return digits


def stk_push(phone, amount, account_reference, description="Order payment"):
    """Trigger an STK push prompt on the customer's phone.
    Returns the Daraja response dict, which includes CheckoutRequestID —
    store this so the async callback can be matched back to the order."""
    if not is_configured():
        raise MpesaError(
            "M-Pesa is not fully configured. Set MPESA_CONSUMER_KEY, "
            "MPESA_CONSUMER_SECRET, MPESA_PASSKEY and MPESA_CALLBACK_URL."
        )

    token = _get_access_token()
    password, timestamp = _password_and_timestamp()
    normalized_phone = normalize_phone(phone)

    payload = {
        "BusinessShortCode": SHORTCODE,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": "CustomerPayBillOnline",
        "Amount": int(round(amount)),  # Daraja sandbox requires whole numbers
        "PartyA": normalized_phone,
        "PartyB": SHORTCODE,
        "PhoneNumber": normalized_phone,
        "CallBackURL": CALLBACK_URL,
        "AccountReference": account_reference[:12],
        "TransactionDesc": description[:13],
    }

    try:
        resp = requests.post(
            f"{BASE_URL}/mpesa/stkpush/v1/processrequest",
            json=payload,
            headers={"Authorization": f"Bearer {token}"},
            timeout=20,
        )
    except requests.RequestException as exc:
        raise MpesaError(f"Could not reach M-Pesa: {exc}") from exc

    try:
        data = resp.json()
    except ValueError as exc:
        raise MpesaError("M-Pesa returned an unexpected response.") from exc

    if resp.status_code != 200 or data.get("ResponseCode") not in (0, "0"):
        raise MpesaError(data.get("errorMessage") or data.get("ResponseDescription") or "STK push failed")
    return data


def parse_callback(payload):
    """Parse the JSON body Safaricom POSTs to MPESA_CALLBACK_URL after the
    customer accepts or cancels the STK push prompt.

    Returns a dict: {checkout_request_id, success, receipt, amount, phone, result_desc}
    """
    body = payload.get("Body", {})
    stk = body.get("stkCallback", {})
    checkout_request_id = stk.get("CheckoutRequestID")
    result_code = stk.get("ResultCode")
    result_desc = stk.get("ResultDesc", "")
    success = result_code == 0

    receipt, amount, phone = None, None, None
    if success:
        items = stk.get("CallbackMetadata", {}).get("Item", [])
        values = {i.get("Name"): i.get("Value") for i in items}
        receipt = values.get("MpesaReceiptNumber")
        amount = values.get("Amount")
        phone = values.get("PhoneNumber")

    return {
        "checkout_request_id": checkout_request_id,
        "success": success,
        "receipt": receipt,
        "amount": amount,
        "phone": phone,
        "result_desc": result_desc,
    }
