"""Férias e afastamentos: tiram a pessoa da escala, do motor e da cobrança do ponto.

Férias adiantadas ficam como dias a descontar das próximas férias. Só dados fictícios.
"""

from datetime import timedelta

from sqlalchemy import select

from app.models import AuditEvent, Role
from app.services import workforce_check as wc
from tests.conftest import auth, make_user
from tests.test_workforce import _pessoa, wf  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401
from tests.test_workforce_publish import CAIXA, CLT, D0, A, F, gerar, hist, pessoa
from tests.test_workforce_schedule import _put, esc  # noqa: F401

# ---------- validador e motor (funções puras) ----------


def test_dia_de_ferias_preenche_o_dia_e_tira_o_alerta_de_carga():
    p = pessoa()
    p.leave = {D0 + timedelta(days=k): "ferias" for k in range(3)}
    fim = D0 + timedelta(days=6)
    celulas = [wc.Cell(p.id, D0 + timedelta(days=k), "turno", CAIXA, A.start, A.end, 60, A.break_start, "A")
               for k in range(3, 6)] + [wc.Cell(p.id, fim, "folga")]
    rep = wc.validate(D0, fim, 2, [p], celulas, [], {}, {}, lambda d: CLT, hist(p, dias_folga=(1, 2)))
    regras = [i.rule for i in rep.issues]
    assert "dia_sem_definicao" not in regras and "carga_semanal" not in regras, rep.issues
    assert rep.summaries[0].leave_days == 3 and rep.summaries[0].off_days == 1


def test_turno_em_dia_de_ferias_bloqueia():
    p = pessoa()
    p.leave = {D0: "ferias_adiantadas"}
    celula = wc.Cell(p.id, D0, "turno", CAIXA, A.start, A.end, 60, A.break_start, "A")
    rep = wc.validate(D0, D0, 2, [p], [celula], [], {}, {}, lambda d: CLT, None)
    bloqueio = [i for i in rep.issues if i.rule == "afastamento"]
    assert len(bloqueio) == 1 and bloqueio[0].severity == wc.OBRIGATORIA
    assert "férias adiantadas" in bloqueio[0].message


def test_motor_nunca_escala_quem_esta_de_ferias():
    a, b = pessoa(), pessoa()
    ferias = {D0 + timedelta(days=k) for k in range(4)}
    a.leave = dict.fromkeys(ferias, "ferias")
    fim = D0 + timedelta(days=6)
    res = gerar([a, b], fim, hist(a, dias_folga=(1, 2)) + hist(b, dias_folga=(1, 2)))
    assert res.ok, res.message
    dias_a = {c.day: c.kind for c in res.cells if c.employee_id == a.id}
    assert not ferias & set(dias_a), dias_a  # nada gravado nos dias de férias (nem folga)
    assert F.code  # o turno de fechamento existe na lista usada pelo motor


# ---------- API ----------


def _cria(client, wf, nome="Pessoa Ferias", rid="req-pessoa-ferias"):  # noqa: F811
    r = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees",
                    json=_pessoa(wf, rid=rid, nome=nome, starts_on="2026-06-01"), headers=wf["h"])
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _lanca(client, h, emp, kind, ini, fim, rid, **extra):
    return client.post(f"/api/v1/workforce/employees/{emp}/leaves",
                       json={"client_request_id": rid, "kind": kind, "starts_on": ini, "ends_on": fim, **extra},
                       headers=h)


def test_ferias_adiantadas_ficam_a_descontar_das_proximas_ferias(client, wf, db):  # noqa: F811
    h = wf["h"]
    emp = _cria(client, wf)
    r = _lanca(client, h, emp, "ferias_adiantadas", "2027-01-11", "2027-01-15", "req-lv-0001")
    assert r.status_code == 201, r.text
    assert (r.json()["advance_days_taken"], r.json()["advance_days_pending"]) == (5, 5)
    # Repetir o mesmo pedido não duplica.
    again = _lanca(client, h, emp, "ferias_adiantadas", "2027-01-11", "2027-01-15", "req-lv-0001")
    assert again.status_code == 200 and len(again.json()["leaves"]) == 1
    # Dias que se cruzam com outro afastamento são recusados.
    assert _lanca(client, h, emp, "atestado", "2027-01-15", "2027-01-16", "req-lv-0002").status_code == 409
    # Desconto só em férias e no máximo o saldo.
    assert _lanca(client, h, emp, "licenca", "2027-03-01", "2027-03-02", "req-lv-0003",
                  advance_days_deducted=1).status_code == 409
    assert _lanca(client, h, emp, "ferias", "2027-06-01", "2027-06-25", "req-lv-0004",
                  advance_days_deducted=6).status_code == 409
    r = _lanca(client, h, emp, "ferias", "2027-06-01", "2027-06-25", "req-lv-0005", advance_days_deducted=5)
    assert r.status_code == 201 and r.json()["advance_days_pending"] == 0
    # Os adiantados já descontados não podem ser cancelados antes das férias que os descontaram.
    adiantadas = next(x for x in r.json()["leaves"] if x["kind"] == "ferias_adiantadas")
    ferias = next(x for x in r.json()["leaves"] if x["kind"] == "ferias")
    cancelar = "/api/v1/workforce/leaves/{}/cancel"
    assert client.post(cancelar.format(adiantadas["id"]), json={"reason": "erro de lançamento"},
                       headers=h).status_code == 409
    c = client.post(cancelar.format(ferias["id"]), json={"reason": "viagem adiada"}, headers=h)
    assert c.status_code == 200 and c.json()["advance_days_pending"] == 5
    assert client.post(cancelar.format(ferias["id"]), json={"reason": "de novo"}, headers=h).status_code == 409
    # Cancelado continua na lista (nada é apagado) e fica auditado.
    assert len(c.json()["leaves"]) == 2
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "wf.leave.cancelled")) is not None
    ev = db.scalar(select(AuditEvent).where(AuditEvent.action == "wf.leave.created"))
    assert "Pessoa Ferias" not in str(ev.details)


def test_afastamento_respeita_organizacao_e_perfil(client, wf, world, db):  # noqa: F811
    emp = _cria(client, wf)
    outro = auth(client, "admin@b.com")
    assert _lanca(client, outro, emp, "ferias", "2027-02-01", "2027-02-10", "req-lv-0101").status_code == 404
    assert client.get(f"/api/v1/workforce/employees/{emp}/leaves", headers=outro).status_code == 404
    auditor = auth(client, "auditor@a.com")
    assert _lanca(client, auditor, emp, "ferias", "2027-02-01", "2027-02-10", "req-lv-0102").status_code == 403
    assert client.get(f"/api/v1/workforce/employees/{emp}/leaves", headers=auditor).status_code == 200
    assert _lanca(client, wf["h"], emp, "ferias", "2027-02-10", "2027-02-01", "req-lv-0103").status_code == 409
    make_user(db, world["org_a"], "operador.lv@a.com", Role.OPERATOR, world["store_a1"])
    op = auth(client, "operador.lv@a.com")
    assert _lanca(client, op, emp, "ferias", "2027-02-01", "2027-02-10", "req-lv-0104").status_code == 403


def test_ferias_em_dia_de_turno_publicado_viram_ferias_no_espelho(client, ponto, monkeypatch):  # noqa: F811
    p0 = ponto["p"][0]
    r = _lanca(client, ponto["h"], p0, "ferias_adiantadas", "2026-12-19", "2026-12-19", "req-lv-0201")
    assert r.status_code == 201, r.text
    assert r.json()["warnings"] and "escala publicada" in r.json()["warnings"][0]
    relogio(monkeypatch, "2027-01-02 10:00")
    esp = client.get(f"{ponto['url']}/timesheet/{p0}", params={"month": "2026-12"}, headers=ponto["h"]).json()
    d19 = next(d for d in esp["days"] if d["day"] == "2026-12-19")
    assert d19["planned"] == "Férias adiantadas" and d19["status"] != "pendente", d19
