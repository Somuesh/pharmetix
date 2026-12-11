"""Demo data. Everything here is SYNTHETIC: fictional brand names, illustrative prices, demo interaction rules.
Replace with verified medicine data (import or licensed provider) before real use."""
import datetime as dt
from decimal import Decimal as D
from sqlalchemy.orm import Session
from .models import Plan, Tenant, Branch, User, Supplier, Batch, Customer, InteractionRule
from .security import hash_password
from .services import catalog, ledger

DEMO_PASSWORD = "Demo@12345!"

MEDS = [
 # name, brand, composition, strength, form, mfr, class, mrp, cost, rx, barcode, pack, rx
 ("Febrinil 650 Tablet", "Febrinil", "Paracetamol 650 mg", "650 mg", "tablet", "Demo Labs A", "analgesic-antipyretic", 30, 21, "OTC", "9100000000011", "Strip of 15"),
 ("Calmex 650 Tablet", "Calmex", "Paracetamol 650 mg", "650 mg", "tablet", "Demo Labs B", "analgesic-antipyretic", 25, 16, "OTC", "9100000000028", "Strip of 15"),
 ("Paraglo 650 Tablet", "Paraglo", "Paracetamol 650 mg", "650 mg", "tablet", "Demo Labs C", "analgesic-antipyretic", 22, 14, "OTC", "9100000000035", "Strip of 15"),
 ("Tempro 650 Tablet", "Tempro", "Paracetamol 650 mg", "650 mg", "tablet", "Demo Labs D", "analgesic-antipyretic", 20, 12, "OTC", "9100000000042", "Strip of 15"),
 ("Febrinil 500 Tablet", "Febrinil", "Paracetamol 500 mg", "500 mg", "tablet", "Demo Labs A", "analgesic-antipyretic", 18, 11, "OTC", "9100000000059", "Strip of 15"),
 ("Brufex 400 Tablet", "Brufex", "Ibuprofen 400 mg", "400 mg", "tablet", "Demo Labs B", "nsaid", 24, 15, "OTC", "9100000000066", "Strip of 10"),
 ("Dolofen 50 Tablet", "Dolofen", "Diclofenac 50 mg", "50 mg", "tablet", "Demo Labs C", "nsaid", 31, 19, "H", "9100000000073", "Strip of 10"),
 ("Aspiron 75 Tablet", "Aspiron", "Aspirin 75 mg", "75 mg", "tablet", "Demo Labs A", "antiplatelet", 9.5, 5, "OTC", "9100000000080", "Strip of 14"),
 ("Azimed 500 Tablet", "Azimed", "Azithromycin 500 mg", "500 mg", "tablet", "Demo Labs D", "antibiotic-macrolide", 98, 70, "H", "9100000000097", "Strip of 3"),
 ("Cetrin 10 Tablet", "Cetrin", "Cetirizine 10 mg", "10 mg", "tablet", "Demo Labs B", "antihistamine", 18, 10, "OTC", "9100000000103", "Strip of 10"),
 ("Glucomet 500 Tablet", "Glucomet", "Metformin 500 mg", "500 mg", "tablet", "Demo Labs C", "antidiabetic", 32, 19, "H", "9100000000110", "Strip of 15"),
 ("Amoxil-D 500 Capsule", "Amoxil-D", "Amoxicillin 500 mg", "500 mg", "capsule", "Demo Labs A", "antibiotic-penicillin", 85, 58, "H", "9100000000127", "Strip of 10"),
]
RULES = [("paracetamol", "azithromycin", "High", "May increase liver risk when taken together."),
         ("ibuprofen", "aspirin", "Moderate", "NSAID with aspirin may raise stomach irritation and bleeding risk."),
         ("diclofenac", "aspirin", "Moderate", "NSAID with aspirin may raise stomach irritation and bleeding risk.")]


def seed(db: Session):
    if db.query(Plan).count():
        return
    plans = [Plan(code="starter", name="Starter", price_inr_month=D(999), max_branches=1, features={"billing": True, "inventory": True, "reports": True}),
             Plan(code="professional", name="Professional", price_inr_month=D(2499), max_branches=1, features={"billing": True, "inventory": True, "reports": True, "purchase": True, "patients": True, "accounting": True, "alternatives": True}),
             Plan(code="enterprise", name="Enterprise", price_inr_month=D(7999), max_branches=25, features={"billing": True, "inventory": True, "reports": True, "purchase": True, "patients": True, "accounting": True, "alternatives": True, "multi_branch": True, "ai": True, "api": True})]
    db.add_all(plans); db.flush()
    db.add(User(email="admin@pharmetix.local", name="Platform Admin", password_hash=hash_password(DEMO_PASSWORD), role="platform_admin"))
    for a, b, sev, text in RULES:
        db.add(InteractionRule(a=a, b=b, severity=sev, text=text, source="Pharmetix demo ruleset (synthetic)", version="demo-0.1"))
    t = Tenant(name="Demo Pharmacy (sample data)", plan_id=plans[2].id, status="active", gstin="", drug_licence="DEMO-ONLY")
    db.add(t); db.flush()
    br = Branch(tenant_id=t.id, name="Main Store"); db.add(br); db.flush()
    for email, name, role in [("owner@demo.local", "Demo Owner", "owner"), ("pharmacist@demo.local", "Demo Pharmacist", "pharmacist"),
                              ("billing@demo.local", "Demo Billing", "billing"), ("inventory@demo.local", "Demo Inventory", "inventory"), ("accountant@demo.local", "Demo Accountant", "accountant")]:
        db.add(User(tenant_id=t.id, email=email, name=name, password_hash=hash_password(DEMO_PASSWORD), role=role))
    sup = Supplier(tenant_id=t.id, name="Demo Distributors"); db.add(sup); db.flush()
    stock = {0: (120, 12), 1: (40, 14), 2: (8, 10), 3: (0, 0), 4: (60, 8), 5: (90, 9), 6: (30, 9), 7: (200, 14), 8: (25, 11), 9: (70, 12), 10: (50, 6), 11: (35, 9)}
    for i, (name, brand, comp, strength, form, mfr, cls, mrp, cost, rx, bc, pack) in enumerate(MEDS):
        m = catalog.create_medicine(db, t.id, dict(name=name, brand=brand, composition=comp, strength=strength, dosage_form=form, manufacturer=mfr,
                                                   therapeutic_class=cls, mrp=D(str(mrp)), purchase_price=D(str(cost)), selling_price=D(str(mrp)), rx_class=rx,
                                                   barcode=bc, pack_size=pack, category="capsules" if form == "capsule" else "tablets"), source="demo")
        qty, months = stock[i]
        if qty:
            b = Batch(tenant_id=t.id, branch_id=br.id, medicine_id=m.id, batch_no=f"B{100 + i}", expiry_date=dt.date.today() + dt.timedelta(days=30 * months),
                      mrp=D(str(mrp)), purchase_rate=D(str(cost)), supplier_id=sup.id, purchase_ref="OPENING")
            db.add(b); db.flush()
            ledger.move(db, tenant_id=t.id, batch=b, qty=qty, reason="opening", ref_type="seed")
    db.add(Customer(tenant_id=t.id, name="Meena Shah (demo)", phone="90000 10002", allergies=["penicillin"]))
    db.add(Customer(tenant_id=t.id, name="Ramesh Patel (demo)", phone="90000 10001", allergies=[]))
    db.commit()


if __name__ == "__main__":
    from .db import SessionLocal
    with SessionLocal() as s:
        seed(s)
    print("Seeded. Demo logins use password:", DEMO_PASSWORD)
