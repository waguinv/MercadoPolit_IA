"""Etapa 6.4: marcação de ponto, tela Hoje, ocorrências e busca de cobertura.

Só dados fictícios ("Pessoa 0", "Pessoa 1"...). O relógio do servidor é controlado pelo teste.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from app.models import Role
from app.models.audit import AuditEvent
from app.models.workforce import WfPunch
from app.services import workforce_attendance as att
from tests.conftest import auth, make_user
from tests.test_workforce_schedule import _put, esc  # noqa: F401  (fixture reaproveitada)

D0 = date(2026, 12, 16)  # quarta-feira
DIA = "2026-12-17"  # quinta-feira: o "hoje" dos testes
TZ = ZoneInfo("America/Sao_Paulo")


def relogio(monkeypatch, quando: str) -> None:
    """Hora local da loja, ex.: "2026-12-17 06:30"."""
    local = datetime.strptime(quando, "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    monkeypatch.setattr(att, "agora", lambda: local.astimezone(ZoneInfo("UTC")))


@pytest.fixture()
def ponto(client, esc, world, db):  # noqa: F811
    """Escala publicada de 16 a 22/12: Pessoa 0 (A no caixa), Pessoa 1 (F no caixa), Pessoa 3 (M na padaria,
    também habilitada no caixa). Pessoa 2 só começa no dia 20."""
    h, url = esc["h"], esc["url"]
    m = client.post(
        f"{url}/shifts",
        json={
            "code": "M",
            "name": "Meio",
            "start_minute": 480,
            "end_minute": 1068,
            "break_minutes": 60,
            "break_start_minute": 720,
        },
        headers=h,
    ).json()["id"]
    corpo = {
        "client_request_id": "req-pessoa-padaria",
        "full_name": "Pessoa 3",
        "job_title": "Atendente",
        "sector_id": esc["padaria"],
        "skill_sector_ids": [esc["caixa"]],
        "contract": {
            "starts_on": "2026-12-01",
            "regime": "5x2",
            "weekly_minutes": 2640,
            "daily_break_minutes": 60,
        },
    }
    p3 = client.post(f"{url}/employees", json=corpo, headers=h).json()["id"]
    for setor, ini, fim in ((esc["caixa"], 360, 1320), (esc["padaria"], 480, 720)):
        r = client.post(
            f"{url}/demands",
            json={
                "sector_id": setor,
                "weekdays": 127,
                "start_minute": ini,
                "end_minute": fim,
                "min_people": 1,
            },
            headers=h,
        )
        assert r.status_code == 201, r.text
    p0, p1, p2 = esc["p"]
    turnos = {p0: esc["A"], p1: esc["F"], p3: m}
    mudancas = []
    for emp, turno in turnos.items():
        for k in range(1, 15):  # histórico de 02 a 15/12: folga em 15, 14, 09 e 08/12
            d = (D0 - timedelta(days=k)).isoformat()
            if k in (1, 2, 8, 9):
                mudancas.append({"employee_id": emp, "day": d, "kind": "folga"})
            else:
                mudancas.append({"employee_id": emp, "day": d, "kind": "turno", "shift_id": turno})
        for i in range(7):
            d = (D0 + timedelta(days=i)).isoformat()
            if i in (4, 6):  # folga no domingo 20 e na terça 22
                mudancas.append({"employee_id": emp, "day": d, "kind": "folga"})
            else:
                mudancas.append({"employee_id": emp, "day": d, "kind": "turno", "shift_id": turno})
    for i in range(4, 7):
        mudancas.append({"employee_id": p2, "day": (D0 + timedelta(days=i)).isoformat(), "kind": "folga"})
    r = _put(client, esc, mudancas)
    assert r.status_code == 200, r.text
    g = r.json()
    bloqueios = [i["message"] for i in g["report"]["issues"] if i["severity"] == "obrigatoria"]
    assert not bloqueios, bloqueios
    r = client.post(
        f"/api/v1/workforce/schedules/{esc['esc']['id']}/publish",
        json={"version": g["schedule"]["version"], "alert_decision": "Intervalos sem cobertura aceitos"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    loja = world["store_a1"]
    loja.latitude, loja.longitude, loja.clock_radius_m = Decimal("-5.370000"), Decimal("-49.120000"), 150
    db.commit()
    make_user(db, world["org_a"], "pessoa0@a.com", Role.OPERATOR)
    users = {u["email"]: u["id"] for u in client.get("/api/v1/users", headers=h).json()}
    r = client.put(
        f"/api/v1/workforce/employees/{p0}/user", json={"user_id": users["pessoa0@a.com"]}, headers=h
    )
    assert r.status_code == 200, r.text
    return {**esc, "p3": p3, "M": m, "hp": auth(client, "pessoa0@a.com")}


def _marcar(client, pt, kind, crid, lat=None, lon=None):
    corpo = {"kind": kind, "client_request_id": crid}
    if lat is not None:
        corpo |= {"latitude": lat, "longitude": lon}
    return client.post("/api/v1/workforce/me/punches", json=corpo, headers=pt["hp"])


def _dia(client, pt, h=None, day=DIA):
    r = client.get(f"{pt['url']}/day", params={"day": day}, headers=h or pt["h"])
    assert r.status_code == 200, r.text
    return r.json()


def _pessoa(dia, emp):
    return next(p for p in dia["people"] if p["employee_id"] == emp)


def test_marcacao_usa_hora_do_servidor_segue_a_ordem_e_nao_guarda_coordenadas(client, ponto, db, monkeypatch):
    relogio(monkeypatch, f"{DIA} 06:02")
    me = client.get("/api/v1/workforce/me/punch-day", headers=ponto["hp"]).json()
    assert me["linked"] and me["expected"]["start_minute"] == 360 and me["expected"]["end_minute"] == 948
    assert me["allowed"] == ["entrada"] and me["store_has_location"] and me["now_minute"] == 362

    r = _marcar(client, ponto, "saida", "req-marca-000")
    assert r.status_code == 422 and "entrada" in r.json()["detail"]
    r = _marcar(client, ponto, "entrada", "req-marca-001", -5.37, -49.12)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["minute"] == 362 and p["location_status"] == "dentro" and p["distance_m"] == 0
    assert "latitude" not in p and "longitude" not in p
    # Reenvio do mesmo pedido (internet instável) devolve a mesma marcação.
    assert _marcar(client, ponto, "entrada", "req-marca-001").json()["id"] == p["id"]
    assert _marcar(client, ponto, "saida", "req-marca-001").status_code == 409

    relogio(monkeypatch, f"{DIA} 10:00")
    r = _marcar(client, ponto, "saida_intervalo", "req-marca-002", -5.40, -49.12)
    assert r.status_code == 201 and r.json()["location_status"] == "fora" and r.json()["distance_m"] > 3000
    r = _marcar(client, ponto, "entrada", "req-marca-003")
    assert r.status_code == 422 and "volta do intervalo" in r.json()["detail"]
    relogio(monkeypatch, f"{DIA} 11:00")
    r = _marcar(client, ponto, "volta_intervalo", "req-marca-004")
    assert r.status_code == 201 and r.json()["location_status"] == "sem_localizacao"

    me = client.get("/api/v1/workforce/me/punch-day", headers=ponto["hp"]).json()
    assert [x["kind"] for x in me["punches"]] == ["entrada", "saida_intervalo", "volta_intervalo"]
    assert me["allowed"] == ["saida"]
    assert db.scalar(select(WfPunch).where(WfPunch.client_request_id == "req-marca-001")) is not None
    assert not hasattr(WfPunch, "latitude")
    auditoria = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "wf.punch.created")))
    assert len(auditoria) == 3 and all(set(a.details) == {"kind", "location"} for a in auditoria)

    # Quem não está ligado a uma pessoa da equipe não marca.
    estranho = auth(client, "admin@a.com")
    assert (
        client.post(
            "/api/v1/workforce/me/punches",
            json={"kind": "entrada", "client_request_id": "req-marca-099"},
            headers=estranho,
        ).status_code
        == 404
    )
    assert client.get("/api/v1/workforce/me/punch-day", headers=estranho).json()["linked"] is False


def test_saida_depois_da_meia_noite_fica_na_jornada_que_comecou(client, ponto, monkeypatch):
    relogio(monkeypatch, f"{DIA} 21:50")
    assert _marcar(client, ponto, "entrada", "req-noite-001").status_code == 201
    relogio(monkeypatch, "2026-12-18 00:10")
    r = _marcar(client, ponto, "saida", "req-noite-002")
    assert r.status_code == 201 and r.json()["journey_day"] == DIA and r.json()["minute"] == 1450
    relogio(monkeypatch, "2026-12-18 06:00")
    me = client.get("/api/v1/workforce/me/punch-day", headers=ponto["hp"]).json()
    assert me["journey_day"] == "2026-12-18" and me["punches"] == [] and me["allowed"] == ["entrada"]


def test_entrada_ausente_vira_pendencia_e_sincronizacao_repetida_resolve_sem_falta(
    client, ponto, monkeypatch
):
    relogio(monkeypatch, f"{DIA} 06:04")  # dentro da tolerância de 5 min
    assert _pessoa(_dia(client, ponto), ponto["p"][0])["status"] == "aguardando"

    relogio(monkeypatch, f"{DIA} 06:30")
    d = _dia(client, ponto)
    p0 = _pessoa(d, ponto["p"][0])
    assert p0["status"] == "entrada_pendente" and p0["needs_decision"] == ["sem_entrada"]
    assert d["tolerance_minutes"] == 5 and d["now_minute"] == 390 and d["published"] and d["revision"] == 1
    risco = [g for g in d["gaps"] if g["sector_name"] == "Caixa" and g["when"] == "agora"]
    assert risco and risco[0]["start_minute"] == 360 and risco[0]["present"] == 0
    oc = client.get(
        f"{ponto['url']}/occurrences", params={"start": DIA, "end": DIA}, headers=ponto["h"]
    ).json()
    assert [(x["reason"], x["full_name"]) for x in oc["pending"]] == [("sem_entrada", "Pessoa 0")]
    assert oc["decisions"] == []

    # O celular sincroniza a mesma marcação duas vezes: uma marcação só, a pendência some e nenhuma falta aparece.
    for _ in range(2):
        assert _marcar(client, ponto, "entrada", "req-sinc-001").status_code == 201
    d = _dia(client, ponto)
    p0 = _pessoa(d, ponto["p"][0])
    assert len(p0["punches"]) == 1 and p0["status"] == "trabalhando"
    assert p0["late_minutes"] == 30 and p0["needs_decision"] == ["atraso"] and p0["occurrences"] == []
    assert not [g for g in d["gaps"] if g["sector_name"] == "Caixa" and g["when"] == "agora"]


def test_ocorrencia_e_decisao_do_gestor_com_historico_e_sem_mexer_nas_marcacoes(
    client, ponto, world, db, monkeypatch
):
    relogio(monkeypatch, f"{DIA} 06:30")
    _marcar(client, ponto, "entrada", "req-atraso-001")
    url, h, p0 = f"{ponto['url']}/occurrences", ponto["h"], ponto["p"][0]
    base = {"employee_id": p0, "day": DIA}

    gerente = auth(client, "gerente.a1@a.com")
    r = client.post(
        url,
        json={**base, "kind": "atraso", "minutes": 30, "client_request_id": "req-oc-001"},
        headers=gerente,
    )
    assert r.status_code == 201 and r.json()["label"] == "Atraso", r.text
    primeira = r.json()["id"]
    assert (
        client.post(
            url,
            json={**base, "kind": "atraso", "minutes": 30, "client_request_id": "req-oc-001"},
            headers=gerente,
        ).json()["id"]
        == primeira
    )  # idempotente
    r = client.post(
        url, json={**base, "kind": "atraso", "minutes": 20, "client_request_id": "req-oc-002"}, headers=h
    )
    assert r.status_code == 409 and "Alterar decisão" in r.json()["detail"]
    assert _pessoa(_dia(client, ponto), p0)["needs_decision"] == []

    # Correção de ponto: o horário que vale muda, a marcação recebida fica como chegou.
    corr = {
        **base,
        "kind": "correcao_ponto",
        "corrected_kind": "entrada",
        "corrected_minute": 360,
        "note": "Chegou no horário; o celular estava sem bateria",
        "client_request_id": "req-oc-003",
    }
    assert client.post(url, json=corr, headers=h).status_code == 201
    r = client.post(
        url,
        json={**base, "kind": "sem_ocorrencia", "supersedes_id": primeira, "client_request_id": "req-oc-004"},
        headers=h,
    )
    assert r.status_code == 201 and r.json()["supersedes_id"] == primeira
    p = _pessoa(_dia(client, ponto), p0)
    assert p["late_minutes"] == 0 and p["punches"][0]["minute"] == 390
    oc = client.get(url, params={"start": DIA, "end": DIA}, headers=h).json()
    assert {(x["kind"], x["superseded"]) for x in oc["decisions"]} == {
        ("atraso", True),
        ("correcao_ponto", False),
        ("sem_ocorrencia", False),
    }
    r = client.post(
        url,
        json={**base, "kind": "sem_ocorrencia", "supersedes_id": primeira, "client_request_id": "req-oc-005"},
        headers=h,
    )
    assert r.status_code == 409  # já foi alterada
    assert len(list(db.scalars(select(WfPunch)))) == 1

    # Regras da decisão.
    def falha(corpo, crid):
        return client.post(url, json={**corpo, "client_request_id": crid}, headers=h)

    assert falha({**base, "kind": "falta_justificada"}, "req-oc-010").status_code == 422  # sem justificativa
    assert falha({**base, "kind": "atraso"}, "req-oc-011").status_code == 422  # sem minutos
    assert falha({**base, "kind": "correcao_ponto"}, "req-oc-012").status_code == 422
    assert falha({**base, "day": "2026-12-18", "kind": "falta_em_analise"}, "req-oc-013").status_code == 422
    sem_turno = {"employee_id": ponto["p"][2], "day": DIA, "kind": "falta_em_analise"}
    assert falha(sem_turno, "req-oc-014").status_code == 422

    # Permissões e isolamento.
    auditor = auth(client, "auditor@a.com")
    assert client.get(url, params={"start": DIA, "end": DIA}, headers=auditor).status_code == 200
    assert (
        client.post(
            url, json={**base, "kind": "falta_em_analise", "client_request_id": "req-oc-020"}, headers=auditor
        ).status_code
        == 403
    )
    assert (
        client.post(
            url,
            json={**base, "kind": "falta_em_analise", "client_request_id": "req-oc-021"},
            headers=ponto["hp"],
        ).status_code
        == 403
    )
    estranho = auth(client, "admin@b.com")
    assert client.get(url, params={"start": DIA, "end": DIA}, headers=estranho).status_code == 404
    url_b = f"/api/v1/stores/{world['store_b1'].id}/workforce/occurrences"
    assert (
        client.post(
            url_b,
            json={**base, "kind": "falta_em_analise", "client_request_id": "req-oc-022"},
            headers=estranho,
        ).status_code
        == 404
    )
    auditoria = list(db.scalars(select(AuditEvent).where(AuditEvent.action == "wf.occurrence.decided")))
    assert auditoria and all("note" not in a.details for a in auditoria)


def test_falta_decidida_tira_a_pessoa_da_cobertura(client, ponto, monkeypatch):
    relogio(monkeypatch, f"{DIA} 07:00")
    url, p0 = f"{ponto['url']}/occurrences", ponto["p"][0]
    r = client.post(
        url,
        json={
            "employee_id": p0,
            "day": DIA,
            "kind": "falta_em_analise",
            "client_request_id": "req-falta-001",
        },
        headers=ponto["h"],
    )
    assert r.status_code == 201
    d = _dia(client, ponto)
    assert _pessoa(d, p0)["status"] == "falta" and _pessoa(d, p0)["needs_decision"] == []
    assert any(g["sector_name"] == "Caixa" and g["start_minute"] == 360 for g in d["gaps"])


def test_buscar_cobertura_recusa_quem_descobre_outro_setor_e_registra_substituicao(
    client, ponto, db, monkeypatch
):
    relogio(monkeypatch, f"{DIA} 06:00")
    url, h, p3 = ponto["url"], ponto["h"], ponto["p3"]

    def busca(ini, fim, day=DIA, setor=None):
        r = client.get(
            f"{url}/coverage-candidates",
            headers=h,
            params={"day": day, "sector_id": setor or ponto["caixa"], "start": ini, "end": fim},
        )
        assert r.status_code == 200, r.text
        return {c["employee_id"]: c for c in r.json()["candidates"]}

    def registra(ini, fim, crid, aceito=True, day=DIA, quem=None):
        return client.post(
            f"{url}/substitutions",
            headers=h,
            json={
                "day": day,
                "sector_id": ponto["caixa"],
                "start_minute": ini,
                "end_minute": fim,
                "substitute_id": quem or p3,
                "absent_employee_id": ponto["p"][0],
                "accepted": aceito,
                "client_request_id": crid,
            },
        )

    # 10h às 11h (intervalo da Pessoa 0): a padaria exige 1 das 8h às 12h e só tem a Pessoa 3.
    c = busca(600, 660)
    assert c[p3]["kind"] == "remanejar" and not c[p3]["ok"] and "Padaria abaixo do mínimo" in c[p3]["text"]
    assert ponto["p"][1] not in c and ponto["p"][2] not in c  # mesmo setor; sem vínculo no dia
    r = registra(600, 660, "req-sub-001")
    assert r.status_code == 422 and "Padaria" in r.json()["detail"]

    # 16h às 17h (intervalo da Pessoa 1): a padaria não exige ninguém, a Pessoa 3 pode ir.
    c = busca(960, 1020)
    assert c[p3]["ok"] and c[p3]["kind"] == "remanejar" and c[p3]["extra_minutes"] == 0
    assert registra(960, 1020, "req-sub-002", aceito=False).status_code == 422
    r = registra(960, 1020, "req-sub-003")
    assert r.status_code == 201 and r.json()["kind"] == "remanejar", r.text
    assert registra(960, 1020, "req-sub-003").json()["id"] == r.json()["id"]
    d = _dia(client, ponto)
    assert not [g for g in d["gaps"] if g["sector_name"] == "Caixa" and g["start_minute"] == 960]
    assert [s["substitute_name"] for s in d["substitutions"]] == ["Pessoa 3"]
    assert registra(960, 1020, "req-sub-004").status_code == 422  # já coberto: não há falta
    # 13h às 14h o caixa tem as Pessoas 0 e 1: a Pessoa 3 poderia ir, mas não há falta para cobrir.
    assert busca(780, 840)[p3]["ok"]
    r = registra(780, 840, "req-sub-005")
    assert r.status_code == 422 and "Não há falta" in r.json()["detail"]

    # Domingo 20: quem trabalhou no domingo 13 não pode ser chamado de folga (domingo alternado).
    c = busca(360, 480, day="2026-12-20")
    assert c[ponto["p"][0]]["kind"] == "chamar_de_folga" and not c[ponto["p"][0]]["ok"]
    assert "domingo" in c[ponto["p"][0]]["text"].lower()
    # Pessoa 2 (começou no dia 20, de folga) pode cobrir 2h, com as horas adicionais informadas.
    assert c[ponto["p"][2]]["ok"] and c[ponto["p"][2]]["extra_minutes"] == 120

    # Dia que já passou e dia sem escala publicada.
    assert (
        client.get(
            f"{url}/coverage-candidates",
            headers=h,
            params={"day": "2026-12-16", "sector_id": ponto["caixa"], "start": 600, "end": 660},
        ).status_code
        == 422
    )
    assert (
        client.get(
            f"{url}/coverage-candidates",
            headers=h,
            params={"day": "2026-12-28", "sector_id": ponto["caixa"], "start": 600, "end": 660},
        ).status_code
        == 422
    )


def test_isolamento_e_permissoes_da_assiduidade(client, ponto, world, db, monkeypatch):
    relogio(monkeypatch, f"{DIA} 08:00")
    url = ponto["url"]
    assert client.get(f"{url}/day", headers=ponto["hp"]).status_code == 403  # operador só vê o próprio ponto
    assert client.get(f"{url}/day", headers=auth(client, "auditor@a.com")).status_code == 200
    estranho = auth(client, "admin@b.com")
    for caminho in (
        "day",
        "occurrences?start=2026-12-17&end=2026-12-17",
        f"coverage-candidates?day={DIA}&sector_id={ponto['caixa']}&start=600&end=660",
    ):
        assert client.get(f"{url}/{caminho}", headers=estranho).status_code == 404, caminho
    make_user(db, world["org_a"], "gerente.a2@a.com", Role.MANAGER, world["store_a2"])
    assert client.get(f"{url}/day", headers=auth(client, "gerente.a2@a.com")).status_code == 404
    gerente = auth(client, "gerente.a1@a.com")
    d = client.get(f"{url}/day", headers=gerente)
    assert d.status_code == 200 and d.json()["store_name"] == "Loja A1"
    # Sem escala publicada: o dia aparece vazio, sem inventar ninguém.
    vazio = client.get(f"{url}/day", params={"day": "2027-01-10"}, headers=gerente).json()
    assert (
        vazio["published"] is False
        and vazio["people"] == []
        and vazio["gaps"] == []
        and vazio["now_minute"] is None
    )
