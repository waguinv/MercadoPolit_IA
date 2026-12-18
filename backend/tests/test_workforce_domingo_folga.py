"""Combinado da loja "nunca folgar dois domingos seguidos": o gerador evita, o validador bloqueia. Dados fictícios."""

from datetime import date, timedelta

from app.services import workforce_check as wc
from app.services import workforce_engine as we
from tests.test_workforce_publish import CAIXA, CLT, D0, NATAL, VESPERA, A, F, hist, pessoa

LIGADA = {**CLT, "domingo_folga_nao_seguida": True}
FIM = D0 + timedelta(days=27)  # 16/12 a 12/01: domingos 20/12, 27/12, 03/01 e 10/01
DOM_HIST = date(2026, 12, 13)  # domingo de folga no histórico (3 dias antes de D0)


def _gerar(pessoas, historico, regras):
    # Sem demanda no domingo (bits 0..5 = segunda a sábado): nada além da regra obriga a trabalhar no domingo.
    dem = [wc.Demand(CAIXA, 63, None, 360, 1320, 2)]
    return we.generate(
        D0, FIM, 2, pessoas, [A, F], {CAIXA}, dem, NATAL, VESPERA, lambda d: regras, historico, [], time_limit_s=10,
    )


def _domingos_de_folga_seguidos(cells, historico, pid):
    grade = {c.day: c for c in [*historico, *cells] if c.employee_id == pid}
    folgas = sorted(d for d, c in grade.items() if d.weekday() == 6 and c.kind in wc.DESCANSO)
    return [(a, b) for a, b in zip(folgas, folgas[1:], strict=False) if (b - a).days == 7]


def test_padrao_e_desligada():
    assert CLT["domingo_folga_nao_seguida"] is False


def test_motor_nao_poe_folga_em_dois_domingos_seguidos():
    pessoas = [pessoa() for _ in range(5)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(3, 4, 9, 12))]  # folga no domingo 13/12
    assert all(c.kind == "folga" for c in historico if c.day == DOM_HIST)
    res = _gerar(pessoas, historico, LIGADA)
    assert res.ok, res.message
    for p in pessoas:
        assert not _domingos_de_folga_seguidos(res.cells, historico, p.id), p.id
    rep = wc.validate(D0, FIM, 2, pessoas, res.cells, [], NATAL, VESPERA, lambda d: LIGADA, historico)
    assert not [i for i in rep.issues if i.rule == "domingo_folga_nao_seguida"]


def test_validador_bloqueia_dois_domingos_seguidos_de_folga_so_com_a_regra_ligada():
    p = pessoa()
    historico = hist(p, dias_folga=(3, 4, 9, 12))
    cells = []
    for k in range(28):
        d = D0 + timedelta(days=k)
        folga = d.weekday() in (6, 0)  # domingo e segunda: todo domingo de folga
        cells.append(wc.Cell(p.id, d, "folga") if folga
                     else wc.Cell(p.id, d, "turno", CAIXA, A.start, A.end, 60, A.break_start, A.code))
    ligada = wc.validate(D0, FIM, 2, [p], cells, [], NATAL, VESPERA, lambda d: LIGADA, historico)
    dias = [i.day for i in ligada.issues if i.rule == "domingo_folga_nao_seguida"]
    assert dias == [date(2026, 12, 20), date(2026, 12, 27), date(2027, 1, 3), date(2027, 1, 10)]
    desligada = wc.validate(D0, FIM, 2, [p], cells, [], NATAL, VESPERA, lambda d: CLT, historico)
    assert not [i for i in desligada.issues if i.rule == "domingo_folga_nao_seguida"]


def _todo_domingo_e_terca_de_folga(p):
    cells = []
    for k in range(28):
        d = D0 + timedelta(days=k)
        folga = d.weekday() in (6, 1)  # domingo e terça
        cells.append(wc.Cell(p.id, d, "folga") if folga
                     else wc.Cell(p.id, d, "turno", CAIXA, A.start, A.end, 60, A.break_start, A.code))
    return cells


def test_folga_fixa_no_domingo_fica_fora_da_regra():
    # Acordo com a empresa: folga fixa no domingo e na terça. A regra dos domingos não vale para ela.
    p = pessoa()
    p.fixed_day_off, p.fixed_day_off_2 = 6, 1
    historico = hist(p, dias_folga=(3, 4, 9, 12))
    rep = wc.validate(D0, FIM, 2, [p], _todo_domingo_e_terca_de_folga(p), [], NATAL, VESPERA, lambda d: LIGADA, historico)
    assert not [i for i in rep.issues if i.rule in ("domingo_folga_nao_seguida", "combinado_folga_fixa")]


def test_motor_respeita_as_duas_folgas_fixas():
    pessoas = [pessoa() for _ in range(5)]
    pessoas[0].fixed_day_off, pessoas[0].fixed_day_off_2 = 6, 1
    historico = [c for p in pessoas for c in hist(p, dias_folga=(3, 4, 9, 12))]
    res = _gerar(pessoas, historico, LIGADA)
    assert res.ok, res.message
    dela = [c for c in res.cells if c.employee_id == pessoas[0].id]
    assert all(c.kind != "turno" for c in dela if c.day.weekday() in (6, 1))
    for p in pessoas[1:]:
        assert not _domingos_de_folga_seguidos(res.cells, historico, p.id), p.id
