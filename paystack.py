import os
import requests
import hashlib
import hmac
import json

PAYSTACK_SECRET = os.environ.get('PAYSTACK_SECRET_KEY', '')
PAYSTACK_PUBLIC = os.environ.get('PAYSTACK_PUBLIC_KEY', '')

def paystack_request(method, path, data=None):
    if not PAYSTACK_SECRET:
        return {"status": False, "message": "Paystack secret key not configured"}
    url = f"https://api.paystack.co{path}"
    headers = {
        "Authorization": f"Bearer {PAYSTACK_SECRET}",
        "Content-Type": "application/json"
    }
    try:
        if method == "GET":
            r = requests.get(url, headers=headers, timeout=30)
        else:
            r = requests.post(url, headers=headers, json=data, timeout=30)
        return r.json()
    except Exception as e:
        return {"status": False, "message": str(e)}

def initialize_payment(email, amount_naira, metadata=None):
    amount_kobo = int(amount_naira * 100)
    payload = {
        "email": email,
        "amount": amount_kobo,
        "currency": "NGN",
        "metadata": metadata or {}
    }
    return paystack_request("POST", "/transaction/initialize", payload)

def verify_payment(reference):
    return paystack_request("GET", f"/transaction/verify/{reference}")

def create_transfer_recipient(name, account_number, bank_code):
    payload = {
        "type": "nuban",
        "name": name,
        "account_number": account_number,
        "bank_code": bank_code,
        "currency": "NGN"
    }
    return paystack_request("POST", "/transferrecipient", payload)

def initiate_transfer(amount_naira, recipient_code, reason="Withdrawal"):
    amount_kobo = int(amount_naira * 100)
    payload = {
        "source": "balance",
        "amount": amount_kobo,
        "recipient": recipient_code,
        "reason": reason
    }
    return paystack_request("POST", "/transfer", payload)
