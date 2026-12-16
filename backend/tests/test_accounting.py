"""Etapa 7.1: base do módulo Contabilidade (competência, entregas, arquivos versionados, pendências, códigos).

Só dados fictícios. A loja A1 tem o ponto de 12/2026 (fixture `ponto`); a A2 não tem equipe.
"""

from uuid import UUID

import pytest
from sqlalchemy import select

from app.models import AcDelivery, AcIssue, Role
from app.models.audit import AuditEvent
from tests.conftest import auth, make_user
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_schedule import esc  # noqa: F401
from tests.test_workforce_timesheet import _resolve_pendencias

MES = "2026-12"
API = "/api/v1/accounting"


@pytest.fixture()
def ctb(client, ponto, world, db, monkeypatch):  # noqa: F811
    make_user(db, world["org_a"], "contab@a.com", Role.ACCOUNTANT)
    make_user(db, world["org_a"], "contab.a2@a.com", Role.ACCOUNTANT, world["store_a2"])
    relogio(monkeypatch, "2027-01-02 10:00")
    h = {
        "admin": ponto["h"],
        "ger": auth(client, "manager@a.com"),
        "ctb": auth(client, "contab@a.com"),
        "aud": auth(client, "auditor@a.com"),
        "b": auth(client, "admin@b.com"),
    }
    r = client.post(
        f"{API}/periods", json={"month": MES, "client_request_id": "req-comp-001"}, headers=h["ger"]
    )
    assert r.status_code == 201, r.text
    entregas = {e["store_name"]: e for e in r.json()["deliveries"]}
    return {**ponto, "hh": h, "a1": entregas["Loja A1"]["id"], "a2": entregas["Loja A2"]["id"]}


def _fecha_ponto(client, c, crid="req-fecha-ponto-1"):
    r = client.post(f"{c['url']}/closings", json={"month": MES, "client_request_id": crid}, headers=c["h"])
    assert r.status_code == 201, r.text


def _ver(client, c, quem="admin", entrega=None):
    r = client.get(f"{API}/deliveries/{entrega or c['a1']}", headers=c["hh"][quem])
    assert r.status_code == 200, r.text
    return r.json()


def _gera(client, c, crid, quem="ger"):
    return client.post(
        f"{API}/deliveries/{c['a1']}/files", json={"client_request_id": crid}, headers=c["hh"][quem]
    )


def _muda(client, c, para, crid, quem, reason=None, entrega=None):
    corpo = {"to": para, "client_request_id": crid, **({"reason": reason} if reason else {})}
    return client.post(f"{API}/deliveries/{entrega or c['a1']}/transition", json=corpo, headers=c["hh"][quem])


def test_competencia_abre_entregas_por_loja_e_isola_organizacoes(client, ctb):
    h = ctb["hh"]
    r = client.post(
        f"{API}/periods", json={"month": MES, "client_request_id": "req-comp-001"}, headers=h["ger"]
    )
    assert r.status_code == 201 and len(r.json()["deliveries"]) == 2  # idempotente: não duplica entregas
    p = r.json()
    assert p["state"] == "aberta" and p["situation"] == "aberta"
    assert {e["state"] for e in p["deliveries"]} == {"em_preparacao"}
    # Mês que ainda não começou não abre; contabilidade e auditor não abrem.
    futuro = {"month": "2027-02", "client_request_id": "req-comp-002"}
    assert client.post(f"{API}/periods", json=futuro, headers=h["admin"]).status_code == 409
    for quem in ("ctb", "aud"):
        assert (
            client.post(f"{API}/periods", json={**futuro, "month": "2026-11"}, headers=h[quem]).status_code
            == 403
        )
    # Outra organização: 404 em tudo.
    assert client.get(f"{API}/periods/{MES}", headers=h["b"]).status_code == 404
    assert client.get(f"{API}/deliveries/{ctb['a1']}", headers=h["b"]).status_code == 404
    assert (
        client.post(
            f"{API}/deliveries/{ctb['a1']}/files", json={"client_request_id": "req-arq-b01"}, headers=h["b"]
        ).status_code
        == 404
    )
    # Operador da loja não entra na Contabilidade.
    assert client.get(f"{API}/dashboard", headers=auth(client, "op@a.com")).status_code == 403


def test_ciclo_da_entrega_com_versoes_downloads_e_pendencias(client, ctb, db):
    h = ctb["hh"]
    d = _ver(client, ctb)
    assert d["state"] == "em_preparacao" and not d["actions"]["ready"] and not d["actions"]["generate"]
    assert any(
        "não foi fechado" in b["message"] and b["link"]["destino"] == "ponto_fechamento"
        for b in d["blockers_list"]
    )
    r = _gera(client, ctb, "req-arq-001")
    assert r.status_code == 409 and "Feche o ponto" in r.json()["detail"]

    _resolve_pendencias(client, ctb)
    _fecha_ponto(client, ctb)
    assert _ver(client, ctb)["actions"]["generate"]
    # Contabilidade e auditor não geram arquivo.
    assert _gera(client, ctb, "req-arq-002", "ctb").status_code == 403
    assert _gera(client, ctb, "req-arq-003", "aud").status_code == 403
    r = _gera(client, ctb, "req-arq-004")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["state"] == "em_conferencia" and len(d["files"]) == 1
    f1 = d["files"][0]
    assert f1["version"] == 1 and f1["current"] and len(f1["content_hash"]) == 64
    assert "versão 1" in f1["source_label"] and f1["filename"] == "folha_2026-12_A1_conferencia_v1.csv"
    # Mesmo conteúdo: não cria versão nova. Mesmo pedido repetido: idempotente.
    assert len(_gera(client, ctb, "req-arq-005").json()["files"]) == 1
    assert len(_gera(client, ctb, "req-arq-004").json()["files"]) == 1
    assert any("código da empresa" in w["message"] for w in d["warnings"])

    # Só quem escreve marca como pronta; a contabilidade não.
    assert _muda(client, ctb, "pronta", "req-mov-001", "ctb").status_code == 403
    assert _muda(client, ctb, "baixada", "req-mov-002", "ger").status_code == 403
    r = _muda(client, ctb, "pronta", "req-mov-003", "ger")
    assert r.status_code == 200 and r.json()["state"] == "pronta", r.text
    assert _muda(client, ctb, "pronta", "req-mov-003", "ger").status_code == 200  # idempotente
    assert _gera(client, ctb, "req-arq-006").status_code == 409  # pronta: arquivo congelado

    # A contabilidade baixa: registra quem baixou e a entrega passa a "baixada".
    r = client.get(f"{API}/files/{f1['id']}/download", headers=h["ctb"])
    assert r.status_code == 200 and "Pessoa 0" in r.text and r.headers["content-type"].startswith("text/csv")
    assert f1["filename"] in r.headers["content-disposition"]
    d = _ver(client, ctb)
    assert d["state"] == "baixada" and d["files"][0]["downloads"][0]["user"]["name"] == "contab"
    assert client.get(f"{API}/files/{f1['id']}/download", headers=h["b"]).status_code == 404

    # Pendência devolve para conferência; sem resolver, não fica pronta nem é confirmada.
    r = client.post(
        f"{API}/deliveries/{ctb['a1']}/issues",
        json={
            "title": "Faltas",
            "text": "Confirmar as faltas em análise.",
            "client_request_id": "req-pen-001",
        },
        headers=h["ctb"],
    )
    assert r.status_code == 201, r.text
    d = r.json()
    assert (
        d["state"] == "em_conferencia"
        and d["open_issues"] == 1
        and any("pendência" in (e["note"] or "") for e in d["events"])
    )
    issue = d["issues"][0]["id"]
    r = _muda(client, ctb, "pronta", "req-mov-004", "ger")
    assert r.status_code == 409 and "pendência" in r.json()["detail"]
    assert (
        client.post(
            f"{API}/deliveries/{ctb['a1']}/issues",
            json={"title": "Outra", "text": "Texto", "client_request_id": "req-pen-002"},
            headers=h["aud"],
        ).status_code
        == 403
    )
    r = client.post(
        f"{API}/issues/{issue}/messages",
        json={"text": "Conferido: ficam em análise.", "client_request_id": "req-msg-001"},
        headers=h["ger"],
    )
    assert r.status_code == 201 and len(r.json()["issues"][0]["messages"]) == 2
    assert (
        client.post(
            f"{API}/issues/{issue}/resolve", json={"client_request_id": "req-res-001"}, headers=h["ctb"]
        ).json()["issues"][0]["state"]
        == "resolvida"
    )
    r = client.post(
        f"{API}/issues/{issue}/messages",
        json={"text": "Mais uma", "client_request_id": "req-msg-002"},
        headers=h["ger"],
    )
    assert r.status_code == 409

    assert _muda(client, ctb, "pronta", "req-mov-005", "ger").json()["state"] == "pronta"
    assert _muda(client, ctb, "confirmada", "req-mov-006", "ger").status_code == 403
    # Defesa extra: pendência aberta (ex.: gravada ao mesmo tempo) também impede confirmar.
    entrega = db.get(AcDelivery, UUID(ctb["a1"]))
    extra = AcIssue(
        organization_id=entrega.organization_id,
        delivery_id=entrega.id,
        title="Simultânea",
        state="aberta",
        opened_by=entrega.state_changed_by,
        client_request_id="req-pen-extra",
    )
    db.add(extra)
    db.commit()
    r = _muda(client, ctb, "confirmada", "req-mov-006b", "ctb")
    assert r.status_code == 409 and "pendências" in r.json()["detail"]
    client.post(
        f"{API}/issues/{extra.id}/resolve", json={"client_request_id": "req-res-extra"}, headers=h["ctb"]
    )
    r = _muda(client, ctb, "confirmada", "req-mov-007", "ctb")
    assert r.status_code == 200 and r.json()["state"] == "confirmada", r.text

    # Correção depois de entregue: só o admin reabre, com motivo; nova versão guarda a anterior.
    assert _muda(client, ctb, "em_conferencia", "req-mov-008", "ger", "Corrigir faltas").status_code == 403
    assert _muda(client, ctb, "em_conferencia", "req-mov-009", "admin").status_code == 409
    r = _muda(client, ctb, "em_conferencia", "req-mov-010", "admin", "Corrigir faltas")
    assert r.status_code == 200 and r.json()["state"] == "em_conferencia"
    reabre = {"reason": "Ajuste de falta", "client_request_id": "req-reab-ponto-1"}
    assert client.post(f"{ctb['url']}/months/{MES}/reopen", json=reabre, headers=ctb["h"]).status_code == 200
    d = _ver(client, ctb)
    assert any("não foi fechado" in b["message"] for b in d["blockers_list"])
    _fecha_ponto(client, ctb, "req-fecha-ponto-2")
    d = _ver(client, ctb)
    assert any("fechado de novo" in b["message"] for b in d["blockers_list"]) and not d["actions"]["ready"]
    d = _gera(client, ctb, "req-arq-007").json()
    assert [(f["version"], f["current"]) for f in d["files"]] == [(2, True), (1, False)]
    assert "versão 2" in d["files"][0]["source_label"] and d["actions"]["ready"]

    acoes = set(db.scalars(select(AuditEvent.action).where(AuditEvent.action.like("ac.%"))))
    assert {
        "ac.period.opened",
        "ac.file.generated",
        "ac.file.downloaded",
        "ac.delivery.state",
        "ac.issue.opened",
        "ac.issue.resolved",
    } <= acoes


def test_competencia_fecha_so_com_tudo_confirmado_e_trava(client, ctb, db):
    h = ctb["hh"]
    fecha = {"client_request_id": "req-cfecha-01"}
    r = client.post(f"{API}/periods/{MES}/close", json=fecha, headers=h["admin"])
    assert r.status_code == 409 and "sem confirmação" in r.json()["detail"]
    assert client.post(f"{API}/periods/{MES}/close", json=fecha, headers=h["ger"]).status_code == 403
    for e in db.scalars(select(AcDelivery)):
        e.state = "confirmada"
    db.commit()
    p = client.get(f"{API}/periods/{MES}", headers=h["admin"]).json()
    assert p["situation"] == "entregue" and p["can_close"]
    r = client.post(f"{API}/periods/{MES}/close", json=fecha, headers=h["admin"])
    assert r.status_code == 200 and r.json()["state"] == "fechada"
    # Fechada: nada muda (arquivo, pendência, situação).
    assert _gera(client, ctb, "req-arq-101").status_code == 409
    r = client.post(
        f"{API}/deliveries/{ctb['a1']}/issues",
        json={"title": "Dúvida", "text": "Texto", "client_request_id": "req-pen-101"},
        headers=h["ctb"],
    )
    assert r.status_code == 409 and "fechada" in r.json()["detail"]
    assert not _ver(client, ctb, "ctb")["actions"]["open_issue"]
    # Reabrir: só admin e com motivo.
    assert (
        client.post(
            f"{API}/periods/{MES}/reopen",
            json={"reason": "x", "client_request_id": "req-creab-01"},
            headers=h["admin"],
        ).status_code
        == 422
    )
    r = client.post(
        f"{API}/periods/{MES}/reopen",
        json={"reason": "Faltou uma loja", "client_request_id": "req-creab-02"},
        headers=h["admin"],
    )
    assert (
        r.status_code == 200
        and r.json()["state"] == "reaberta"
        and r.json()["reopen_reason"] == "Faltou uma loja"
    )


def test_contabilidade_so_ve_o_proprio_modulo_e_a_loja_liberada(client, ctb):
    h = ctb["hh"]
    for url in (
        "/api/v1/stores",
        "/api/v1/workforce/me/schedule",
        "/api/v1/inventory-sessions",
        f"/api/v1/stores/{ctb['sid']}/workforce/employees",
        "/api/v1/users",
        "/api/v1/receivings",
    ):
        assert client.get(url, headers=h["ctb"]).status_code == 403, url
    assert client.get("/api/v1/auth/me", headers=h["ctb"]).json()["role"] == "accountant"
    assert client.get(f"{API}/mappings", headers=h["ctb"]).status_code == 403
    # Contabilidade liberada só para a loja A2: não vê a entrega da A1.
    h2 = auth(client, "contab.a2@a.com")
    assert client.get(f"{API}/deliveries/{ctb['a1']}", headers=h2).status_code == 404
    assert client.get(f"{API}/deliveries/{ctb['a2']}", headers=h2).status_code == 200
    p = client.get(f"{API}/periods/{MES}", headers=h2).json()
    assert [e["store_name"] for e in p["deliveries"]] == ["Loja A2"]
    # Auditor só lê.
    assert _ver(client, ctb, "aud")["actions"] == {
        "generate": False,
        "ready": False,
        "downloaded": False,
        "confirm": False,
        "reopen": False,
        "open_issue": False,
    }


def test_codigos_prazos_e_painel(client, ctb, world):
    h = ctb["hh"]
    m = client.get(f"{API}/mappings", headers=h["admin"]).json()
    assert [c["store_name"] for c in m["companies"]] == ["Loja A1", "Loja A2"]
    assert {a["email"] for a in m["accountants"]} == {"contab@a.com", "contab.a2@a.com"}
    assert len(m["events"]) == 8 and all(e["code"] is None for e in m["events"])
    assert client.get(f"{API}/mappings", headers=h["ger"]).status_code == 403

    a1 = str(world["store_a1"].id)
    r = client.put(f"{API}/mappings", json={"kind": "empresa", "key": a1, "code": "123"}, headers=h["admin"])
    assert r.status_code == 200 and r.json()["companies"][0]["code"] == "123"
    pessoa = m["employees"][0]["employee_id"]
    assert (
        client.put(
            f"{API}/mappings", json={"kind": "empregado", "key": pessoa, "code": "45"}, headers=h["admin"]
        ).status_code
        == 200
    )
    r = client.put(
        f"{API}/mappings",
        json={"kind": "rubrica", "key": "he50", "code": "150", "unit": "horas_hhmm"},
        headers=h["admin"],
    )
    he50 = next(e for e in r.json()["events"] if e["key"] == "he50")
    assert he50 == {"key": "he50", "label": "Hora extra 50%", "code": "150", "unit": "horas_hhmm"}
    # Chave de outra organização ou inexistente: 404. Código com caractere estranho: 422.
    for corpo in (
        {"kind": "empresa", "key": str(world["store_b1"].id), "code": "1"},
        {"kind": "rubrica", "key": "salario", "code": "1"},
        {"kind": "empregado", "key": "nao-e-uuid", "code": "1"},
    ):
        assert client.put(f"{API}/mappings", json=corpo, headers=h["admin"]).status_code == 404, corpo
    assert (
        client.put(
            f"{API}/mappings", json={"kind": "empresa", "key": a1, "code": "1;2"}, headers=h["admin"]
        ).status_code
        == 422
    )
    d = _ver(client, ctb)
    assert not any("código da empresa" in w["message"] for w in d["warnings"])
    # Código vazio apaga.
    r = client.put(f"{API}/mappings", json={"kind": "empresa", "key": a1, "code": ""}, headers=h["admin"])
    assert r.json()["companies"][0]["code"] is None

    # Prazo: dia 2 do mês seguinte, aplicado às entregas abertas.
    assert (
        client.put(
            f"{API}/settings/fiscal", json={"due_day": 5, "due_next_month": True}, headers=h["admin"]
        ).status_code
        == 404
    )
    assert (
        client.put(
            f"{API}/settings/folha", json={"due_day": 30, "due_next_month": True}, headers=h["admin"]
        ).status_code
        == 422
    )
    r = client.put(f"{API}/settings/folha", json={"due_day": 2, "due_next_month": True}, headers=h["admin"])
    assert r.json()["settings"] == [{"area": "folha", "due_day": 2, "due_next_month": True}]
    d = _ver(client, ctb, "ctb")
    assert d["due_date"] == "2027-01-02" and d["days_left"] == 0

    painel = client.get(f"{API}/dashboard", headers=h["ctb"]).json()
    assert painel["month"] == MES and painel["period"]["situation"] == "aberta"
    folha, fiscal, contabil = painel["cards"]
    assert folha["available"] and folha["counts"] == {"em_preparacao": 2} and folha["days_left"] == 0
    assert not fiscal["available"] and not contabil["available"]
    assert any("não foi fechado" in b["message"] for b in painel["blockers"])
    assert not painel["can_open"]  # contabilidade não abre competência
    vazio = client.get(f"{API}/dashboard", params={"month": "2026-10"}, headers=h["admin"]).json()
    assert vazio["period"] is None and vazio["can_open"]
    assert vazio["cards"][0]["due_date"] == "2026-11-02"  # prazo configurado, antes de abrir
    assert "ainda não foi aberta" in vazio["cards"][0]["missing"][0]
