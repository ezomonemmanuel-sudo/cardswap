# CardSwap – Gift Card Trading Platform

Gift card trading platform with user accounts, wallet, and order tracking.

## Features
- User registration & login
- Personal Naira wallet
- Sell gift cards (order creation)
- Order tracking
- Withdrawal requests
- Admin verification simulation (credits wallet on approval)
- Rate calculator

## Run locally
```bash
pip install -r requirements.txt
python app.py
```
Open http://localhost:5000

## Deploy
Works on Railway, Render, Fly.io, or any VPS.  
Set `SECRET_KEY` environment variable in production.

**This is still a demonstration.**  
Real payment processing (Paystack/Flutterwave), live gift-card verification, and compliance are not included.
