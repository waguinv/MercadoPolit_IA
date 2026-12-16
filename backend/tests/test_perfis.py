"""Perfis DP (Departamento Pessoal) e Funcionário.

Só dados fictícios. DP: Escalas e Ponto e Contabilidade, sem estoque; restrito a uma loja, só ela.
Funcionário: só a própria escala, o próprio ponto e o próprio espelho.
"""

from app.models import Role
from app.models.audit import AuditEvent
from tests.conftest import auth, make_user
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_schedule import esc  # noqa: F401  (fixture reaproveitada)

ESTOQUE = (
    "/api/v1/inventory-sessions",
    "/api/v1/receivings",
    "/api/v1/internal-consumptions",
    "/api/v1/stock-losses",
    "/api/v1/supplier-returns",
    "/api/v1/consumption-config",
)


def _ligaveis(client, h):
    r = client.get("/api/v1/workforce/linkable-users", headers=h)
    assert r.status_code == 200, r.text
    return {u["email"]: u for u in r.json()}


def test_funcionario_so_ve_a_propria_escala_e_o_proprio_ponto(client, ponto, world, db, monkeypatch):  # noqa: F811
    org_a, a1 = world["org_a"], world["store_a1"]
    make_user(db, org_a, "func@a.com", Role.EMPLOYEE, a1)
    make_user(db, org_a, "dp@a.com", Role.HR, a1)
    hdp = auth(client, "dp@a.com")
    func = _ligaveis(client, hdp)["func@a.com"]
    assert func["role"] == "employee" and func["linked_employee"] is None
    p1 = ponto["p"][1]
    r = client.put(f"/api/v1/workforce/employees/{p1}/user", json={"user_id": func["id"]}, headers=hdp)
    assert r.status_code == 200, r.text
    assert _ligaveis(client, hdp)["func@a.com"]["linked_employee"] == "Pessoa 1"

    hf = auth(client, "func@a.com")
    minha = client.get("/api/v1/workforce/me/schedule", headers=hf)
    assert minha.status_code == 200 and minha.json()["linked"] is True
    assert client.get("/api/v1/workforce/me/punch-day", headers=hf).status_code == 200
    assert client.get("/api/v1/workforce/me/timesheet", params={"month": "2026-12"}, headers=hf).status_code == 200
    for url in (
        *ESTOQUE,
        "/api/v1/stores",
        f"/api/v1/stores/{a1.id}",
        f"{ponto['url']}/employees",
        f"{ponto['url']}/day",
        "/api/v1/workforce/linkable-users",
        "/api/v1/users",
        "/api/v1/accounting/dashboard",
        "/api/v1/assistant/status",
    ):
        assert client.get(url, headers=hf).status_code == 403, url
    r = client.put(f"/api/v1/workforce/employees/{p1}/user", json={"user_id": None}, headers=hf)
    assert r.status_code == 403
    # Marca o próprio ponto (Pessoa 1 entra às 12:12 na quinta, 17/12).
    relogio(monkeypatch, "2026-12-17 12:10")
    r = client.post("/api/v1/workforce/me/punches",
                    json={"kind": "entrada", "client_request_id": "func-entrada-1"}, headers=hf)
    assert r.status_code == 201, r.text


def test_dp_usa_escalas_ponto_e_contabilidade_sem_estoque(client, ponto, world, db):  # noqa: F811
    org_a, a1, a2 = world["org_a"], world["store_a1"], world["store_a2"]
    make_user(db, org_a, "dp@a.com", Role.HR, a1)
    make_user(db, org_a, "dp.geral@a.com", Role.HR)
    make_user(db, org_a, "func.a2@a.com", Role.EMPLOYEE, a2)
    make_user(db, org_a, "contab@a.com", Role.ACCOUNTANT)
    make_user(db, world["org_b"], "func@b.com", Role.EMPLOYEE)
    hdp, hgeral = auth(client, "dp@a.com"), auth(client, "dp.geral@a.com")

    # Escalas e Ponto da própria loja: lê e grava.
    assert client.get(f"{ponto['url']}/employees", headers=hdp).status_code == 200
    assert client.get(f"{ponto['url']}/day", params={"day": "2026-12-17"}, headers=hdp).status_code == 200
    r = client.post(f"{ponto['url']}/sectors", json={"name": "Açougue"}, headers=hdp)
    assert r.status_code == 201, r.text
    regra = {"key": "intervalo_acima_6h_min", "value": 60, "store_id": str(a1.id), "origin": "clt",
             "reference": "CLT art. 71", "valid_from": "2027-01-01"}
    r = client.post("/api/v1/workforce/rules", json=regra, headers=hdp)
    assert r.status_code == 201, r.text
    assert client.post(f"/api/v1/workforce/rules/{r.json()['id']}/validate", headers=hdp).status_code == 200
    # Restrito à loja A1: regra da organização inteira, outra loja e logins de outra loja ficam de fora.
    assert client.post("/api/v1/workforce/rules", json={**regra, "store_id": None}, headers=hdp).status_code == 404
    assert client.get(f"/api/v1/stores/{a2.id}/workforce/employees", headers=hdp).status_code == 404
    assert [s["code"] for s in client.get("/api/v1/stores", headers=hdp).json()] == ["A1"]
    ligaveis = _ligaveis(client, hdp)
    assert "func.a2@a.com" not in ligaveis and "contab@a.com" not in ligaveis and "func@b.com" not in ligaveis
    ids = {u["email"]: u["id"] for u in client.get("/api/v1/users", headers=ponto["h"]).json()}
    p2 = ponto["p"][2]
    r = client.put(f"/api/v1/workforce/employees/{p2}/user", json={"user_id": ids["func.a2@a.com"]}, headers=hdp)
    assert r.status_code == 404
    r = client.put(f"/api/v1/workforce/employees/{p2}/user", json={"user_id": ids["contab@a.com"]}, headers=hdp)
    assert r.status_code == 404
    # O DP sem loja vê os logins de todas as lojas da organização, nunca os de outra organização.
    geral = _ligaveis(client, hgeral)
    assert "func.a2@a.com" in geral and "func@b.com" not in geral and "contab@a.com" not in geral
    func_b = next(u.id for u in db.query(type(world["admin_b"])).filter_by(email="func@b.com"))
    r = client.put(f"/api/v1/workforce/employees/{p2}/user", json={"user_id": str(func_b)}, headers=hgeral)
    assert r.status_code == 404
    r = client.put(f"/api/v1/workforce/employees/{p2}/user", json={"user_id": ids["func.a2@a.com"]}, headers=hgeral)
    assert r.status_code == 200, r.text

    # Contabilidade e assistente: sim. Estoque, usuários e cadastro de loja: não.
    assert client.get("/api/v1/accounting/dashboard", headers=hdp).status_code == 200
    assert client.get("/api/v1/assistant/status", headers=hdp).status_code == 200
    for url in (*ESTOQUE, "/api/v1/users", f"/api/v1/stores/{a1.id}/locations"):
        assert client.get(url, headers=hdp).status_code == 403, url
    assert client.post("/api/v1/stores", json={"code": "X", "name": "X"}, headers=hdp).status_code == 403
    assert client.put("/api/v1/assistant/settings", json={"enabled": True, "monthly_limit_usd": "1"},
                      headers=hdp).status_code == 403


def test_perfis_antigos_continuam_iguais(client, ponto, world, db):  # noqa: F811
    """Operador continua no estoque; gerente não ganha regras nem ligação de login."""
    hop = auth(client, "op@a.com")
    for url in ESTOQUE[:2]:
        assert client.get(url, headers=hop).status_code == 200, url
    assert client.get("/api/v1/workforce/linkable-users", headers=hop).status_code == 403
    hg = auth(client, "manager@a.com")
    assert client.get("/api/v1/workforce/linkable-users", headers=hg).status_code == 403
    assert client.get("/api/v1/inventory-sessions", headers=hg).status_code == 200


def test_admin_muda_papel_e_loja_de_outro_usuario(client, world, db):
    """Login existente vira Funcionário ou DP sem criar outro; o próprio admin não se rebaixa nem se prende a uma loja."""
    h = auth(client, "admin@a.com")
    ids = {u["email"]: u["id"] for u in client.get("/api/v1/users", headers=h).json()}
    a1, b1 = world["store_a1"], world["store_b1"]
    r = client.patch(f"/api/v1/users/{ids['op@a.com']}", json={"role": "employee"}, headers=h)
    assert r.status_code == 200 and r.json()["role"] == "employee" and r.json()["store_id"] == str(a1.id)
    hop = auth(client, "op@a.com")
    assert client.get("/api/v1/inventory-sessions", headers=hop).status_code == 403
    r = client.patch(f"/api/v1/users/{ids['manager@a.com']}", json={"role": "hr", "store_id": str(a1.id)}, headers=h)
    assert r.status_code == 200 and r.json()["role"] == "hr" and r.json()["store_id"] == str(a1.id)
    # Mandar store_id null volta para todas as lojas; omitir não muda.
    r = client.patch(f"/api/v1/users/{ids['manager@a.com']}", json={"is_active": True}, headers=h)
    assert r.json()["store_id"] == str(a1.id)
    r = client.patch(f"/api/v1/users/{ids['manager@a.com']}", json={"store_id": None}, headers=h)
    assert r.json()["store_id"] is None
    # Loja de outra organização não existe; o próprio admin não muda o próprio papel; DP não muda ninguém.
    r = client.patch(f"/api/v1/users/{ids['op@a.com']}", json={"store_id": str(b1.id)}, headers=h)
    assert r.status_code == 404
    assert client.patch(f"/api/v1/users/{ids['admin@a.com']}", json={"role": "hr"}, headers=h).status_code == 409
    assert client.patch(f"/api/v1/users/{ids['admin@a.com']}", json={"store_id": str(a1.id)},
                        headers=h).status_code == 409
    hdp = auth(client, "manager@a.com")
    assert client.patch(f"/api/v1/users/{ids['op@a.com']}", json={"role": "admin"}, headers=hdp).status_code == 403
    ev = db.query(AuditEvent).filter_by(action="user.updated").all()
    assert any(e.details.get("role") == {"before": "operator", "after": "employee"} for e in ev)
