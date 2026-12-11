from conftest import *  # noqa
from test_core import sale


def ask(client, h, q):
    return client.post("/api/assistant/ask", headers=h, json={"question": q})


def test_intents_answer_from_store_data(client, owner):
    r = ask(client, owner, "Which medicines are expiring in 90 days?").json()
    assert r["intent"] == "expiring" and r["generated_by"] == "rules (no AI model)" and isinstance(r["data"], list)
    assert ask(client, owner, "what is running low").json()["intent"] == "low"
    assert ask(client, owner, "top selling medicines").json()["intent"] == "top"
    assert ask(client, owner, "how are sales today?").json()["intent"] == "sales_today"
    assert ask(client, owner, "what should I reorder").json()["intent"] == "reorder"


def test_alternative_uses_composition_match_only(client, owner):
    r = ask(client, owner, "cheaper alternative for Febrinil 650 Tablet").json()
    assert r["intent"] == "alternatives"
    for a in r["data"]:
        assert "Paracetamol" in a["composition"] or "paracetamol" in a["composition"].lower()
        assert a["name"] != "Febrinil 650 Tablet"


def test_info_flags_synthetic_and_unknown_medicine_not_guessed(client, owner):
    r = ask(client, owner, "composition of Febrinil 650 Tablet").json()
    assert "SYNTHETIC DEMO DATA" in r["answer"] and "not medical advice" in r["answer"]
    u = ask(client, owner, "composition of Zzqxvvwy").json()
    assert "could not identify" in u["answer"] and u["data"] == []


def test_unrecognised_question_returns_menu_not_a_guess(client, owner):
    r = ask(client, owner, "should I take this with alcohol?").json()
    assert r["intent"] is None and r["suggestions"] and r["data"] == []


def test_permission_aware_and_plan_gated(client, owner, billing, admin):
    assert "does not have access" in ask(client, billing, "how are sales today").json()["answer"]
    assert ask(client, billing, "do we have Febrinil 650 Tablet in stock").json()["allowed"] is True
    tid = client.get("/api/auth/me", headers=owner).json()["tenant_id"]
    client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "professional"})
    try:
        assert ask(client, owner, "what is running low").status_code == 403
    finally:
        client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "enterprise"})
    assert client.post("/api/assistant/ask", headers=owner, json={"question": "x"}).status_code == 422
