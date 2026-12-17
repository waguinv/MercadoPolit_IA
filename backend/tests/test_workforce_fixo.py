"""Turno fixo e folga fixa da pessoa: o gerador respeita, o validador alerta quando a grade foge. Dados fictícios."""

from datetime import date, timedelta

from app.services import workforce_check as wc
from tests.test_workforce import _pessoa, wf  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_publish import CAIXA, CLT, D0, A, F, de, gerar, hist, pessoa

TERCA = 1


def test_motor_usa_so_o_turno_fixo_e_da_folga_no_dia_fixo():
    flavia, outra, mais = pessoa(), pessoa(), pessoa()
    flavia.fixed_shift_id, flavia.fixed_shift_code, flavia.fixed_day_off = A.id, "A", TERCA
    fim = D0 + timedelta(days=13)
    historico = [c for p in (flavia, outra, mais) for c in hist(p, dias_folga=(1, 2, 8, 9))]
    # Pede o fechamento (F) a tarde toda: sem o combinado o motor poria a Flávia também no F.
    dem = [wc.Demand(CAIXA, 127, None, 360, 948, 2), wc.Demand(CAIXA, 127, None, 948, 1320, 2)]
    res = gerar([flavia, outra, mais], fim, historico, demandas=dem)
    assert res.ok, res.message
    g = de(res, flavia)
    for d, c in g.items():
        if d.weekday() == TERCA:
            assert c.kind == "folga", d
        if c.kind == "turno":
            assert c.shift_code == "A" and c.sector_id == CAIXA, (d, c.shift_code)
    # As duas folgas da semana: a terça e mais uma.
    semana = wc.periodo(date(2026, 12, 21), date(2026, 12, 27))
    assert sum(g[d].kind == "folga" for d in semana) >= 2
    assert F.code  # o fechamento existe e foi para as outras pessoas
    assert any(c.shift_code == "F" for c in res.cells if c.employee_id != flavia.id)


def test_grade_que_foge_do_combinado_gera_alerta_e_nao_bloqueia():
    p = pessoa()
    p.fixed_shift_id, p.fixed_shift_code, p.fixed_day_off = A.id, "A", TERCA
    terca = date(2026, 12, 22)
    celulas = [
        wc.Cell(p.id, terca, "turno", CAIXA, A.start, A.end, 60, A.break_start, "A"),
        wc.Cell(p.id, terca + timedelta(days=1), "turno", CAIXA, F.start, F.end, 60, F.break_start, "F"),
    ]
    rep = wc.validate(terca, terca + timedelta(days=1), 2, [p], celulas, [], {}, {}, lambda d: CLT, None)
    alertas = {i.rule: i for i in rep.issues if i.rule.startswith("combinado_")}
    assert set(alertas) == {"combinado_folga_fixa", "combinado_turno_fixo"}
    assert all(i.severity == wc.ALERTA for i in alertas.values())
    assert "terça" in alertas["combinado_folga_fixa"].message


def test_ficha_guarda_e_tira_o_combinado(client, wf, world):  # noqa: F811
    h, sid = wf["h"], wf["sid"]
    emp = client.post(f"/api/v1/stores/{sid}/workforce/employees", json=_pessoa(wf), headers=h).json()["id"]
    turno = {"code": "A600", "name": "Abertura", "start_minute": 360, "end_minute": 864, "break_minutes": 60,
             "break_start_minute": 600}
    t = client.post(f"/api/v1/stores/{sid}/workforce/shifts", json=turno, headers=h).json()["id"]
    url = f"/api/v1/workforce/employees/{emp}"
    r = client.patch(url, json={"fixed_shift_id": t, "fixed_day_off": TERCA}, headers=h)
    assert r.status_code == 200, r.text
    assert (r.json()["fixed_shift_code"], r.json()["fixed_day_off"]) == ("A600", TERCA)
    assert client.patch(url, json={"fixed_day_off": 7}, headers=h).status_code == 422
    # Turno de outra loja é recusado.
    outra = client.post(f"/api/v1/stores/{world['store_a2'].id}/workforce/shifts", json=turno, headers=h)
    assert outra.status_code == 201, outra.text
    assert client.patch(url, json={"fixed_shift_id": outra.json()["id"]}, headers=h).status_code == 409
    r = client.patch(url, json={"fixed_shift_id": None, "fixed_day_off": None}, headers=h)
    assert r.json()["fixed_shift_id"] is None and r.json()["fixed_day_off"] is None
