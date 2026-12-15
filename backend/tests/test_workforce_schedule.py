"""Etapa 6.2: validador da escala, cobertura por faixa e grade manual. Dados fictícios: nenhum nome real."""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models import AuditEvent, Role
from app.services import workforce_check as wc
from app.services import workforce_rules as wr
from tests.conftest import auth, make_user

CLT = {r.key: r.default for r in wr.CATALOG}
CAIXA, PADARIA = uuid.uuid4(), uuid.uuid4()
D0 = date(2026, 12, 16)  # quarta-feira


def regras(**muda):
    valores = {**CLT, **muda}
    return lambda _d: valores


def pessoa(setor=CAIXA, habilidades=(), inicio=date(2026, 1, 1), regime="5x2"):
    return wc.Person(uuid.uuid4(), setor, set(habilidades), [wc.Contract(inicio, None, regime, 2640)])


def turno(p, dia, ini, fim, pausa=60, pausa_ini=None, setor=None):
    return wc.Cell(p.id, dia, "turno", setor or p.sector_id, ini, fim, pausa, pausa_ini, "X")


def folga(p, dia):
    return wc.Cell(p.id, dia, "folga")


def validar(pessoas, celulas, fim=None, demandas=(), feriados=None, limites=None, week_start=2, **muda):
    return wc.validate(D0, fim or D0 + timedelta(days=6), week_start, pessoas, celulas, list(demandas),
                       feriados or {}, limites or {}, regras(**muda))


def regras_de(rep, p=None):
    return [i.rule for i in rep.issues if p is None or i.employee_id == p.id]


# ---------- testes de aceitação da referência ----------

def test_saida_22h_e_volta_06h_tem_8h_de_descanso_e_bloqueia():
    p = pessoa()
    rep = validar([p], [turno(p, D0, 13 * 60, 22 * 60), turno(p, D0 + timedelta(1), 6 * 60, 15 * 60)], fim=D0 + timedelta(1))
    falha = [i for i in rep.issues if i.rule == "descanso_entre_jornadas_min"]
    assert len(falha) == 1 and falha[0].severity == wc.OBRIGATORIA and "08h00" in falha[0].message


def test_turno_que_passa_da_meia_noite_conta_o_descanso_pela_linha_do_tempo():
    p = pessoa()
    rep = validar([p], [turno(p, D0, 18 * 60, 2 * 60), turno(p, D0 + timedelta(1), 12 * 60, 20 * 60)], fim=D0 + timedelta(1))
    assert "descanso_entre_jornadas_min" in regras_de(rep)  # sai 02h, volta 12h: 10h
    rep = validar([p], [turno(p, D0, 18 * 60, 2 * 60), turno(p, D0 + timedelta(1), 13 * 60, 21 * 60)], fim=D0 + timedelta(1))
    assert "descanso_entre_jornadas_min" not in regras_de(rep)  # 11h exatas


def test_dois_caixas_exigidos_e_um_em_pausa_de_30_min_sem_substituto_da_30_min_descobertos():
    a, b = pessoa(), pessoa()
    dem = [wc.Demand(CAIXA, 127, None, 9 * 60, 12 * 60, 2)]
    celulas = [turno(a, D0, 8 * 60, 14 * 60, 30, 10 * 60), turno(b, D0, 8 * 60, 12 * 60, 0)]
    rep = validar([a, b], celulas, fim=D0, demandas=dem)
    assert [(g.start, g.end, g.required, g.scheduled, g.minutes) for g in rep.gaps] == [(600, 630, 2, 1, 30)]
    cob = rep.coverage[0]
    assert (cob.required_minutes, cob.covered_minutes) == (360, 330)


def test_pessoa_habilitada_em_dois_setores_conta_em_um_so_e_aponta_a_outra_lacuna():
    p = pessoa(habilidades=[PADARIA])
    dem = [wc.Demand(CAIXA, 127, None, 8 * 60, 12 * 60, 1), wc.Demand(PADARIA, 127, None, 8 * 60, 12 * 60, 1)]
    rep = validar([p], [turno(p, D0, 8 * 60, 12 * 60, 0)], fim=D0, demandas=dem)
    assert [(g.sector_id, g.minutes) for g in rep.gaps] == [(PADARIA, 240)]


def test_celula_em_setor_sem_habilitacao_nao_conta_na_cobertura():
    p = pessoa()
    dem = [wc.Demand(PADARIA, 127, None, 8 * 60, 12 * 60, 1)]
    rep = validar([p], [turno(p, D0, 8 * 60, 12 * 60, 0, setor=PADARIA)], fim=D0, demandas=dem)
    assert "habilitacao" in regras_de(rep) and [g.minutes for g in rep.gaps] == [240]


def test_saida_ate_21h_em_24_12_bloqueia_turno_ate_22h_e_informa_21h():
    p = pessoa()
    dia = date(2026, 12, 24)
    limites = {dia: (21 * 60, "fechamento antecipado")}
    rep = wc.validate(dia, dia, 3, [p], [turno(p, dia, 12 * 60 + 12, 22 * 60)], [], {}, limites, regras())
    falha = [i for i in rep.issues if i.rule == "saida_maxima_data"]
    assert len(falha) == 1 and "21:00" in falha[0].message and "22:00" in falha[0].message
    rep = wc.validate(dia, dia, 3, [p], [turno(p, dia, 11 * 60 + 12, 21 * 60)], [], {}, limites, regras())
    assert "saida_maxima_data" not in regras_de(rep)


def test_natal_sem_acordo_bloqueia_a_alocacao():
    p = pessoa()
    natal = date(2026, 12, 25)
    rep = wc.validate(natal, natal, 4, [p], [turno(p, natal, 6 * 60, 15 * 60 + 48)], [], {natal: "Natal"}, {}, regras())
    assert "feriado_exige_autorizacao" in regras_de(rep) and rep.blocking
    rep = wc.validate(natal, natal, 4, [p], [folga(p, natal)], [], {natal: "Natal"}, {}, regras())
    assert rep.blocking == []
    rep = wc.validate(natal, natal, 4, [p], [turno(p, natal, 6 * 60, 15 * 60 + 48)], [], {natal: "Natal"}, {},
                      regras(feriado_exige_autorizacao=False))
    assert "feriado_exige_autorizacao" not in regras_de(rep)


# ---------- demais regras ----------

def test_sete_dias_seguidos_bloqueiam_e_seis_nao():
    p = pessoa(regime="6x1")
    seis = [turno(p, D0 + timedelta(i), 8 * 60, 14 * 60, 15) for i in range(6)]
    assert "dias_seguidos_max" not in regras_de(validar([p], seis, fim=D0 + timedelta(6)))
    sete = seis + [turno(p, D0 + timedelta(6), 8 * 60, 14 * 60, 15)]
    assert "dias_seguidos_max" in regras_de(validar([p], sete, fim=D0 + timedelta(6)))


def test_5x2_com_6_dias_na_semana_bloqueia_e_carga_vira_alerta():
    p = pessoa()
    semana = [turno(p, D0 + timedelta(i), 6 * 60, 15 * 60 + 48, 60, 600) for i in range(5)]
    semana += [folga(p, D0 + timedelta(5)), folga(p, D0 + timedelta(6))]
    rep = validar([p], semana)
    assert rep.blocking == [] and rep.issues == []  # 5 x 8h48 = 44h exatas
    semana[5] = turno(p, D0 + timedelta(5), 6 * 60, 15 * 60 + 48, 60, 600)
    rep = validar([p], semana)
    assert "regime" in regras_de(rep)
    extra = [i for i in rep.issues if i.rule == "carga_semanal"]
    assert extra and extra[0].severity == wc.ALERTA and "além da carga" in extra[0].message


def test_semana_incompleta_nas_pontas_nao_entra_na_conta_semanal():
    p = pessoa()
    tres = [turno(p, D0 + timedelta(i), 6 * 60, 15 * 60 + 48, 60) for i in range(3)]
    rep = validar([p], tres, fim=D0 + timedelta(2), week_start=0)  # semanas começam na segunda
    assert "regime" not in regras_de(rep) and "carga_semanal" not in regras_de(rep)
    assert any("incompletas" in n for n in rep.notes)


def test_domingos_alternados_e_folga_a_cada_tres_semanas():
    p = pessoa(regime="6x1")
    domingos = [date(2026, 12, 20) + timedelta(weeks=i) for i in range(3)]
    fim = domingos[-1]
    dois = [turno(p, d, 8 * 60, 14 * 60, 15) for d in domingos[:2]]
    assert "domingo_folga_quinzenal" in regras_de(validar([p], dois, fim=fim))
    sem_quinzenal = validar([p], dois, fim=fim, domingo_folga_quinzenal=False)
    assert regras_de(sem_quinzenal).count("domingo_folga_a_cada_semanas") == 0
    tres = [turno(p, d, 8 * 60, 14 * 60, 15) for d in domingos]
    assert "domingo_folga_a_cada_semanas" in regras_de(validar([p], tres, fim=fim, domingo_folga_quinzenal=False))


def test_dia_sem_definicao_sem_vinculo_e_sem_habilitacao():
    p = pessoa(inicio=D0 + timedelta(1))
    rep = validar([p], [turno(p, D0, 8 * 60, 12 * 60, 0), turno(p, D0 + timedelta(1), 8 * 60, 12 * 60, 0, setor=PADARIA)],
                  fim=D0 + timedelta(2))
    assert set(regras_de(rep)) >= {"sem_vinculo", "habilitacao", "dia_sem_definicao"}
    vazio = [i for i in rep.issues if i.rule == "dia_sem_definicao"][0]
    assert "1 dia(s)" in vazio.message  # D0 é antes do vínculo: não conta como dia vazio


def test_faixa_cadastrada_para_a_data_substitui_a_do_dia_da_semana():
    p = pessoa()
    dem = [wc.Demand(CAIXA, 127, None, 6 * 60, 22 * 60, 2), wc.Demand(CAIXA, 127, D0, 6 * 60, 12 * 60, 0)]
    rep = validar([p], [], fim=D0, demandas=dem)
    assert rep.gaps == [] and rep.coverage[0].percent is None
    rep = validar([p], [], fim=D0 + timedelta(1), demandas=dem)
    assert [g.day for g in rep.gaps] == [D0 + timedelta(1)]


def test_regra_da_loja_vale_no_validador():
    p = pessoa()
    celulas = [turno(p, D0, 13 * 60, 22 * 60), turno(p, D0 + timedelta(1), 8 * 60, 17 * 60)]
    assert "descanso_entre_jornadas_min" in regras_de(validar([p], celulas, fim=D0 + timedelta(1)))
    assert "descanso_entre_jornadas_min" not in regras_de(
        validar([p], celulas, fim=D0 + timedelta(1), descanso_entre_jornadas_min=600))


# ---------- API ----------

@pytest.fixture()
def esc(client, world, db):
    make_user(db, world["org_a"], "gerente.a1@a.com", Role.MANAGER, world["store_a1"])
    make_user(db, world["org_a"], "auditor@a.com", Role.AUDITOR)
    h = auth(client, "admin@a.com")
    sid = world["store_a1"].id
    url = f"/api/v1/stores/{sid}/workforce"
    caixa = client.post(f"{url}/sectors", json={"name": "Caixa"}, headers=h).json()["id"]
    padaria = client.post(f"{url}/sectors", json={"name": "Padaria"}, headers=h).json()["id"]
    a = client.post(f"{url}/shifts", json={"code": "A", "name": "Abertura", "start_minute": 360, "end_minute": 948,
                                            "break_minutes": 60, "break_start_minute": 600}, headers=h).json()["id"]
    f = client.post(f"{url}/shifts", json={"code": "F", "name": "Fechamento", "start_minute": 732, "end_minute": 1320,
                                            "break_minutes": 60, "break_start_minute": 960}, headers=h).json()["id"]
    pessoas = []
    for i, inicio in enumerate(["2026-12-01", "2026-12-01", "2026-12-20"]):
        body = {"client_request_id": f"req-pessoa-{i:03d}", "full_name": f"Pessoa {i}", "job_title": "Operador",
                "sector_id": caixa, "skill_sector_ids": [], "contract": {
                    "starts_on": inicio, "regime": "5x2", "weekly_minutes": 2640, "daily_break_minutes": 60}}
        pessoas.append(client.post(f"{url}/employees", json=body, headers=h).json()["id"])
    s = client.post(f"{url}/schedules", json={"client_request_id": "req-escala-001", "starts_on": "2026-12-16",
                                              "ends_on": "2026-12-22"}, headers=h)
    assert s.status_code == 201, s.text
    return {"h": h, "sid": sid, "url": url, "caixa": caixa, "padaria": padaria, "A": a, "F": f, "p": pessoas,
            "esc": s.json()}


def _put(client, esc, changes, version=None, headers=None):
    return client.put(f"/api/v1/workforce/schedules/{esc['esc']['id']}/cells",
                      json={"version": version or esc["esc"]["version"], "changes": changes},
                      headers=headers or esc["h"])


def test_escala_criada_e_idempotente_com_semana_comecando_no_inicio(client, esc):
    assert esc["esc"]["week_start"] == 2 and esc["esc"]["status"] == "rascunho" and esc["esc"]["version"] == 1
    url = f"{esc['url']}/schedules"
    corpo = {"client_request_id": "req-escala-001", "starts_on": "2026-12-16", "ends_on": "2026-12-22"}
    assert client.post(url, json=corpo, headers=esc["h"]).status_code == 200
    assert client.post(url, json={**corpo, "ends_on": "2026-12-23"}, headers=esc["h"]).status_code == 409
    longo = {"client_request_id": "req-escala-002", "starts_on": "2026-12-01", "ends_on": "2027-02-15"}
    assert client.post(url, json=longo, headers=esc["h"]).status_code == 422
    assert len(client.get(url, headers=esc["h"]).json()) == 1


def test_grade_mostra_pessoas_dias_e_relatorio(client, esc):
    g = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).json()
    assert len(g["days"]) == 7 and [s["code"] for s in g["shifts"]] == ["A", "F"]
    assert len(g["people"]) == 3  # a terceira começa no dia 20, dentro do período
    assert g["report"]["blocking"] == 5  # 3 pessoas com dias sem definição + 2 sem o histórico de antes


def test_editar_celulas_valida_e_devolve_conflitos(client, esc):
    p0 = esc["p"][0]
    r = _put(client, esc, [
        {"employee_id": p0, "day": "2026-12-16", "kind": "turno", "shift_id": esc["F"]},
        {"employee_id": p0, "day": "2026-12-17", "kind": "turno", "shift_id": esc["A"]},
    ])
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["schedule"]["version"] == 2 and len(g["cells"]) == 2
    descanso = [i for i in g["report"]["issues"] if i["rule"] == "descanso_entre_jornadas_min"]
    assert descanso and descanso[0]["employee_id"] == p0  # sai 22h e volta 06h
    cel = {c["day"]: c for c in g["cells"]}
    assert cel["2026-12-17"]["start_minute"] == 360 and cel["2026-12-17"]["sector_id"] == esc["caixa"]
    # limpar a célula
    r = _put(client, esc, [{"employee_id": p0, "day": "2026-12-17", "kind": "vazio"}], version=2)
    assert r.status_code == 200 and len(r.json()["cells"]) == 1


def test_duas_pessoas_na_mesma_versao_nao_se_sobrescrevem(client, esc):
    p0 = esc["p"][0]
    um = _put(client, esc, [{"employee_id": p0, "day": "2026-12-16", "kind": "folga"}], version=1)
    dois = _put(client, esc, [{"employee_id": p0, "day": "2026-12-16", "kind": "turno", "shift_id": esc["A"]}],
                version=1, headers=auth(client, "gerente.a1@a.com"))
    assert um.status_code == 200 and dois.status_code == 409
    g = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).json()
    assert [c["kind"] for c in g["cells"]] == ["folga"] and g["schedule"]["version"] == 2


def test_celula_impossivel_e_recusada(client, esc, world):
    p0, p2 = esc["p"][0], esc["p"][2]
    assert _put(client, esc, [{"employee_id": p0, "day": "2026-12-30", "kind": "folga"}]).status_code == 422
    assert _put(client, esc, [{"employee_id": p2, "day": "2026-12-16", "kind": "folga"}]).status_code == 422
    sem_hab = [{"employee_id": p0, "day": "2026-12-16", "kind": "turno", "shift_id": esc["A"],
                "sector_id": esc["padaria"]}]
    r = _put(client, esc, sem_hab)
    assert r.status_code == 422 and "Padaria" in r.json()["detail"]
    outro = client.post(f"/api/v1/stores/{world['store_a2'].id}/workforce/shifts", json={
        "code": "Z", "name": "Z", "start_minute": 480, "end_minute": 720, "break_minutes": 0}, headers=esc["h"]).json()
    assert _put(client, esc, [{"employee_id": p0, "day": "2026-12-16", "kind": "turno",
                               "shift_id": outro["id"]}]).status_code == 404
    g = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).json()
    assert g["cells"] == [] and g["schedule"]["version"] == 1  # nada gravado


def test_cobertura_e_lacuna_pela_api(client, esc):
    h = esc["h"]
    r = client.post(f"{esc['url']}/demands", json={"sector_id": esc["caixa"], "start_minute": 360,
                                                   "end_minute": 1320, "min_people": 1}, headers=h)
    assert r.status_code == 201
    assert client.post(f"{esc['url']}/demands", json={"sector_id": esc["caixa"], "start_minute": 600,
                                                      "end_minute": 600, "min_people": 1}, headers=h).status_code == 422
    g = _put(client, esc, [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "turno",
                            "shift_id": esc["A"]}]).json()
    lacunas = [x for x in g["report"]["gaps"] if x["day"] == "2026-12-16"]
    # A cobre 06:00-15:48 menos a pausa 10:00-11:00; faltam a pausa e 15:48-22:00
    assert [(x["start_minute"], x["end_minute"]) for x in lacunas] == [(600, 660), (948, 1320)]
    assert client.patch(f"/api/v1/workforce/demands/{r.json()['id']}", json={"min_people": 2},
                        headers=h).json()["min_people"] == 2
    assert client.delete(f"/api/v1/workforce/demands/{r.json()['id']}", headers=h).status_code == 204


def test_horario_maximo_em_data_e_unico_e_entra_na_grade(client, esc):
    h = esc["h"]
    lim = {"day": "2026-12-18", "latest_end_minute": 1260, "reason": "Teste de fechamento antecipado"}
    r = client.post(f"{esc['url']}/day-limits", json=lim, headers=h)
    assert r.status_code == 201
    assert client.post(f"{esc['url']}/day-limits", json=lim, headers=h).status_code == 409
    g = _put(client, esc, [{"employee_id": esc["p"][0], "day": "2026-12-18", "kind": "turno",
                            "shift_id": esc["F"]}]).json()
    assert any(i["rule"] == "saida_maxima_data" for i in g["report"]["issues"])
    assert [d["latest_end_minute"] for d in g["days"] if d["day"] == "2026-12-18"] == [1260]
    assert client.delete(f"/api/v1/workforce/day-limits/{r.json()['id']}",
                         headers=auth(client, "admin@b.com")).status_code == 404


def test_isolamento_e_permissoes_da_grade(client, esc, world):
    eid = esc["esc"]["id"]
    hb = auth(client, "admin@b.com")
    assert client.get(f"/api/v1/workforce/schedules/{eid}", headers=hb).status_code == 404
    assert _put(client, esc, [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "folga"}],
                headers=hb).status_code == 404
    assert client.get(f"/api/v1/stores/{esc['sid']}/workforce/schedules", headers=hb).status_code == 404
    ho, ha = auth(client, "op@a.com"), auth(client, "auditor@a.com")
    assert client.get(f"/api/v1/workforce/schedules/{eid}", headers=ho).status_code == 403
    assert client.get(f"/api/v1/workforce/schedules/{eid}", headers=ha).status_code == 200
    assert _put(client, esc, [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "folga"}],
                headers=ha).status_code == 403
    # gerente restrito à A1 não vê escala da A2
    outra = client.post(f"/api/v1/stores/{world['store_a2'].id}/workforce/schedules", json={
        "client_request_id": "req-escala-a2", "starts_on": "2026-12-16", "ends_on": "2026-12-22"},
        headers=esc["h"]).json()
    hg = auth(client, "gerente.a1@a.com")
    assert client.get(f"/api/v1/workforce/schedules/{outra['id']}", headers=hg).status_code == 404
    assert client.get(f"/api/v1/workforce/schedules/{eid}", headers=hg).status_code == 200
    url2 = f"/api/v1/stores/{world['store_a2'].id}/workforce"
    setor2 = client.post(f"{url2}/sectors", json={"name": "Caixa"}, headers=esc["h"]).json()["id"]
    p2 = client.post(f"{url2}/employees", headers=esc["h"], json={
        "client_request_id": "req-pessoa-a2", "full_name": "Pessoa A2", "job_title": "Operador", "sector_id": setor2,
        "contract": {"starts_on": "2026-12-01", "regime": "5x2", "weekly_minutes": 2640,
                     "daily_break_minutes": 60}}).json()["id"]
    mudanca = {"version": 1, "changes": [{"employee_id": p2, "day": "2026-12-16", "kind": "folga"}]}
    r = client.put(f"/api/v1/workforce/schedules/{outra['id']}/cells", headers=hg, json=mudanca)
    assert r.status_code == 404
    assert client.put(f"/api/v1/workforce/schedules/{outra['id']}/cells", headers=esc["h"],
                      json=mudanca).status_code == 200  # o administrador da empresa pode
    # pessoa de outra loja não entra na grade
    assert _put(client, esc, [{"employee_id": str(uuid.uuid4()), "day": "2026-12-16",
                               "kind": "folga"}]).status_code == 404


def test_auditoria_da_grade_sem_dado_pessoal(client, esc, db):
    _put(client, esc, [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "folga"}])
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "wf.schedule.cells_updated")).one()
    assert ev.details == {"cells": 1, "history_days": 0, "version": 2} and "Pessoa" not in str(ev.details)
