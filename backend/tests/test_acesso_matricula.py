"""Acesso de funcionário pela matrícula, criado na ficha da pessoa (sem e-mail).

Só dados fictícios. Quem cria: admin, gerente ou DP da loja da pessoa. O acesso é sempre do papel Funcionário.
"""

from sqlalchemy import select

from app.models import Role
from app.models.audit import AuditEvent
from app.models.user import User
from tests.conftest import auth, login, make_user
from tests.test_workforce_schedule import esc  # noqa: F401  (fixture reaproveitada)

SENHA = "senha-do-funcionario-1"


def _acesso(client, pessoa, h, **corpo):
    return client.post(f"/api/v1/workforce/employees/{pessoa}/access", json=corpo, headers=h)


def _muda(client, pessoa, h, **corpo):
    return client.patch(f"/api/v1/workforce/employees/{pessoa}/access", json=corpo, headers=h)


def test_gerente_cria_acesso_pela_matricula_e_funcionario_entra(client, esc, db):  # noqa: F811
    hg = auth(client, "gerente.a1@a.com")
    p0, p1 = esc["p"][0], esc["p"][1]
    r = _acesso(client, p0, hg, username="A1234", password=SENHA)
    assert r.status_code == 201, r.text
    ficha = r.json()
    assert ficha["payroll_code"] == "A1234"
    assert ficha["access"]["username"] == "a1234" and ficha["access"]["email"] is None
    assert ficha["access"]["role"] == "employee" and ficha["access"]["is_active"] is True
    novo = db.scalar(select(User).where(User.username == "a1234"))
    assert novo.store_id == esc["sid"] or str(novo.store_id) == str(esc["sid"])

    # Entra com a matrícula (maiúscula, minúscula ou com espaços), nunca com senha errada.
    for digitado in ("A1234", "a1234", " A1234 "):
        assert login(client, digitado, SENHA).status_code == 200, digitado
    assert login(client, "A1234", "senha-errada-123").status_code == 401
    hf = {"Authorization": f"Bearer {login(client, 'A1234', SENHA).json()['access_token']}"}
    minha = client.get("/api/v1/workforce/me/schedule", headers=hf)
    assert minha.status_code == 200 and minha.json()["linked"] is True
    assert client.get("/api/v1/users", headers=hf).status_code == 403
    assert _acesso(client, p1, hf, username="999", password=SENHA).status_code == 403

    # Sem acesso em dobro nem matrícula repetida.
    assert _acesso(client, p0, hg, username="A1234", password=SENHA).status_code == 409
    assert _acesso(client, p1, hg, username="a1234", password=SENHA).status_code == 409
    # Quem já tem código na folha usa o mesmo.
    h = esc["h"]
    assert client.patch(f"/api/v1/workforce/employees/{p1}", json={"payroll_code": "77"}, headers=h).status_code == 200
    r = _acesso(client, p1, hg, username="88", password=SENHA)
    assert r.status_code == 409 and "77" in r.json()["detail"]
    assert _acesso(client, p1, hg, username="77", password=SENHA).status_code == 201

    # O registro de auditoria não guarda a senha.
    for ev in db.scalars(select(AuditEvent)):
        assert SENHA not in str(ev.details)


def test_nova_senha_e_bloquear_acesso(client, esc, db):  # noqa: F811
    hg = auth(client, "gerente.a1@a.com")
    p0 = esc["p"][0]
    assert _acesso(client, p0, hg, username="500", password=SENHA).status_code == 201
    nova = "outra-senha-do-func-2"
    assert login(client, "500", SENHA).status_code == 200  # aparelho conectado com a senha antiga
    r = _muda(client, p0, hg, password=nova)
    assert r.status_code == 200, r.text
    assert client.post("/api/v1/auth/refresh").status_code == 401  # senha nova derruba o aparelho antigo
    assert login(client, "500", SENHA).status_code == 401
    assert login(client, "500", nova).status_code == 200

    # O aparelho que já estava conectado (cookie de renovação) sai quando o acesso é bloqueado.
    assert client.post("/api/v1/auth/refresh").status_code == 200
    r = _muda(client, p0, hg, is_active=False)
    assert r.status_code == 200 and r.json()["access"]["is_active"] is False
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert login(client, "500", nova).status_code == 401
    assert _muda(client, p0, hg, is_active=True).status_code == 200
    assert login(client, "500", nova).status_code == 200

    # Pela ficha só se mexe em acesso de Funcionário: o de um gerente ligado à pessoa muda em Configuração.
    p2 = esc["p"][2]
    gerente = db.scalar(select(User).where(User.email == "gerente.a1@a.com"))
    r = client.put(f"/api/v1/workforce/employees/{p2}/user", json={"user_id": str(gerente.id)}, headers=esc["h"])
    assert r.status_code == 200, r.text
    r = _muda(client, p2, hg, password=nova)
    assert r.status_code == 409
    assert login(client, "gerente.a1@a.com", nova).status_code == 401
    # Pessoa sem acesso: nada para mudar.
    assert _muda(client, esc["p"][1], hg, password=nova).status_code == 404


def test_quem_pode_criar_acesso(client, esc, world, db):  # noqa: F811
    p0 = esc["p"][0]
    make_user(db, world["org_a"], "gerente.a2@a.com", Role.MANAGER, world["store_a2"])
    make_user(db, world["org_a"], "dp.a1@a.com", Role.HR, world["store_a1"])
    corpo = {"username": "321", "password": SENHA}
    assert _acesso(client, p0, auth(client, "auditor@a.com"), **corpo).status_code == 403
    assert _acesso(client, p0, auth(client, "op@a.com"), **corpo).status_code == 403
    # Gerente de outra loja e admin de outra organização nem enxergam a pessoa.
    assert _acesso(client, p0, auth(client, "gerente.a2@a.com"), **corpo).status_code == 404
    assert _acesso(client, p0, auth(client, "admin@b.com"), **corpo).status_code == 404
    # Senha curta e matrícula com símbolo são recusadas.
    hdp = auth(client, "dp.a1@a.com")
    assert _acesso(client, p0, hdp, username="321", password="curta").status_code == 422
    assert _acesso(client, p0, hdp, username="a@b", password=SENHA).status_code == 422
    assert _acesso(client, p0, hdp, **corpo).status_code == 201
    assert db.scalar(select(User).where(User.username == "321")).role == Role.EMPLOYEE


def test_login_por_email_continua_igual(client, world):
    assert login(client, "admin@a.com").status_code == 200
    assert login(client, "ADMIN@A.COM").status_code == 200
    assert login(client, "admin").status_code == 401
    assert login(client, "   ", "x").status_code in (401, 422)
