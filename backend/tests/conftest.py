import os, tempfile
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["JWT_SECRET"] = "test-secret-test-secret-test-secret-123"
from cryptography.fernet import Fernet
os.environ["FIELD_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
import pytest
from fastapi.testclient import TestClient
from app.db import engine, SessionLocal
from app.models import Base
from app.main import app
from app.seed import seed, DEMO_PASSWORD


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine); Base.metadata.create_all(engine)
    with SessionLocal() as s:
        seed(s)
    return TestClient(app)


def login(client, email):
    r = client.post("/api/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


@pytest.fixture()
def owner(client): return login(client, "owner@demo.local")
@pytest.fixture()
def pharmacist(client): return login(client, "pharmacist@demo.local")
@pytest.fixture()
def billing(client): return login(client, "billing@demo.local")
@pytest.fixture()
def admin(client): return login(client, "admin@pharmetix.local")


def batch_of(client, h, name):
    inv = client.get("/api/inventory", headers=h).json()["batches"]
    return next(b for b in inv if b["medicine"] == name)
