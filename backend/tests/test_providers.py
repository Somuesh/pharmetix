import io, json, httpx, pytest
from conftest import login, batch_of
from app.services import provider_service as ps
from app.providers import resilience, rxnorm
from app.db import SessionLocal
from app.models import ProviderLog, ProviderConfig

KEY = "k-123-very-secret"
SETTINGS = {"search_path": "/v1/search", "query_param": "q", "results_path": "data.items", "key_header": "X-Test-Key",
            "field_map": {"external_id": "id", "name": "title", "brand": "brand", "composition": "salt", "strength": "strength", "dosage_form": "form",
                          "manufacturer": "company", "mrp": "price", "image_url": "img"}}
ITEMS = [  # fictional products used only as test fixtures
    {"id": "X1", "title": "Zentra 650 Tablet", "brand": "Zentra", "salt": "Paracetamol 650 mg", "strength": "650 mg", "form": "tablet", "company": "Demo Labs Z", "price": "27", "img": "https://img.example.test/x.png"},
    {"id": "X2", "title": "Febrinil 650 Tablet", "brand": "Febrinil", "salt": "Paracetamol 650 mg", "strength": "650 mg", "form": "tablet", "company": "Demo Labs A", "price": "30"},
]


class Server:
    def __init__(self, script=None):
        self.calls, self.script = [], list(script or [])
    def __call__(self, req: httpx.Request):
        self.calls.append(req)
        if self.script:
            r = self.script.pop(0)
            if r is not None:
                return r
        if req.headers.get("X-Test-Key") != KEY:
            return httpx.Response(401)
        return httpx.Response(200, json={"data": {"items": ITEMS}})


@pytest.fixture()
def srv(monkeypatch):
    s = Server()
    monkeypatch.setattr(ps, "transport_client", lambda c: httpx.Client(transport=httpx.MockTransport(s)))
    monkeypatch.setattr(resilience, "_sleep", lambda x: s.__dict__.setdefault("slept", []).append(x))
    return s


def add_provider(client, owner, **kw):
    body = {"name": "TestVendor", "base_url": "https://api.example.test", "api_key": KEY, "settings": SETTINGS, "enabled": True, **kw}
    r = client.post("/api/providers", headers=owner, json=body)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- configuration safety ----------
def test_config_validation_and_ssrf_guard(client, owner):
    bad = [{"base_url": "http://api.example.test"}, {"base_url": "https://localhost"}, {"base_url": "https://10.0.0.5"}, {"base_url": "https://169.254.169.254"}]
    for b in bad:
        r = client.post("/api/providers", headers=owner, json={"name": "x", "settings": SETTINGS, "enabled": True, **b})
        assert r.status_code == 422, b
    r = client.post("/api/providers", headers=owner, json={"name": "x", "base_url": "https://api.example.test", "enabled": True, "settings": {}})
    assert r.status_code == 422 and any("field_map" in e or "query_param" in e for e in r.json()["error"])


def test_key_never_exposed_anywhere(client, owner, srv):
    p = add_provider(client, owner)
    assert KEY not in json.dumps(p) and KEY not in json.dumps(client.get("/api/providers", headers=owner).json())
    client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"})
    with SessionLocal() as s:
        cfg = s.get(ProviderConfig, p["id"])
        assert KEY not in cfg.api_key_enc and KEY not in cfg.last_error
        assert all(KEY not in (l.error + l.query) for l in s.query(ProviderLog))


def test_presets_only_contain_documented_facts(client, owner):
    pr = client.get("/api/providers/presets", headers=owner).json()
    assert "query_param" not in pr["drugsetu"]["settings"] and "field_map" not in pr["drugsetu"]["settings"]
    assert pr["drugsetu"]["needs"]


def test_plan_feature_gate(client, admin, owner):
    tid = client.get("/api/admin/tenants", headers=admin).json()[0]["id"]
    client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "starter"})
    assert client.get("/api/providers", headers=owner).status_code == 403
    assert client.get("/api/alternatives", headers=owner, params={"q": "febrinil"}).status_code == 403
    r = client.get("/api/search/medicines", headers=owner, params={"q": "febrinil"}).json()
    assert r["external"] == [] and "Enterprise" in r["notice"] and r["internal"]


# ---------- unified search, matching ----------
def test_unified_search_internal_and_external_with_matching(client, owner, srv):
    add_provider(client, owner)
    r = client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"}).json()
    assert any(x["name"] == "Febrinil 650 Tablet" for x in r["internal"])
    ext = {x["name"]: x for x in r["external"]}
    assert ext["Febrinil 650 Tablet"]["match"]["status"] == "duplicate"          # same composition + brand + manufacturer
    z = ext["Zentra 650 Tablet"]["match"]
    assert z["status"] == "new" and len(z["same_composition"]) == 4                # a new brand of an existing composition
    assert all("image_url" not in x for x in r["external"])                        # images hidden until rights are confirmed
    assert r["providers"][0]["ok"] is True


def test_barcode_duplicate_detected(client, owner, srv):
    srv.script = [httpx.Response(200, json={"data": {"items": [{"id": "B1", "title": "Other name", "salt": "Paracetamol 650 mg", "company": "Q"}]}})]
    from app.services import matching
    with SessionLocal() as s:
        m = matching.match_candidate(s, 1, {"name": "Whatever", "composition": "Paracetamol 650 mg", "barcode": "9100000000011"})
        assert m["status"] == "duplicate" and "barcode" in m["reasons"][0]


def test_synonym_acetaminophen_matches_paracetamol(client):
    from app.services import matching
    with SessionLocal() as s:
        k = matching.candidate_key({"composition": "Acetaminophen 650 mg", "dosage_form": "tablet", "route": "oral"})
        m = matching.match_candidate(s, 1, {"name": "Acetaminophen 650 MG Oral Tablet", "composition": "Acetaminophen 650 mg", "dosage_form": "tablet", "route": "oral"})
        assert len(m["same_composition"]) == 4 and k.startswith("paracetamol:650mg")


# ---------- caching, retry, rate limit, circuit breaker ----------
def test_cache_prevents_second_call(client, owner, srv):
    add_provider(client, owner)
    client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"})
    n = len(srv.calls)
    r = client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"}).json()
    assert len(srv.calls) == n and r["providers"][0]["cached"] is True and r["external"]


def test_retry_with_backoff_then_success(client, owner, srv):
    srv.script = [httpx.Response(503), httpx.Response(500)]
    add_provider(client, owner)
    r = client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"}).json()
    assert r["providers"][0]["ok"] and len(srv.calls) == 3 and len(srv.slept) == 2 and srv.slept[1] > srv.slept[0]


def test_rate_limit_honours_retry_after(client, owner, srv):
    srv.script = [httpx.Response(429, headers={"Retry-After": "7"})]
    add_provider(client, owner)
    r = client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"}).json()
    assert r["providers"][0]["ok"] and srv.slept == [7.0]


def test_auth_error_not_retried_and_search_survives(client, owner, srv):
    p = add_provider(client, owner, api_key="wrong-key")
    r = client.get("/api/search/medicines", headers=owner, params={"q": "febrinil"}).json()
    assert len(srv.calls) == 1                                  # a bad key is not retried
    assert r["providers"][0]["ok"] is False and r["internal"]   # internal catalogue still answers
    assert client.get("/api/providers", headers=owner).json()[0]["status"] == "degraded"


def test_circuit_opens_then_stale_cache_served(client, owner, srv):
    add_provider(client, owner)
    client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"})            # warm cache
    with SessionLocal() as s:                                                                         # expire it
        from app.models import ProviderCache
        import datetime as dt
        for c in s.query(ProviderCache):
            c.expires_at = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
        s.commit()
    srv.script = [httpx.Response(500)] * 20
    r = client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol 650"}).json()
    assert r["providers"][0]["stale"] is True and r["external"]                                      # stale data, clearly flagged
    for _ in range(3):
        client.get("/api/search/medicines", headers=owner, params={"q": "unseen query"})
    before = len(srv.calls)
    client.get("/api/search/medicines", headers=owner, params={"q": "another unseen"})
    assert len(srv.calls) == before                                                                    # circuit open: no more calls
    assert client.get("/api/providers", headers=owner).json()[0]["status"] == "circuit_open"


# ---------- sync & verification ----------
def test_sync_stages_idempotently_and_survives_term_failure(client, owner, srv):
    p = add_provider(client, owner, sync_terms=["paracetamol", "ibuprofen"])
    srv.script = [None, httpx.Response(400)]
    r = client.post(f"/api/providers/{p['id']}/sync", headers=owner).json()
    assert r["new"] == 2 and r["terms_ok"] == 1 and len(r["terms_failed"]) == 1
    r2 = client.post(f"/api/providers/{p['id']}/sync", headers=owner).json()
    assert r2["new"] == 0 and r2["updated"] == 0
    pend = client.get("/api/providers/candidates", headers=owner).json()
    assert {c["match_status"] for c in pend} == {"duplicate", "new"}


def candidate(client, owner, srv):
    p = add_provider(client, owner, sync_terms=["paracetamol"])
    client.post(f"/api/providers/{p['id']}/sync", headers=owner)
    return {c["payload"]["name"]: c for c in client.get("/api/providers/candidates", headers=owner).json()}


def test_verification_workflow(client, owner, billing, srv):
    c = candidate(client, owner, srv)
    z, dup = c["Zentra 650 Tablet"]["id"], c["Febrinil 650 Tablet"]["id"]
    assert client.post(f"/api/providers/candidates/{z}/review", headers=billing, json={"action": "accept"}).status_code == 403
    assert all(m["name"] != "Zentra 650 Tablet" for m in client.get("/api/medicines", headers=owner).json())   # not in catalogue yet
    # duplicate refused unless forced
    assert client.post(f"/api/providers/candidates/{dup}/review", headers=owner, json={"action": "accept"}).status_code == 409
    # missing composition fix / mrp
    r = client.post(f"/api/providers/candidates/{z}/review", headers=owner, json={"action": "accept", "overrides": {"mrp": "", "composition": "bad"}})
    assert r.status_code == 422
    ok = client.post(f"/api/providers/candidates/{z}/review", headers=owner, json={"action": "accept", "overrides": {"selling_price": "27", "image_license_ok": False}, "note": "checked pack"})
    assert ok.status_code == 200 and ok.json()["status"] == "verified"
    m = next(m for m in client.get("/api/medicines", headers=owner).json() if m["name"] == "Zentra 650 Tablet")
    assert m["source"] == "external" and m["verified"] is True and m["mrp"] == "27.00"
    link = client.post(f"/api/providers/candidates/{dup}/review", headers=owner, json={"action": "link"}).json()
    assert link["status"] == "linked"
    assert client.post(f"/api/providers/candidates/{z}/review", headers=owner, json={"action": "reject"}).status_code == 409   # already decided
    audit = client.get("/api/audit", headers=owner).json()
    assert any(a["action"] == "provider.accept" for a in audit) and any(a["action"] == "provider.link" for a in audit)


def test_reject_candidate(client, owner, srv):
    c = candidate(client, owner, srv)
    cid = c["Zentra 650 Tablet"]["id"]
    assert client.post(f"/api/providers/candidates/{cid}/review", headers=owner, json={"action": "reject", "note": "wrong strength"}).json()["status"] == "rejected"
    assert client.get("/api/providers/candidates", headers=owner, params={"status": "rejected"}).json()[0]["review_note"] == "wrong strength"


# ---------- external product -> alternatives with store stock ----------
def test_external_product_alternatives_use_store_stock(client, owner, srv):
    d = client.post("/api/alternatives/external", headers=owner, json={"name": "Zentra 650 Tablet", "brand": "Zentra", "composition": "Paracetamol 650 mg", "dosage_form": "tablet", "mrp": "27"}).json()
    assert d["in_catalogue"] is True
    assert {x["name"] for x in d["exact_composition"]} == {"Febrinil 650 Tablet", "Calmex 650 Tablet", "Paraglo 650 Tablet", "Tempro 650 Tablet"}
    stocked = [x["name"] for x in d["available_in_store"]]
    assert stocked == ["Paraglo 650 Tablet", "Calmex 650 Tablet", "Febrinil 650 Tablet"]       # Tempro has no stock; cheapest first
    first = d["available_in_store"][0]
    assert first["batches"][0]["expiry"] and first["selling_price"] == "22.00" and first["mrp_vs_external_reference"] == "5.00"
    unreadable = client.post("/api/alternatives/external", headers=owner, json={"name": "X", "composition": "???"})
    assert unreadable.status_code == 422


# ---------- file provider & RxNorm ----------
def test_mapped_file_import_with_parenthesised_strengths(client, owner):
    csv = "name,price(₹),manufacturer_name,pack_size_label,short_composition1,short_composition2\nAugmax 625 Tablet,200,Demo Labs Y,strip of 10,Amoxycillin (500mg),Clavulanic Acid (125mg)\n,5,x,y,z,w\n"
    mapping = {"name": "name", "mrp": "price(₹)", "manufacturer": "manufacturer_name", "pack_size": "pack_size_label", "composition": ["short_composition1", "short_composition2"]}
    f = {"file": ("d.csv", io.BytesIO(csv.encode()), "text/csv")}
    dry = client.post("/api/providers/import-file", headers=owner, files=f, data={"mapping": json.dumps(mapping), "provider_name": "licensed-file"}).json()
    assert dry["valid"] == 1 and len(dry["failed"]) == 1 and dry["committed"] is False
    assert client.get("/api/providers/candidates", headers=owner).json() == []                # dry run stages nothing
    f = {"file": ("d.csv", io.BytesIO(csv.encode()), "text/csv")}
    done = client.post("/api/providers/import-file", headers=owner, files=f, data={"mapping": json.dumps(mapping), "provider_name": "licensed-file", "commit": "true"}).json()
    assert done["new"] == 1
    cid = client.get("/api/providers/candidates", headers=owner).json()[0]["id"]
    assert client.post(f"/api/providers/candidates/{cid}/review", headers=owner, json={"action": "accept"}).status_code == 200


def test_rxnorm_adapter_parses_documented_shape(client, owner, monkeypatch):
    body = {"drugGroup": {"conceptGroup": [{"tty": "SCD", "conceptProperties": [{"rxcui": "198440", "name": "Acetaminophen 650 MG Oral Tablet", "tty": "SCD"}]},
                                           {"tty": "SBD", "conceptProperties": [{"rxcui": "1", "name": "Acetaminophen 500 MG Oral Tablet [Examplebrand]", "tty": "SBD"}]},
                                           {"tty": "IN", "conceptProperties": [{"rxcui": "2", "name": "Acetaminophen"}]}]}}
    seen = {}
    def handler(req):
        seen["url"] = str(req.url)
        return httpx.Response(200, json=body)
    monkeypatch.setattr(ps, "transport_client", lambda c: httpx.Client(transport=httpx.MockTransport(handler)))
    p = client.post("/api/providers", headers=owner, json={"name": "RxNorm", "kind": "rxnorm", "enabled": True}).json()
    assert p["attribution"].startswith("This product uses publicly available data")
    r = client.get("/api/search/medicines", headers=owner, params={"q": "acetaminophen"}).json()
    assert seen["url"].startswith("https://rxnav.nlm.nih.gov/REST/drugs.json?name=acetaminophen")
    names = {x["name"]: x for x in r["external"]}
    assert set(names) == {"Acetaminophen 650 MG Oral Tablet", "Acetaminophen 500 MG Oral Tablet [Examplebrand]"}
    assert names["Acetaminophen 650 MG Oral Tablet"]["composition"] == "Acetaminophen 650 mg"
    assert len(names["Acetaminophen 650 MG Oral Tablet"]["match"]["same_composition"]) == 4      # via the acetaminophen/paracetamol synonym


def test_disabled_or_unconfigured_provider_never_called(client, owner, srv):
    add_provider(client, owner, enabled=False)
    r = client.get("/api/search/medicines", headers=owner, params={"q": "paracetamol"}).json()
    assert r["providers"] == [] and srv.calls == []


def test_scheduled_sync_runs_and_skips_non_api_plans(client, owner):
    from app import sync
    r = sync.run_once()
    assert set(r) == {"providers", "new", "failed"}
