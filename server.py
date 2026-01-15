import stripe
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///reviewguard_admin.db'
stripe.api_key = "prod_TnWZmhsACIMowR" # Reemplazar con tu Secret Key de Stripe
db = SQLAlchemy(app)

class Device(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    license_key = db.Column(db.String(100), nullable=False)
    hwid = db.Column(db.String(100), nullable=False)

class LicenseControl(db.Model):
    license_key = db.Column(db.String(100), primary_key=True)
    last_reset_date = db.Column(db.DateTime, default=datetime.utcnow)

with app.app_context():
    db.create_all()

@app.route('/check_access', methods=['POST'])
def check_access():
    data = request.json
    license_key = data.get('license_key')
    hwid = data.get('hwid')

    try:
        # 1. Validar Suscripción en Stripe
        sub = stripe.Subscription.retrieve(license_key)
        if sub.status in ['past_due', 'unpaid']:
            session = stripe.billing_portal.Session.create(customer=sub.customer, return_url="https://azteya.tech")
            return jsonify({"access": "denied", "reason": "payment_issue", "portal_url": session.url})
        elif sub.status != 'active' and sub.status != 'trialing':
            return jsonify({"access": "denied", "reason": "canceled"})

        # 2. Validar Límite de Dispositivos (Max 2)
        devices = Device.query.filter_by(license_key=license_key).all()
        if hwid in [d.hwid for d in devices]:
            return jsonify({"access": "granted"})
        
        if len(devices) >= 2:
            return jsonify({"access": "denied", "reason": "device_limit_reached"})

        # Registrar nuevo dispositivo si hay cupo
        db.session.add(Device(license_key=license_key, hwid=hwid))
        db.session.commit()
        return jsonify({"access": "granted"})
    except Exception as e:
        return jsonify({"access": "error", "msg": str(e)}), 500

@app.route('/reset_devices', methods=['POST'])
def reset_devices():
    license_key = request.json.get('license_key')
    control = LicenseControl.query.get(license_key)
    now = datetime.utcnow()

    if control and (now - control.last_reset_date).days < 180:
        days_left = 180 - (now - control.last_reset_date).days
        return jsonify({"success": False, "message": f"Security Policy: Wait {days_left} more days to reset."})

    if not control:
        db.session.add(LicenseControl(license_key=license_key, last_reset_date=now))
    else:
        control.last_reset_date = now

    Device.query.filter_by(license_key=license_key).delete()
    db.session.commit()
    return jsonify({"success": True})

if __name__ == '__main__':
    app.run(port=5000)