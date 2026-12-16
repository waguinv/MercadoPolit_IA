"""Etapa 6.5: apuração do ponto, espelho, fechamento do mês e indicadores.

Só dados fictícios ("Pessoa 0"...). A Pessoa 0 faz o turno A (06:00 às 15:48, intervalo de 1h às 10:00:
528 minutos previstos) de 16 a 19 e em 21/12; folga em 20 e 22/12.
"""

from sqlalchemy import select

from app.models.audit import AuditEvent
from tests.conftest import auth
from tests.test_workforce_attendance import _marcar, ponto, relogio  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_schedule import _put, esc  # noqa: F401

MES = "2026-12"


def _marca(client, pt, monkeypatch, quando, kind, crid):
    relogio(monkeypatch, quando)
    r = _marcar(client, pt, kind, crid)
    assert r.status_code == 201, r.text


def _decide(client, pt, emp, day, kind, crid, **extra):
    return client.post(
        f"{pt['url']}/occurrences",
        json={"employee_id": emp, "day": day, "kind": kind, "client_request_id": crid, **extra},
        headers=pt["h"],
    )


def _jornadas(client, pt, monkeypatch):
    p0 = pt["p"][0]
    for hora, kind in (
        ("06:03", "entrada"),
        ("10:00", "saida_intervalo"),
        ("11:00", "volta_intervalo"),
        ("15:50", "saida"),
    ):
        _marca(client, pt, monkeypatch, f"2026-12-17 {hora}", kind, f"req-m17-{kind}")
    for hora, kind in (
        ("04:40", "entrada"),
        ("10:00", "saida_intervalo"),
        ("11:00", "volta_intervalo"),
        ("17:00", "saida"),
    ):
        _marca(client, pt, monkeypatch, f"2026-12-18 {hora}", kind, f"req-m18-{kind}")
    _marca(client, pt, monkeypatch, "2026-12-20 08:00", "entrada", "req-m20-entrada")
    _marca(client, pt, monkeypatch, "2026-12-20 12:00", "saida", "req-m20-saida")
    _marca(client, pt, monkeypatch, "2026-12-21 06:00", "entrada", "req-m21-entrada")
    # Folga em 22/12: chamada das 21h à 01h; a saída depois da meia-noite fica na jornada do dia 22.
    _marca(client, pt, monkeypatch, "2026-12-22 21:00", "entrada", "req-m22-entrada")
    _marca(client, pt, monkeypatch, "2026-12-23 01:00", "saida", "req-m22-saida")
    return p0


def _espelho(client, pt, h=None):
    r = client.get(f"{pt['url']}/timesheet/{pt['p'][0]}", params={"month": MES}, headers=h or pt["h"])
    assert r.status_code == 200, r.text
    return {d["day"]: d for d in r.json()["days"]}, r.json()


def test_espelho_separa_extras_noturno_folga_e_pendencias(client, ponto, monkeypatch):  # noqa: F811
    p0 = _jornadas(client, ponto, monkeypatch)

    relogio(monkeypatch, "2026-12-21 12:00")
    dias, _ = _espelho(client, ponto)
    assert dias["2026-12-21"]["status"] == "em_andamento"
    assert dias["2026-12-23"]["status"] == "futuro" or dias["2026-12-23"]["planned"] == "Sem escala publicada"

    relogio(monkeypatch, "2027-01-02 10:00")
    dias, tudo = _espelho(client, ponto)
    d17 = dias["2026-12-17"]
    # 06:03 e 15:50: variações de 3 e 2 minutos ficam dentro da tolerância (CLT art. 58 § 1º).
    assert d17["worked_minutes"] == 527 and d17["diff_minutes"] == 0 and d17["extra_minutes"] == 0
    assert d17["punches"][0] == "Entrada 06:03" and d17["status"] == "ok"
    d18 = dias["2026-12-18"]
    assert d18["worked_minutes"] == 680 and d18["extra_minutes"] == 152 and d18["short_minutes"] == 0
    assert d18["night_minutes"] == 20 and d18["night_reduced_minutes"] == 23
    assert any("2h" in a for a in d18["alerts"])
    d20 = dias["2026-12-20"]  # folga na escala: horas em folga, não "extra de dia normal"
    assert d20["special_minutes"] == 240 and d20["special_reason"] == "folga" and d20["extra_minutes"] == 0
    assert dias["2026-12-21"]["status"] == "incompleta"  # entrou e não marcou a saída
    assert dias["2026-12-16"]["status"] == "pendente" and dias["2026-12-19"]["status"] == "pendente"
    d22 = dias["2026-12-22"]
    assert (
        d22["worked_minutes"] == 240 and d22["night_minutes"] == 180 and d22["night_reduced_minutes"] == 206
    )
    assert d22["special_reason"] == "folga" and dias["2026-12-01"]["status"] == "sem_escala"
    assert tudo["totals"]["pending"] == 3 and not tudo["closed"]

    # O gestor decide e corrige: a marcação recebida não muda.
    assert (
        _decide(
            client, ponto, p0, "2026-12-16", "falta_justificada", "req-ts-001", note="Atestado"
        ).status_code
        == 201
    )
    assert _decide(client, ponto, p0, "2026-12-19", "falta_injustificada", "req-ts-002").status_code == 201
    r = _decide(
        client,
        ponto,
        p0,
        "2026-12-21",
        "correcao_ponto",
        "req-ts-003",
        corrected_kind="saida",
        corrected_minute=948,
    )
    assert r.status_code == 201, r.text
    dias, tudo = _espelho(client, ponto)
    d21 = dias["2026-12-21"]
    assert (
        d21["worked_minutes"] == 528
        and d21["diff_minutes"] == 0
        and "Saída 15:48 (corrigida)" in d21["punches"]
    )
    assert any("Intervalo não marcado" in a for a in d21["alerts"])  # vale o intervalo previsto
    assert dias["2026-12-16"]["status"] == "falta" and dias["2026-12-16"]["worked_minutes"] == 0
    t = tudo["totals"]
    assert t == {
        "planned_minutes": 5 * 528,
        "worked_minutes": 527 + 680 + 240 + 528 + 240,
        "extra_minutes": 152,
        "special_minutes": 480,
        "night_minutes": 200,
        "night_reduced_minutes": 229,
        "short_minutes": 0,
        "balance_minutes": 152 + 480,
        "days_worked": 5,
        "faltas_injustificadas": 1,
        "faltas_justificadas": 1,
        "faltas_em_analise": 0,
        "atrasos": 0,
        "pending": 0,
    }

    # A própria pessoa vê o mesmo espelho; quem não está ligado à equipe recebe 404.
    meu = client.get("/api/v1/workforce/me/timesheet", params={"month": MES}, headers=ponto["hp"]).json()
    assert meu["totals"] == t and meu["full_name"] == tudo["full_name"]
    assert (
        client.get("/api/v1/workforce/me/timesheet", params={"month": MES}, headers=ponto["h"]).status_code
        == 404
    )
    assert (
        client.get(
            "/api/v1/workforce/me/timesheet", params={"month": "2026-13"}, headers=ponto["hp"]
        ).status_code
        == 422
    )


def _resolve_pendencias(client, pt):
    r = client.get(
        f"{pt['url']}/occurrences", params={"start": "2026-12-01", "end": "2026-12-31"}, headers=pt["h"]
    )
    for i, p in enumerate(r.json()["pending"]):
        assert p["reason"] == "sem_entrada", p
        assert (
            _decide(
                client, pt, p["employee_id"], p["day"], "falta_em_analise", f"req-pend-{i:03d}"
            ).status_code
            == 201
        )


def test_fechamento_exige_mes_encerrado_sem_pendencias_e_trava_o_mes(client, ponto, monkeypatch, db):  # noqa: F811
    p0 = ponto["p"][0]
    url = ponto["url"]
    relogio(monkeypatch, "2026-12-20 10:00")
    m = client.get(f"{url}/months/{MES}", headers=ponto["h"]).json()
    assert not m["can_close"] and any("31/12/2026" in b for b in m["blockers"])
    fecha = {"month": MES, "client_request_id": "req-fecha-001"}
    assert client.post(f"{url}/closings", json=fecha, headers=ponto["h"]).status_code == 422

    relogio(monkeypatch, "2027-01-02 10:00")
    m = client.get(f"{url}/months/{MES}", headers=ponto["h"]).json()
    assert not m["can_close"] and any("Ocorrências" in b for b in m["blockers"])
    assert any("sem escala publicada" in w for w in m["warnings"])
    _resolve_pendencias(client, ponto)
    m = client.get(f"{url}/months/{MES}", headers=ponto["h"]).json()
    assert m["can_close"] and m["blockers"] == [] and m["totals"]["faltas_em_analise"] == 15

    # Operador e auditor não fecham.
    assert client.post(f"{url}/closings", json=fecha, headers=auth(client, "op@a.com")).status_code == 403
    r = client.post(f"{url}/closings", json=fecha, headers=auth(client, "manager@a.com"))
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["version"] == 1 and c["state"] == "fechado" and len(c["content_hash"]) == 64 and c["people"] == 4
    assert (
        client.post(f"{url}/closings", json=fecha, headers=ponto["h"]).json()["id"] == c["id"]
    )  # idempotente
    r = client.post(
        f"{url}/closings", json={**fecha, "client_request_id": "req-fecha-002"}, headers=ponto["h"]
    )
    assert r.status_code == 409

    # Mês fechado: nem decisão nem correção da escala daqueles dias.
    r = _decide(client, ponto, p0, "2026-12-17", "atraso", "req-ts-100", minutes=10)
    assert r.status_code == 409 and "fechado" in r.json()["detail"]
    sid = ponto["esc"]["id"]
    g = client.get(f"/api/v1/workforce/schedules/{sid}", headers=ponto["h"]).json()
    g = client.post(
        f"/api/v1/workforce/schedules/{sid}/reopen",
        json={"version": g["schedule"]["version"]},
        headers=ponto["h"],
    ).json()
    v = _put(
        client,
        ponto,
        [{"employee_id": p0, "day": "2026-12-18", "kind": "folga"}],
        version=g["schedule"]["version"],
    ).json()["schedule"]["version"]
    r = client.post(
        f"/api/v1/workforce/schedules/{sid}/publish",
        json={"version": v, "alert_decision": "Teste", "reason": "Troca depois do fechamento"},
        headers=ponto["h"],
    )
    assert r.status_code == 409 and "fechado" in r.json()["detail"], r.text

    # Planilha de conferência só do mês fechado, com a assinatura.
    r = client.get(f"{url}/months/{MES}/csv", headers=auth(client, "auditor@a.com"))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert (
        "Pessoa 0" in r.text
        and c["content_hash"] in r.text
        and "ponto_2026-12_v1.csv" in r.headers["content-disposition"]
    )

    # Reabrir: só admin e com motivo; a versão fechada fica guardada.
    motivo = {"reason": "Atestado entregue depois", "client_request_id": "req-reabre-01"}
    assert (
        client.post(
            f"{url}/months/{MES}/reopen", json=motivo, headers=auth(client, "manager@a.com")
        ).status_code
        == 403
    )
    r = client.post(f"{url}/months/{MES}/reopen", json={**motivo, "reason": "  "}, headers=ponto["h"])
    assert r.status_code == 422
    r = client.post(f"{url}/months/{MES}/reopen", json=motivo, headers=ponto["h"])
    assert (
        r.status_code == 200
        and r.json()["state"] == "reaberto"
        and r.json()["reopen_reason"] == motivo["reason"]
    )
    assert (
        client.post(f"{url}/months/{MES}/reopen", json=motivo, headers=ponto["h"]).status_code == 200
    )  # repetido
    assert client.get(f"{url}/months/{MES}/csv", headers=ponto["h"]).status_code == 409
    r = _decide(
        client,
        ponto,
        p0,
        "2026-12-16",
        "falta_justificada",
        "req-ts-101",
        note="Atestado",
        supersedes_id=_atual(client, ponto, p0),
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"{url}/closings", json={**fecha, "client_request_id": "req-fecha-003"}, headers=ponto["h"]
    )
    assert r.status_code == 201 and r.json()["version"] == 2 and r.json()["content_hash"] != c["content_hash"]
    m = client.get(f"{url}/months/{MES}", headers=ponto["h"]).json()
    assert [x["version"] for x in m["history"]] == [2, 1] and m["closing"]["version"] == 2

    acoes = [a.action for a in db.scalars(select(AuditEvent).where(AuditEvent.action.like("wf.month.%")))]
    assert acoes.count("wf.month.closed") == 2 and acoes.count("wf.month.reopened") == 1


def _atual(client, pt, emp):
    r = client.get(
        f"{pt['url']}/occurrences", params={"start": "2026-12-16", "end": "2026-12-16"}, headers=pt["h"]
    )
    return next(o["id"] for o in r.json()["decisions"] if o["employee_id"] == emp and not o["superseded"])


def test_indicadores_com_formula_e_denominadores(client, ponto, monkeypatch):  # noqa: F811
    _marca(client, ponto, monkeypatch, "2026-12-17 06:03", "entrada", "req-i17-entrada")
    _marca(client, ponto, monkeypatch, "2026-12-17 15:50", "saida", "req-i17-saida")
    _marca(client, ponto, monkeypatch, "2026-12-18 06:20", "entrada", "req-i18-entrada")  # 20 min depois
    relogio(monkeypatch, "2026-12-19 12:00")
    url = ponto["url"]
    r = client.get(
        f"{url}/indicators", params={"start": "2026-12-16", "end": "2026-12-19"}, headers=ponto["h"]
    )
    assert r.status_code == 200, r.text
    i = r.json()
    assert i["closed_days"] == 3 and i["end"] == "2026-12-19"
    assert i["punctuality"] == {**i["punctuality"], "numerator": 1, "denominator": 2, "value": 50.0}
    assert i["pending"] == 7  # Pessoa 0 em 16/12; Pessoas 1 e 3 nos três dias
    assert (
        i["coverage_planned"]["value"] is not None
        and i["coverage_actual"]["value"] < i["coverage_planned"]["value"]
    )
    assert "÷" in i["coverage_actual"]["formula"] and {s["sector_name"] for s in i["sectors"]} == {
        "Caixa",
        "Padaria",
    }
    assert i["uncovered_minutes"] == i["coverage_actual"]["denominator"] - i["coverage_actual"]["numerator"]

    # Período sem base: "Sem dados" (valor nulo), nunca 0% ou 100% inventado.
    vazio = client.get(
        f"{url}/indicators", params={"start": "2026-12-01", "end": "2026-12-05"}, headers=ponto["h"]
    ).json()
    assert vazio["punctuality"]["value"] is None and vazio["coverage_actual"]["value"] is None
    assert (
        client.get(
            f"{url}/indicators", params={"start": "2026-11-01", "end": "2026-12-19"}, headers=ponto["h"]
        ).status_code
        == 422
    )


def test_isolamento_e_permissoes_do_fechamento(client, ponto, world, monkeypatch):  # noqa: F811
    relogio(monkeypatch, "2026-12-19 10:00")
    dias, _ = _espelho(client, ponto)
    assert dias["2026-12-22"]["status"] == "folga" and dias["2026-12-21"]["status"] == "futuro"
    relogio(monkeypatch, "2027-01-02 10:00")
    url, p0 = ponto["url"], ponto["p"][0]
    params = {"start": "2026-12-16", "end": "2026-12-19"}
    op = auth(client, "op@a.com")
    assert client.get(f"{url}/indicators", params=params, headers=op).status_code == 403
    assert client.get(f"{url}/months/{MES}", headers=op).status_code == 403
    assert client.get(f"{url}/timesheet/{p0}", params={"month": MES}, headers=op).status_code == 403
    b = auth(client, "admin@b.com")
    assert client.get(f"{url}/indicators", params=params, headers=b).status_code == 404
    assert client.get(f"{url}/months/{MES}", headers=b).status_code == 404
    outra = f"/api/v1/stores/{world['store_a2'].id}/workforce"
    assert client.get(f"{outra}/timesheet/{p0}", params={"month": MES}, headers=ponto["h"]).status_code == 404
    assert client.get(f"{url}/months/2027-02", headers=ponto["h"]).status_code == 422  # ainda não começou
    assert client.get(f"{url}/months/2027-1", headers=ponto["h"]).status_code == 422
