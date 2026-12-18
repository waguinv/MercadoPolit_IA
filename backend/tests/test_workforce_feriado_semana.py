"""Folga do feriado: combinados opcionais da loja (só de segunda a sexta; só na semana seguinte). Dados fictícios."""

from datetime import date, timedelta

from app.services import workforce_check as wc
from tests.test_workforce_feriado_banco import LIBERA_FERIADO, NATAL_DIA, _gerar
from tests.test_workforce_publish import CAIXA, CLT, D0, NATAL, VESPERA, A, de, hist, pessoa

REGRAS = {**LIBERA_FERIADO, "folga_feriado_dias_uteis": True, "folga_feriado_semana_seguinte": True}
SEMANA_SEGUINTE = date(2026, 12, 30)  # semanas da escala começam na quarta: a do Natal vai de 23/12 a 29/12
FIM = D0 + timedelta(days=20)  # até 05/01


def _validar(pessoas, cells, historico, regras):
    return wc.validate(D0, FIM, 2, pessoas, cells, [], NATAL, VESPERA, lambda d: regras, historico)


def test_motor_tira_a_folga_do_feriado_em_dia_util_da_semana_seguinte():
    pessoas = [pessoa() for _ in range(3)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    res = _gerar(pessoas, FIM, historico, regras=REGRAS)
    assert res.ok, res.message
    no_natal = [p for p in pessoas if de(res, p)[NATAL_DIA].kind == "turno"]
    assert no_natal
    for p in no_natal:
        ff = [d for d, c in de(res, p).items() if c.kind == "compensa"]
        assert len(ff) == 1, ff
        assert ff[0] >= SEMANA_SEGUINTE and ff[0].weekday() < 5, ff
    rep = _validar(pessoas, res.cells, historico, REGRAS)
    assert not [i for i in rep.issues if i.rule.startswith("folga_feriado")], [i.message for i in rep.issues]


def _grade_com_ff(p, dia_ff):
    """Trabalha todo dia (inclusive o Natal), com folgas fixas para fechar o 5x2, e a FF no dia pedido."""
    cells = []
    for k in range(21):
        d = D0 + timedelta(days=k)
        if d == dia_ff:
            cells.append(wc.Cell(p.id, d, "compensa"))
        elif d.weekday() in (0, 1):  # segunda e terça de folga
            cells.append(wc.Cell(p.id, d, "folga"))
        else:
            cells.append(wc.Cell(p.id, d, "turno", CAIXA, A.start, A.end, 60, A.break_start, A.code))
    return cells


def test_validador_bloqueia_ff_no_fim_de_semana_e_na_mesma_semana():
    p = pessoa()
    historico = hist(p, dias_folga=(1, 2, 8, 9))
    sabado_seguinte = date(2027, 1, 2)
    sabado_mesma = date(2026, 12, 26)
    quarta_seguinte = date(2026, 12, 30)
    regras = lambda dia: {r.rule for r in _validar([p], _grade_com_ff(p, dia), historico, REGRAS).issues}  # noqa: E731
    assert "folga_feriado_dias_uteis" in regras(sabado_seguinte)
    assert "folga_feriado_semana_seguinte" not in regras(sabado_seguinte)
    assert {"folga_feriado_dias_uteis", "folga_feriado_semana_seguinte"} <= regras(sabado_mesma)
    ok = regras(quarta_seguinte)
    assert "folga_feriado_dias_uteis" not in ok and "folga_feriado_semana_seguinte" not in ok
    assert "folga_feriado_sem_saldo" not in ok
    # Combinados desligados (padrão do produto): FF no sábado da mesma semana é aceita.
    livre = {r.rule for r in _validar([p], _grade_com_ff(p, sabado_mesma), historico, {**CLT}).issues}
    assert not livre & {"folga_feriado_dias_uteis", "folga_feriado_semana_seguinte", "folga_feriado_sem_saldo"}
