"""Feriado sem trabalho não é folga da semana; feriado trabalhado dá direito a uma folga (banco). Dados fictícios."""

from datetime import date, timedelta

from app.services import workforce_check as wc
from app.services import workforce_engine as we
from tests.test_workforce_publish import CAIXA, CLT, D0, NATAL, VESPERA, A, F, de, hist, pessoa
from tests.test_workforce_schedule import _put, esc  # noqa: F401  (fixture reaproveitada)

NATAL_DIA = date(2026, 12, 25)  # sexta; semanas da escala começam na quarta (D0 = 16/12)
SEMANA_NATAL = wc.periodo(date(2026, 12, 23), date(2026, 12, 29))
POR_DIA = 2640 // 5  # 8h48 no vínculo de 44h
LIBERA_FERIADO = {**CLT, "feriado_exige_autorizacao": False}  # convenção autoriza trabalho em feriado


def _gerar(pessoas, fim, historico, fixos=(), demandas=None, regras=CLT):
    dem = demandas if demandas is not None else [wc.Demand(CAIXA, 127, None, 360, 1320, 1)]
    return we.generate(
        D0, fim, 2, pessoas, [A, F], {CAIXA}, dem, NATAL, VESPERA, lambda d: regras, historico, list(fixos),
        time_limit_s=10,
    )


def _validar(pessoas, cells, fim, historico, demandas=()):
    return wc.validate(D0, fim, 2, pessoas, cells, list(demandas), NATAL, VESPERA, lambda d: CLT, historico)


def test_quem_trabalha_no_feriado_ganha_folga_e_o_motor_tira_no_periodo():
    pessoas = [pessoa() for _ in range(3)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    fim = D0 + timedelta(days=20)  # até 05/01: há tempo de tirar a folga depois do Natal
    res = _gerar(pessoas, fim, historico, regras=LIBERA_FERIADO)
    assert res.ok, res.message
    no_natal = [p for p in pessoas if de(res, p)[NATAL_DIA].kind == "turno"]
    assert no_natal, "a demanda pede alguém no Natal"
    for p in no_natal:
        grade = de(res, p)
        folgas_feriado = [d for d, c in grade.items() if c.kind == "compensa"]
        assert len(folgas_feriado) == 1 and folgas_feriado[0] > NATAL_DIA, folgas_feriado
    rep = _validar(pessoas, res.cells, fim, historico)
    assert not [i for i in rep.issues if i.rule.startswith("folga_feriado")]
    assert all(s.bank_days == 0 for s in rep.summaries)


def test_feriado_sem_trabalho_nao_toma_o_lugar_de_uma_folga():
    pessoas = [pessoa() for _ in range(3)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    fim = D0 + timedelta(days=13)
    # Falta gente o dia todo: sem a regra, o motor poria a pessoa 5 dias na semana do Natal.
    res = _gerar(pessoas, fim, historico, demandas=[wc.Demand(CAIXA, 127, None, 360, 1320, 3)])
    assert res.ok, res.message
    fora = [p for p in pessoas if de(res, p)[NATAL_DIA].kind != "turno"]
    assert fora
    for p in fora:
        grade = de(res, p)
        trabalhados = [d for d in SEMANA_NATAL if grade[d].kind == "turno"]
        assert len(trabalhados) == 4, trabalhados  # 5x2 com o feriado: 4 dias, 2 folgas e o feriado
    rep = _validar(pessoas, res.cells, fim, historico)
    carga = [i for i in rep.issues if i.rule in ("carga_semanal", "feriado_conta_como_folga")]
    assert not [i for i in carga if i.day == SEMANA_NATAL[0]], [i.message for i in carga]
    resumo = {s.employee_id: s for s in rep.summaries}
    assert all(resumo[p.id].holiday_off_days == 1 for p in fora)


def test_feriado_contado_como_folga_gera_alerta():
    p = pessoa()
    cells = []
    for d in SEMANA_NATAL:
        kind = "folga" if d in (NATAL_DIA, date(2026, 12, 27)) else "turno"
        cells.append(
            wc.Cell(p.id, d, kind, CAIXA, A.start, A.end, 60, A.break_start, "A") if kind == "turno"
            else wc.Cell(p.id, d, "folga")
        )
    rep = wc.validate(
        SEMANA_NATAL[0], SEMANA_NATAL[-1], 2, [p], cells, [], NATAL, {}, lambda d: CLT, None
    )
    regras = {i.rule for i in rep.issues}
    assert "feriado_conta_como_folga" in regras
    assert any(i.rule == "carga_semanal" and "além da carga" in i.message for i in rep.issues)


def test_folga_de_feriado_sem_saldo_bloqueia_e_banco_antigo_libera():
    p = pessoa()
    dia = date(2026, 12, 21)
    cells = [wc.Cell(p.id, dia, "compensa")]
    rep = wc.validate(dia, dia, 0, [p], cells, [], {}, {}, lambda d: CLT, None)
    sem = [i for i in rep.issues if i.rule == "folga_feriado_sem_saldo"]
    assert sem and sem[0].severity == wc.OBRIGATORIA
    p.holiday_bank = [date(2026, 11, 20)]
    rep = wc.validate(dia, dia, 0, [p], cells, [], {}, {}, lambda d: CLT, None)
    assert not [i for i in rep.issues if i.rule == "folga_feriado_sem_saldo"]
    assert rep.summaries[0].bank_days == 0


def test_folga_de_feriado_esquecida_vira_alerta_depois_do_prazo():
    p = pessoa()
    p.holiday_bank = [date(2026, 9, 7)]
    dia = date(2026, 12, 21)
    rep = wc.validate(dia, dia, 0, [p], [wc.Cell(p.id, dia, "folga")], [], {}, {}, lambda d: CLT, None)
    aviso = [i for i in rep.issues if i.rule == "folga_feriado_aviso_dias"]
    assert aviso and aviso[0].severity == wc.ALERTA and "07/09" in aviso[0].message
    assert rep.summaries[0].bank_days == 1


def test_motor_tira_folga_do_banco_antigo_e_mantida_sem_saldo_nao_trava():
    pessoas = [pessoa() for _ in range(3)]
    pessoas[0].holiday_bank = [date(2026, 11, 20)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    fim = D0 + timedelta(days=6)
    res = _gerar(pessoas, fim, historico, demandas=[wc.Demand(CAIXA, 127, None, 600, 840, 1)])
    assert res.ok, res.message
    assert sum(c.kind == "compensa" for c in de(res, pessoas[0]).values()) == 1
    assert all(c.kind != "compensa" for p in pessoas[1:] for c in de(res, p).values())
    # Folga de feriado marcada à mão para quem não tem saldo: gera, e o validador aponta.
    fixos = [wc.Cell(pessoas[1].id, D0 + timedelta(days=1), "compensa")]
    res = _gerar(pessoas, fim, historico, fixos=fixos)
    assert res.ok, res.message
    rep = _validar(pessoas, res.cells, fim, historico)
    assert [i.employee_id for i in rep.issues if i.rule == "folga_feriado_sem_saldo"] == [pessoas[1].id]


def test_banco_vem_das_escalas_publicadas(client, esc):  # noqa: F811
    h, url = esc["h"], esc["url"]
    r = client.post(f"{url}/holidays", headers=h, json={"day": "2026-12-18", "name": "Feriado da cidade",
                                                        "scope": "municipal"})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/workforce/rules", headers=h, json={
        "key": "feriado_exige_autorizacao", "value": False, "store_id": str(esc["sid"]), "origin": "cct",
        "reference": "Convenção de teste", "valid_from": "2026-12-01"})
    assert r.status_code in (200, 201), r.text
    p0, p1 = esc["p"][0], esc["p"][1]
    p2 = esc["p"][2]  # vínculo começa em 20/12
    mudancas = [{"employee_id": p2, "day": "2026-12-20", "kind": "folga"}] + [
        {"employee_id": p2, "day": d, "kind": "turno", "shift_id": esc["A"]} for d in ("2026-12-21", "2026-12-22")
    ]
    for k in range(7):
        d = (D0 + timedelta(days=k)).isoformat()
        for p in (p0, p1):
            folga = (p == p0 and k in (3, 4)) or (p == p1 and k in (2, 4))  # p0 trabalha no dia 18
            mudancas.append({"employee_id": p, "day": d, "kind": "folga"} if folga
                            else {"employee_id": p, "day": d, "kind": "turno", "shift_id": esc["A"]})
    r = _put(client, esc, mudancas)
    assert r.status_code == 200, r.text
    from tests.test_workforce_publish import _hist_changes
    r = _put(client, esc, _hist_changes(esc), version=r.json()["schedule"]["version"])
    v = r.json()["schedule"]["version"]
    r = client.post(f"/api/v1/workforce/schedules/{esc['esc']['id']}/publish", headers=h,
                    json={"version": v, "alert_decision": "Teste do banco de folgas"})
    assert r.status_code == 200, r.text
    seguinte = client.post(f"{url}/schedules", headers=h, json={
        "client_request_id": "req-escala-banco", "starts_on": "2026-12-23", "ends_on": "2026-12-29"}).json()
    g = client.get(f"/api/v1/workforce/schedules/{seguinte['id']}", headers=h).json()
    banco = {p["id"]: p["holiday_bank"] for p in g["people"]}
    assert banco[p0] == ["2026-12-18"] and banco[p1] == []
    # Folga do feriado marcada na grade: aceita, e sem conflito de saldo para quem tem banco.
    r = client.put(f"/api/v1/workforce/schedules/{seguinte['id']}/cells", headers=h, json={
        "version": seguinte["version"], "changes": [{"employee_id": p0, "day": "2026-12-23", "kind": "compensa"}]})
    assert r.status_code == 200, r.text
    g = client.get(f"/api/v1/workforce/schedules/{seguinte['id']}", headers=h).json()
    assert any(c["kind"] == "compensa" for c in g["cells"])
    assert not [i for i in g["report"]["issues"] if i["rule"] == "folga_feriado_sem_saldo"]
