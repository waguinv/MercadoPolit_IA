"""Etapa 6.4d: pedidos de ajuste do ponto (a própria pessoa pede; o gestor ou o DP decide).

Só dados fictícios ("Pessoa 0", "Pessoa 1"...). O relógio do servidor é controlado pelo teste.
"""

from datetime import UTC, date, datetime
from uuid import UUID

from sqlalchemy import select

from app.models import Role
from app.models.audit import AuditEvent
from app.models.workforce import WfAdjustmentRequest, WfMonthClosing, WfOccurrence, WfPunch
from tests.conftest import auth, make_user
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_schedule import esc  # noqa: F401  (fixture reaproveitada)

ME = "/api/v1/workforce/me/adjustments"
GESTAO = "/api/v1/workforce/adjustments"
MOTIVO = "Esqueci de marcar a entrada, cheguei no horário"


def _pedir(client, h, crid, day="2026-12-17", kind="corrigir_marcacao", punch_kind="entrada", minute=360,
           reason=MOTIVO):
    corpo = {"day": day, "kind": kind, "reason": reason, "client_request_id": crid}
    if kind == "corrigir_marcacao":
        corpo |= {"punch_kind": punch_kind, "minute": minute}
    return client.post(ME, json=corpo, headers=h)


def test_pedido_de_correcao_aprovado_vira_decisao_sem_mudar_a_marcacao(client, ponto, db, monkeypatch):  # noqa: F811
    relogio(monkeypatch, "2026-12-18 10:00")
    hp, hg = ponto["hp"], auth(client, "manager@a.com")
    r = _pedir(client, hp, "ajuste-0001")
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "pendente" and p["can_cancel"] and not p["can_decide"]
    assert p["label"] == "Entrada às 06:00" and p["full_name"] == "Pessoa 0"
    assert _pedir(client, hp, "ajuste-0001").json()["id"] == p["id"]  # reenvio não duplica
    assert _pedir(client, hp, "ajuste-0002").status_code == 409  # igual e ainda pendente
    lista = client.get(GESTAO, params={"status": "pendente"}, headers=hg).json()
    assert [x["id"] for x in lista] == [p["id"]] and lista[0]["can_decide"] and not lista[0]["can_cancel"]

    antes = db.scalars(select(WfPunch)).all()
    r = client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hg)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "aprovado"
    occ = db.scalars(select(WfOccurrence).where(WfOccurrence.employee_id == UUID(ponto["p"][0]))).all()
    assert len(occ) == 1
    o = occ[0]
    assert (o.kind, o.corrected_kind, o.corrected_minute, str(o.day)) == ("correcao_ponto", "entrada", 360, "2026-12-17")
    assert o.note.startswith("Pedido da pessoa:")
    assert db.get(WfAdjustmentRequest, UUID(p["id"])).occurrence_id == o.id
    assert db.scalars(select(WfPunch)).all() == antes  # marcação recebida não muda
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hg).status_code == 409
    meus = client.get(ME, headers=hp).json()
    assert meus[0]["status"] == "aprovado" and not meus[0]["can_cancel"]
    # Auditoria sem o texto do motivo.
    for ev in db.scalars(select(AuditEvent).where(AuditEvent.action.like("wf.adjustment.%"))):
        assert MOTIVO not in str(ev.details)


def test_justificar_falta_recusada_exige_motivo_e_nao_cria_decisao(client, ponto, world, db, monkeypatch):  # noqa: F811
    relogio(monkeypatch, "2026-12-18 10:00")
    hp = ponto["hp"]
    make_user(db, world["org_a"], "dp@a.com", Role.HR)
    hdp = auth(client, "dp@a.com")
    p = _pedir(client, hp, "ajuste-falta-1", kind="justificar_falta", reason="Consulta médica, levo o atestado").json()
    assert p["label"] == "Justificar falta" and p["punch_kind"] is None
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": False}, headers=hdp).status_code == 422
    r = client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": False, "note": "Traga o atestado ao DP"},
                    headers=hdp)
    assert r.status_code == 200 and r.json()["status"] == "recusado"
    assert client.get(ME, headers=hp).json()[0]["decision_note"] == "Traga o atestado ao DP"
    assert db.scalars(select(WfOccurrence)).all() == []
    # Aprovar uma justificativa vira "falta justificada" com a justificativa.
    p2 = _pedir(client, hp, "ajuste-falta-2", kind="justificar_falta", reason="Consulta médica com atestado").json()
    assert client.post(f"{GESTAO}/{p2['id']}/decide", json={"approve": True}, headers=hdp).status_code == 200
    o = db.scalar(select(WfOccurrence))
    assert o.kind == "falta_justificada" and "Consulta médica" in o.note


def test_regras_do_pedido(client, ponto, world, db, monkeypatch):  # noqa: F811
    hp = ponto["hp"]
    relogio(monkeypatch, "2026-12-17 10:00")
    assert _pedir(client, hp, "ajuste-futuro", day="2026-12-18").status_code == 422  # dia que não chegou
    relogio(monkeypatch, "2026-12-21 10:00")
    assert _pedir(client, hp, "ajuste-folga", day="2026-12-20").status_code == 422  # folga e sem marcação
    relogio(monkeypatch, "2027-02-10 10:00")
    assert _pedir(client, hp, "ajuste-antigo", day="2026-12-17").status_code == 422  # mais de 45 dias
    relogio(monkeypatch, "2026-12-18 10:00")
    r = _pedir(client, hp, "ajuste-sem-hora", minute=None)
    assert r.status_code == 422
    assert _pedir(client, hp, "ajuste-curto", reason="  ok  ").status_code == 422
    # Sem ligação com a equipe não há pedido.
    assert _pedir(client, auth(client, "manager@a.com"), "ajuste-gerente").status_code == 409
    # Pedido feito com o mês aberto não é aprovado depois do fechamento.
    p = _pedir(client, hp, "ajuste-fecha").json()
    db.add(WfMonthClosing(organization_id=world["org_a"].id, store_id=ponto["sid"], month=date(2026, 12, 1),
                          version=1, state="fechado", people=0, totals=[], content_hash="0" * 64,
                          closed_by=world["admin_a"].id, closed_at=datetime.now(UTC), client_request_id="fecha-1"))
    db.commit()
    hg = auth(client, "manager@a.com")
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hg).status_code == 409
    r = client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": False, "note": "Mês fechado"}, headers=hg)
    assert r.status_code == 409
    assert _pedir(client, hp, "ajuste-mes-fechado", punch_kind="saida", minute=948).status_code == 409


def test_ninguem_decide_o_proprio_pedido_e_cancelar(client, ponto, world, db, monkeypatch):  # noqa: F811
    relogio(monkeypatch, "2026-12-18 10:00")
    h_admin = ponto["h"]
    ids = {u["email"]: u["id"] for u in client.get("/api/v1/users", headers=h_admin).json()}
    r = client.put(f"/api/v1/workforce/employees/{ponto['p'][1]}/user", json={"user_id": ids["manager@a.com"]},
                   headers=h_admin)
    assert r.status_code == 200, r.text
    hg = auth(client, "manager@a.com")
    p = _pedir(client, hg, "ajuste-proprio", punch_kind="saida", minute=1320).json()
    assert not p["can_decide"]
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hg).status_code == 409
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=h_admin).status_code == 200
    # Cancelar: só quem pediu, só enquanto pendente.
    q = _pedir(client, ponto["hp"], "ajuste-cancela").json()
    assert client.post(f"{ME}/{q['id']}/cancel", headers=hg).status_code == 404
    r = client.post(f"{ME}/{q['id']}/cancel", headers=ponto["hp"])
    assert r.status_code == 200 and r.json()["status"] == "cancelado"
    assert client.post(f"{ME}/{q['id']}/cancel", headers=ponto["hp"]).status_code == 409
    assert client.post(f"{GESTAO}/{q['id']}/decide", json={"approve": True}, headers=h_admin).status_code == 409


def test_isolamento_e_perfis_dos_pedidos(client, ponto, world, db, monkeypatch):  # noqa: F811
    relogio(monkeypatch, "2026-12-18 10:00")
    p = _pedir(client, ponto["hp"], "ajuste-iso-1").json()
    make_user(db, world["org_a"], "func@a.com", Role.EMPLOYEE, world["store_a1"])
    make_user(db, world["org_a"], "dp.a2@a.com", Role.HR, world["store_a2"])
    hf, hdp2 = auth(client, "func@a.com"), auth(client, "dp.a2@a.com")
    haud, hb = auth(client, "auditor@a.com"), auth(client, "admin@b.com")
    # Funcionário e operador não veem a lista de gestão nem decidem.
    for h in (hf, ponto["hp"]):
        assert client.get(GESTAO, headers=h).status_code == 403
        assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=h).status_code == 403
    # Funcionário sem ligação: lista própria vazia e pedido recusado.
    assert client.get(ME, headers=hf).json() == []
    assert _pedir(client, hf, "ajuste-func").status_code == 409
    # Auditor vê e não decide; DP de outra loja e outra organização não enxergam.
    aud = client.get(GESTAO, headers=haud).json()
    assert [x["id"] for x in aud] == [p["id"]] and not aud[0]["can_decide"]
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=haud).status_code == 403
    assert client.get(GESTAO, headers=hdp2).json() == []
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hdp2).status_code == 404
    recusa = {"approve": False, "note": "Não é da sua loja"}
    assert client.post(f"{GESTAO}/{p['id']}/decide", json=recusa, headers=hdp2).status_code == 404
    assert client.post(f"{GESTAO}/{p['id']}/decide", json=recusa, headers=hb).status_code == 404
    assert client.get(GESTAO, headers=hb).json() == []
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hb).status_code == 404
    assert client.post(f"{ME}/{p['id']}/cancel", headers=hb).status_code == 404
    # O gerente restrito à loja A1 vê e decide.
    hga1 = auth(client, "gerente.a1@a.com")
    assert client.post(f"{GESTAO}/{p['id']}/decide", json={"approve": True}, headers=hga1).status_code == 200
    assert db.get(WfAdjustmentRequest, UUID(p["id"])).decided_by is not None
