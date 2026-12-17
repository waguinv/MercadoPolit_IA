"""Módulo Escalas e Ponto, etapa 6.1. Dados fictícios: nenhum nome real."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.integrations import geocoding
from app.models import AuditEvent, Role, WfContract
from app.schemas.auth import cnpj_valido
from app.services import workforce_rules as wr
from tests.conftest import auth, make_user

CLT = {r.key: r.default for r in wr.CATALOG}


# ---------- regras puras ----------

def test_turno_de_abertura_tem_528_minutos_liquidos():
    chk = wr.check_shift(6 * 60, 15 * 60 + 48, 60, CLT)
    assert (chk.span_minutes, chk.worked_minutes, chk.problems) == (588, 528, [])


def test_turno_que_passa_da_meia_noite_pertence_ao_dia_em_que_comeca():
    chk = wr.check_shift(22 * 60, 6 * 60, 60, CLT)
    assert chk.crosses_midnight and chk.worked_minutes == 420


def test_intervalo_menor_que_o_minimo_bloqueia():
    chk = wr.check_shift(6 * 60, 15 * 60 + 48, 30, CLT)
    assert [p.rule for p in chk.blocking] == ["intervalo_acima_6h_min"]
    chk = wr.check_shift(8 * 60, 13 * 60, 0, CLT)  # 5h sem intervalo
    assert [p.rule for p in chk.blocking] == ["intervalo_4_a_6h_min"]
    assert wr.check_shift(8 * 60, 12 * 60, 0, CLT).problems == []  # até 4h não exige


def test_jornada_acima_de_10h_e_intervalo_acima_de_2h_bloqueiam():
    assert [p.rule for p in wr.check_shift(6 * 60, 17 * 60 + 30, 60, CLT).blocking] == ["horas_extras_max_dia_min"]
    assert [p.rule for p in wr.check_shift(8 * 60, 18 * 60, 150, CLT).blocking] == ["intervalo_max_min"]


def test_intervalo_fora_do_turno_bloqueia():
    assert [p.rule for p in wr.check_shift(6 * 60, 15 * 60 + 48, 60, CLT, 15 * 60).blocking] == ["intervalo_posicao"]
    assert wr.check_shift(6 * 60, 15 * 60 + 48, 60, CLT, 10 * 60).problems == []


def test_turno_invalido():
    with pytest.raises(wr.RuleValueError):
        wr.check_shift(600, 600, 0, CLT)
    with pytest.raises(wr.RuleValueError):
        wr.check_shift(600, 700, 100, CLT)


def test_regra_da_loja_vence_a_da_organizacao_que_vence_o_padrao_e_respeita_vigencia():
    def row(src, value, de, ate=None):
        return wr.RuleRow("intervalo_acima_6h_min", value, "cct", "x", wr.OBRIGATORIA, None, de, ate, src)

    rows = [row("organizacao", 45, date(2026, 1, 1)), row("loja", 30, date(2026, 6, 1), date(2026, 6, 30))]
    assert wr.effective_rules(rows, date(2025, 12, 31))["intervalo_acima_6h_min"].value == 60
    assert wr.effective_rules(rows, date(2026, 3, 1))["intervalo_acima_6h_min"].value == 45
    assert wr.effective_rules(rows, date(2026, 6, 15))["intervalo_acima_6h_min"].source == "loja"
    assert wr.effective_rules(rows, date(2026, 7, 1))["intervalo_acima_6h_min"].value == 45


def test_valor_de_regra_confere_tipo_e_faixa():
    assert wr.check_value("dias_seguidos_max", 6) == 6
    for chave, valor in (("dias_seguidos_max", True), ("dias_seguidos_max", 99), ("domingo_folga_quinzenal", 1),
                         ("inexistente", 1)):
        with pytest.raises(wr.RuleValueError):
            wr.check_value(chave, valor)


def test_feriados_nacionais_de_data_fixa():
    dias = {d for d, _ in wr.national_holidays(2026)}
    assert date(2026, 11, 20) in dias and date(2026, 12, 25) in dias and len(dias) == 9
    assert date(2026, 4, 3) not in dias  # Sexta-feira da Paixão não é nacional


def test_cnpj():
    assert cnpj_valido("11222333000181")
    assert not cnpj_valido("11222333000182") and not cnpj_valido("11111111111111")


# ---------- API ----------

@pytest.fixture()
def wf(client, world, db):
    """Loja A1 com setores Caixa e Padaria; gerente restrito à A1 e auditor."""
    make_user(db, world["org_a"], "gerente.a1@a.com", Role.MANAGER, world["store_a1"])
    make_user(db, world["org_a"], "auditor@a.com", Role.AUDITOR)
    h = auth(client, "admin@a.com")
    sid = world["store_a1"].id
    caixa = client.post(f"/api/v1/stores/{sid}/workforce/sectors", json={"name": "Caixa"}, headers=h).json()
    padaria = client.post(f"/api/v1/stores/{sid}/workforce/sectors", json={"name": "Padaria"}, headers=h).json()
    return {"h": h, "sid": sid, "caixa": caixa["id"], "padaria": padaria["id"]}


def _pessoa(wf, rid="req-00000001", nome="Pessoa Teste", **contrato):
    c = {"starts_on": "2026-12-16", "regime": "5x2", "weekly_minutes": 2640, "daily_break_minutes": 60}
    c.update(contrato)
    return {"client_request_id": rid, "full_name": nome, "job_title": "Operador de caixa",
            "sector_id": wf["caixa"], "skill_sector_ids": [wf["padaria"]], "contract": c}


def test_cadastra_pessoa_5x2_com_alerta_de_compensacao_e_sem_dado_pessoal_na_auditoria(client, wf, db):
    r = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees", json=_pessoa(wf), headers=wf["h"])
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["sector_name"] == "Caixa" and [s["name"] for s in e["skills"]] == ["Padaria"]
    assert [w["rule"] for w in e["warnings"]] == ["jornada_diaria_normal_min"]  # 8h48: acordo de compensação
    assert "Súmula 85" in e["warnings"][0]["message"]
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "wf.employee.created")).one()
    assert "Pessoa Teste" not in str(ev.details)


def test_cadastro_e_idempotente(client, wf):
    url = f"/api/v1/stores/{wf['sid']}/workforce/employees"
    a = client.post(url, json=_pessoa(wf), headers=wf["h"])
    b = client.post(url, json=_pessoa(wf), headers=wf["h"])
    assert (a.status_code, b.status_code) == (201, 200) and a.json()["id"] == b.json()["id"]
    assert client.post(url, json=_pessoa(wf, nome="Outra"), headers=wf["h"]).status_code == 409
    assert len(client.get(url, headers=wf["h"]).json()) == 1


def test_vinculo_que_viola_regra_obrigatoria_e_bloqueado(client, wf):
    url = f"/api/v1/stores/{wf['sid']}/workforce/employees"
    r = client.post(url, json=_pessoa(wf, daily_break_minutes=30), headers=wf["h"])
    assert r.status_code == 422 and "intervalo" in r.json()["detail"]
    assert client.post(url, json=_pessoa(wf, rid="req-00000002", weekly_minutes=2700),
                       headers=wf["h"]).status_code == 422
    assert client.get(url, headers=wf["h"]).json() == []


def test_setor_de_outra_loja_nao_serve(client, wf, world):
    h = wf["h"]
    outro = client.post(f"/api/v1/stores/{world['store_a2'].id}/workforce/sectors", json={"name": "Caixa"},
                        headers=h).json()
    body = _pessoa(wf)
    body["skill_sector_ids"] = [outro["id"]]
    assert client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees", json=body, headers=h).status_code == 404


def test_transicao_6x1_para_5x2_encerra_o_vinculo_anterior_na_vespera(client, wf, db):
    h = wf["h"]
    e = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees",
                    json=_pessoa(wf, starts_on="2025-03-01", regime="6x1", weekly_minutes=2640), headers=h).json()
    url = f"/api/v1/workforce/employees/{e['id']}/contracts"
    novo = {"starts_on": "2026-12-16", "regime": "5x2", "weekly_minutes": 2640, "daily_break_minutes": 60}
    r = client.post(url, json=novo, headers=h)
    assert r.status_code == 201, r.text
    hist = r.json()["contracts"]
    assert [(c["regime"], c["starts_on"], c["ends_on"]) for c in hist] == [
        ("5x2", "2026-12-16", None), ("6x1", "2025-03-01", "2026-12-15")]
    assert client.post(url, json={**novo, "starts_on": "2026-12-01"}, headers=h).status_code == 409
    assert len(db.scalars(select(WfContract)).all()) == 2


def test_vinculo_que_ainda_nao_comecou_e_corrigido_na_mesma_data(client, wf, db):
    h = wf["h"]
    futuro = (date.today().replace(day=1) + timedelta(days=70)).isoformat()
    e = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees",
                    json=_pessoa(wf, starts_on=futuro, regime="5x2", weekly_minutes=2640), headers=h).json()
    url = f"/api/v1/workforce/employees/{e['id']}/contracts"
    r = client.post(url, json={"starts_on": futuro, "regime": "5x2", "weekly_minutes": 2520,
                               "daily_break_minutes": 60}, headers=h)
    assert r.status_code == 201, r.text
    assert [(c["starts_on"], c["weekly_minutes"], c["ends_on"]) for c in r.json()["contracts"]] == [(futuro, 2520, None)]
    assert len(db.scalars(select(WfContract)).all()) == 1
    assert db.scalar(select(AuditEvent).where(AuditEvent.action == "wf.contract.corrected")) is not None
    # Vínculo que já começou não se corrige no lugar: a mudança vale a partir de uma data nova.
    e2 = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees",
                     json=_pessoa(wf, rid="req-00000002", nome="Outra Pessoa", starts_on="2025-03-01", regime="5x2", weekly_minutes=2640), headers=h).json()
    url2 = f"/api/v1/workforce/employees/{e2['id']}/contracts"
    assert client.post(url2, json={"starts_on": "2025-03-01", "regime": "5x2", "weekly_minutes": 2520,
                                   "daily_break_minutes": 60}, headers=h).status_code == 409


def test_desligamento_mantem_historico_e_tira_da_lista(client, wf):
    h = wf["h"]
    e = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees", json=_pessoa(wf), headers=h).json()
    r = client.post(f"/api/v1/workforce/employees/{e['id']}/terminate", json={"ends_on": "2027-01-31"}, headers=h)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert r.json()["contracts"][0]["ends_on"] == "2027-01-31"
    url = f"/api/v1/stores/{wf['sid']}/workforce/employees"
    assert client.get(url, headers=h).json() == []
    assert len(client.get(url + "?include_inactive=true", headers=h).json()) == 1
    assert client.post(f"/api/v1/workforce/employees/{e['id']}/terminate", json={"ends_on": "2027-02-01"},
                       headers=h).status_code == 409


def test_editar_pessoa_troca_lotacao_e_habilitacoes(client, wf):
    h = wf["h"]
    e = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees", json=_pessoa(wf), headers=h).json()
    r = client.patch(f"/api/v1/workforce/employees/{e['id']}",
                     json={"sector_id": wf["padaria"], "skill_sector_ids": [wf["caixa"]], "payroll_code": "123"},
                     headers=h).json()
    assert (r["sector_name"], [s["name"] for s in r["skills"]], r["payroll_code"]) == ("Padaria", ["Caixa"], "123")


def test_setor_com_pessoa_ativa_nao_desativa(client, wf):
    client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees", json=_pessoa(wf), headers=wf["h"])
    r = client.patch(f"/api/v1/workforce/sectors/{wf['caixa']}", json={"is_active": False}, headers=wf["h"])
    assert r.status_code == 409
    assert client.post(f"/api/v1/stores/{wf['sid']}/workforce/sectors", json={"name": "Caixa"},
                       headers=wf["h"]).status_code == 409


def test_isolamento_entre_empresas_e_lojas(client, wf, world):
    e = client.post(f"/api/v1/stores/{wf['sid']}/workforce/employees", json=_pessoa(wf), headers=wf["h"]).json()
    hb = auth(client, "admin@b.com")
    assert client.get(f"/api/v1/workforce/employees/{e['id']}", headers=hb).status_code == 404
    assert client.patch(f"/api/v1/workforce/employees/{e['id']}", json={"job_title": "x"}, headers=hb).status_code == 404
    assert client.get(f"/api/v1/stores/{wf['sid']}/workforce/employees", headers=hb).status_code == 404
    assert client.patch(f"/api/v1/workforce/sectors/{wf['caixa']}", json={"name": "x"}, headers=hb).status_code == 404
    # gerente restrito à A1 não enxerga a A2
    hg = auth(client, "gerente.a1@a.com")
    assert client.get(f"/api/v1/stores/{world['store_a2'].id}/workforce/employees", headers=hg).status_code == 404
    assert client.get(f"/api/v1/workforce/employees/{e['id']}", headers=hg).status_code == 200
    s2 = client.post(f"/api/v1/stores/{world['store_a2'].id}/workforce/sectors", json={"name": "Caixa"},
                     headers=wf["h"]).json()
    corpo = {**_pessoa(wf, rid="req-00000009"), "sector_id": s2["id"], "skill_sector_ids": []}
    e2 = client.post(f"/api/v1/stores/{world['store_a2'].id}/workforce/employees", json=corpo,
                     headers=wf["h"]).json()
    assert client.get(f"/api/v1/workforce/employees/{e2['id']}", headers=hg).status_code == 404
    assert client.patch(f"/api/v1/workforce/employees/{e2['id']}", json={"job_title": "x"},
                        headers=hg).status_code == 404
    assert client.patch(f"/api/v1/workforce/sectors/{s2['id']}", json={"name": "x"}, headers=hg).status_code == 404


def test_permissoes_por_perfil(client, wf):
    url = f"/api/v1/stores/{wf['sid']}/workforce/employees"
    ho, ha = auth(client, "op@a.com"), auth(client, "auditor@a.com")
    assert client.get(url, headers=ho).status_code == 403
    assert client.get(url, headers=ha).status_code == 200
    assert client.post(url, json=_pessoa(wf), headers=ha).status_code == 403
    assert client.post(url, json=_pessoa(wf), headers=auth(client, "gerente.a1@a.com")).status_code == 201


def test_turnos_validam_regras_e_codigo_unico(client, wf):
    url = f"/api/v1/stores/{wf['sid']}/workforce/shifts"
    a = {"code": "a", "name": "Abertura", "start_minute": 360, "end_minute": 948, "break_minutes": 60,
         "break_start_minute": 600}
    r = client.post(url, json=a, headers=wf["h"])
    assert r.status_code == 201 and r.json()["code"] == "A" and r.json()["worked_minutes"] == 528
    assert client.post(url, json=a, headers=wf["h"]).status_code == 409
    ruim = {**a, "code": "B", "break_minutes": 30, "break_start_minute": None}
    assert client.post(url, json=ruim, headers=wf["h"]).status_code == 422
    chk = client.post(url + "/check", json=ruim, headers=wf["h"]).json()
    assert chk["worked_minutes"] == 558 and chk["problems"][0]["severity"] == "obrigatoria"
    sid = r.json()["id"]
    assert client.patch(f"/api/v1/workforce/shifts/{sid}", json={"break_minutes": 20},
                        headers=wf["h"]).status_code == 422


def test_regra_da_convencao_muda_a_validacao_do_turno(client, wf):
    h = wf["h"]
    regra = {"key": "intervalo_acima_6h_min", "value": 30, "store_id": str(wf["sid"]), "origin": "cct",
             "reference": "CCT exemplo, cláusula 10", "valid_from": "2020-01-01"}
    r = client.post("/api/v1/workforce/rules", json=regra, headers=h)
    assert r.status_code == 201 and r.json()["validated"] is False and r.json()["severity"] == "obrigatoria"
    turno = {"code": "B", "name": "B", "start_minute": 360, "end_minute": 918, "break_minutes": 30}
    assert client.post(f"/api/v1/stores/{wf['sid']}/workforce/shifts", json=turno, headers=h).status_code == 201
    efetivas = {x["key"]: x for x in client.get(f"/api/v1/stores/{wf['sid']}/workforce/rules", headers=h).json()}
    assert efetivas["intervalo_acima_6h_min"]["source"] == "loja"
    assert efetivas["descanso_entre_jornadas_min"]["source"] == "padrao"
    v = client.post(f"/api/v1/workforce/rules/{r.json()['id']}/validate", headers=h).json()
    assert v["validated"] is True
    fim = client.post(f"/api/v1/workforce/rules/{r.json()['id']}/end", json={"valid_to": "2020-12-31"}, headers=h)
    assert fim.status_code == 200
    efetivas = {x["key"]: x for x in client.get(f"/api/v1/stores/{wf['sid']}/workforce/rules", headers=h).json()}
    assert efetivas["intervalo_acima_6h_min"]["value"] == 60


def test_regra_so_admin_e_com_valor_valido(client, wf, world):
    regra = {"key": "dias_seguidos_max", "value": 6, "origin": "empresa", "reference": "Política interna",
             "valid_from": "2026-01-01"}
    assert client.post("/api/v1/workforce/rules", json=regra, headers=auth(client, "manager@a.com")).status_code == 403
    assert client.post("/api/v1/workforce/rules", json={**regra, "value": True}, headers=wf["h"]).status_code == 409
    rb = client.post("/api/v1/workforce/rules", json={**regra, "store_id": str(world["store_b1"].id)},
                     headers=wf["h"])
    assert rb.status_code == 404
    r = client.post("/api/v1/workforce/rules", json=regra, headers=auth(client, "admin@b.com"))
    assert client.post(f"/api/v1/workforce/rules/{r.json()['id']}/validate", headers=wf["h"]).status_code == 404


def test_feriados_nacionais_carregam_uma_vez_e_aceitam_municipal(client, wf):
    h = wf["h"]
    base = f"/api/v1/stores/{wf['sid']}/workforce/holidays"
    assert len(client.post(base + "/national", json={"year": 2026}, headers=h).json()) == 9
    assert len(client.post(base + "/national", json={"year": 2026}, headers=h).json()) == 9
    mun = {"day": "2026-04-05", "name": "Aniversário da cidade", "scope": "municipal"}
    r = client.post(base, json=mun, headers=h)
    assert r.status_code == 201
    assert client.post(base, json=mun, headers=h).status_code == 409
    assert len(client.get(base + "?year=2026", headers=h).json()) == 10
    assert client.delete(f"/api/v1/workforce/holidays/{r.json()['id']}", headers=auth(client, "admin@b.com")
                         ).status_code == 404
    assert client.delete(f"/api/v1/workforce/holidays/{r.json()['id']}", headers=h).status_code == 204


def test_pascoa_e_datas_moveis():
    assert [wr.easter(a).isoformat() for a in (2025, 2026, 2027)] == ["2025-04-20", "2026-04-05", "2027-03-28"]
    assert wr.holiday_rule_day("pascoa:-2", 2026).isoformat() == "2026-04-03"  # Paixão
    assert wr.holiday_rule_day("pascoa:+60", 2026).isoformat() == "2026-06-04"  # Corpus Christi
    assert wr.holiday_rule_day("pascoa:-47", 2026).isoformat() == "2026-02-17"  # Carnaval (terça)
    assert wr.holiday_rule_day("fixa:08-15", 2027).isoformat() == "2027-08-15"
    assert wr.holiday_rule_day("fixa:02-30", 2027) is None and wr.holiday_rule_day("xyz", 2027) is None


def test_feriados_automaticos_sem_digitar(client, wf, db):
    h = wf["h"]
    base = f"/api/v1/stores/{wf['sid']}/workforce/holidays"
    # Sem nenhum clique: os 9 nacionais de data fixa já aparecem, em qualquer ano.
    for ano in (2026, 2031):
        lista = client.get(base + f"?year={ano}", headers=h).json()
        assert len(lista) == 9 and all(x["automatic"] and x["by_law"] and x["is_active"] for x in lista)
    # Feriado da cidade com "repetir todo ano": cadastrado uma vez, aparece nos anos seguintes.
    r = client.post(base, json={"day": "2026-04-05", "name": "Aniversário da cidade", "scope": "municipal",
                                "repeat": True}, headers=h)
    assert r.status_code == 201 and r.json()["rule"] == "fixa:04-05"
    assert any(x["day"] == "2027-04-05" and x["automatic"] for x in client.get(base + "?year=2027", headers=h).json())
    # Sugestão aceita (Corpus Christi): data recalculada pela Páscoa em cada ano.
    sug = client.get(base + "/suggestions?year=2026", headers=h).json()
    assert {x["name"] for x in sug} >= {"Corpus Christi", "Sexta-feira da Paixão"}
    assert client.post(base + "/suggestions?year=2026", json={"rule": "pascoa:+60"}, headers=h).status_code == 201
    dias27 = {x["day"] for x in client.get(base + "?year=2027", headers=h).json()}
    assert "2027-05-27" in dias27
    assert all(x["rule"] != "pascoa:+60" for x in client.get(base + "/suggestions?year=2027", headers=h).json())
    assert client.post(base + "/suggestions?year=2026", json={"rule": "pascoa:+99"}, headers=h).status_code == 409
    # Nacional é lei: não se dispensa nem para de repetir.
    assert client.post(base + "/dismiss", json={"rule": "fixa:12-25", "year": 2026}, headers=h).status_code == 409
    # Feriado da cidade dispensado só em 2026: fica inativo em 2026, fora da escala e do ponto; volta em 2027.
    d = client.post(base + "/dismiss", json={"rule": "fixa:04-05", "year": 2026}, headers=h)
    assert d.status_code == 201 and d.json()["is_active"] is False
    from app.services import workforce as svc
    ativos = svc.active_holiday_names(db, wf["sid"], date(2026, 1, 1), date(2027, 12, 31))
    assert date(2026, 4, 5) not in ativos and date(2027, 4, 5) in ativos and date(2026, 12, 25) in ativos
    assert client.post(f"/api/v1/workforce/holidays/{d.json()['id']}/restore", headers=h).json()["is_active"]
    assert date(2026, 4, 5) in svc.active_holiday_names(db, wf["sid"], date(2026, 4, 1), date(2026, 4, 30))
    # Para de repetir o da cidade: some dos anos seguintes.
    assert client.post(f"/api/v1/workforce/holidays/{r.json()['id']}/stop-repeat", headers=h).status_code == 204
    assert all(x["day"] != "2027-04-05" for x in client.get(base + "?year=2027", headers=h).json())
    # Outra organização não dispensa nem lê.
    outro = auth(client, "admin@b.com")
    assert client.post(base + "/dismiss", json={"rule": "fixa:01-01", "year": 2026}, headers=outro).status_code == 404
    assert client.get(base + "?year=2026", headers=outro).status_code == 404


def test_nacional_gravado_pelo_botao_antigo_volta_sozinho_ao_remover(client, wf):
    h = wf["h"]
    base = f"/api/v1/stores/{wf['sid']}/workforce/holidays"
    # Antes, o botão gravava os nacionais sem regra de repetição: simula um desses gravando direto.
    r = client.post(base, json={"day": "2026-11-02", "name": "Finados", "scope": "nacional"}, headers=h)
    assert r.status_code == 201
    assert client.delete(f"/api/v1/workforce/holidays/{r.json()['id']}", headers=h).status_code == 204
    finados = [x for x in client.get(base + "?year=2026", headers=h).json() if x["day"] == "2026-11-02"]
    assert len(finados) == 1 and finados[0]["is_active"] and finados[0]["automatic"]  # a lei o traz de volta


def test_feriado_inativo_no_mesmo_dia_nao_esconde_o_nacional(client, wf, db):
    h = wf["h"]
    base = f"/api/v1/stores/{wf['sid']}/workforce/holidays"
    r = client.post(base, json={"day": "2026-12-25", "name": "Festa local", "scope": "municipal"}, headers=h)
    assert r.status_code == 201
    from uuid import UUID

    from app.models import WfHoliday
    from app.services import workforce as svc
    db.get(WfHoliday, UUID(r.json()["id"])).is_active = False  # dispensado no mesmo dia do Natal
    db.commit()
    assert date(2026, 12, 25) in svc.active_holiday_names(db, wf["sid"], date(2026, 12, 1), date(2026, 12, 31))


# ---------- loja ----------

def test_endereco_e_coordenadas_da_loja(client, world, db, monkeypatch):
    h = auth(client, "admin@a.com")
    url = f"/api/v1/stores/{world['store_a1'].id}"
    assert client.patch(url, json={"cnpj": "11.222.333/0001-82"}, headers=h).status_code == 422
    assert client.post(url + "/geocode", headers=h).status_code == 409  # sem endereço
    r = client.patch(url, json={"cnpj": "11.222.333/0001-81", "street": "Rua Teste, 100", "city": "Cidade",
                                "state": "pa", "postal_code": "68500-000"}, headers=h)
    assert r.status_code == 200 and (r.json()["cnpj"], r.json()["state"], r.json()["postal_code"]) == (
        "11222333000181", "PA", "68500000")
    assert r.json()["timezone"] == "America/Sao_Paulo"  # não mexe no que não veio
    pedidos = []

    def falso(street, city, state, postal_code, timeout=10.0):
        pedidos.append((street, city, state, postal_code))
        return [geocoding.Candidate(-5.37, -49.11, "Rua Teste, Cidade")]

    monkeypatch.setattr(geocoding, "search", falso)
    g = client.post(url + "/geocode", headers=h)
    assert g.status_code == 200 and g.json()[0]["latitude"] == -5.37
    assert pedidos == [("Rua Teste, 100", "Cidade", "PA", "68500000")]
    assert client.patch(url, json={"latitude": -5.37}, headers=h).status_code == 409
    ok = client.patch(url, json={"latitude": -5.37, "longitude": -49.11, "clock_radius_m": 200}, headers=h).json()
    assert ok["clock_radius_m"] == 200
    # Coordenada colada do mapa, com 15 casas (caso do Cristal): é arredondada para 6, não recusada.
    longa = client.patch(url, json={"latitude": -5.368484014695806, "longitude": -49.035091772350476}, headers=h)
    assert longa.status_code == 200, longa.text
    assert float(longa.json()["latitude"]) == -5.368484 and float(longa.json()["longitude"]) == -49.035092
    assert client.patch(url, json={"latitude": "abc"}, headers=h).status_code == 422
    assert client.post(url + "/geocode", headers=auth(client, "manager@a.com")).status_code == 403
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "store.updated")).all()
    assert all("Rua Teste" not in str(e.details) for e in ev)


def test_falha_do_servico_de_mapas_vira_503(client, world, monkeypatch):
    h = auth(client, "admin@a.com")
    url = f"/api/v1/stores/{world['store_a1'].id}"
    client.patch(url, json={"street": "Rua X", "city": "Y"}, headers=h)

    def falha(*a, **k):
        raise geocoding.GeocodingError("Serviço de mapas indisponível.")

    monkeypatch.setattr(geocoding, "search", falha)
    assert client.post(url + "/geocode", headers=h).status_code == 503
