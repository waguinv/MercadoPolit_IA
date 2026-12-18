"""Combinado da loja "folgas em dias não seguidos": o gerador evita, o validador bloqueia. Dados fictícios."""

from datetime import date, timedelta

from app.services import workforce_check as wc
from app.services import workforce_engine as we
from tests.test_workforce_publish import CAIXA, CLT, D0, NATAL, VESPERA, A, F, de, hist, pessoa

LIGADA = {**CLT, "folgas_nao_seguidas": True}


def _gerar(pessoas, fim, historico, regras, fixos=(), demandas=None):
    dem = demandas if demandas is not None else [wc.Demand(CAIXA, 127, None, 360, 1320, 1)]
    return we.generate(
        D0, fim, 2, pessoas, [A, F], {CAIXA}, dem, NATAL, VESPERA, lambda d: regras, historico, list(fixos),
        time_limit_s=10,
    )


def _seguidas(grade: dict[date, wc.Cell]) -> list[date]:
    return [
        d for d in sorted(grade)
        if grade.get(d - timedelta(days=1)) is not None
        and d not in NATAL and d - timedelta(days=1) not in NATAL  # feriado sem trabalho não é folga da semana
        and grade[d - timedelta(days=1)].kind in wc.DESCANSO and grade[d].kind in wc.DESCANSO
    ]


def test_padrao_e_desligada():
    assert CLT["folgas_nao_seguidas"] is False


def test_motor_nao_encosta_folgas_quando_a_regra_esta_ligada():
    pessoas = [pessoa() for _ in range(4)]
    # A véspera do período (dia 1) é folga: o primeiro dia do período precisa ser de trabalho.
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 5, 8, 12))]
    fim = D0 + timedelta(days=13)
    # Pouca demanda: sem a regra, nada impede juntar as duas folgas da semana.
    dem = [wc.Demand(CAIXA, 127, None, 600, 840, 1)]
    res = _gerar(pessoas, fim, historico, LIGADA, demandas=dem)
    assert res.ok, res.message
    for p in pessoas:
        grade = de(res, p) | {c.day: c for c in historico if c.employee_id == p.id}
        assert _seguidas(grade) == [], (p.id, _seguidas(grade))
        assert grade[D0].kind == "turno"
    rep = wc.validate(D0, fim, 2, pessoas, res.cells, dem, NATAL, VESPERA, lambda d: LIGADA, historico)
    assert not [i for i in rep.issues if i.rule == "folgas_nao_seguidas"]


def test_validador_bloqueia_folgas_seguidas_so_com_a_regra_ligada():
    p = pessoa()
    quarta = date(2026, 12, 23)
    celulas = [wc.Cell(p.id, quarta, "folga"), wc.Cell(p.id, quarta + timedelta(days=1), "folga")]

    def checar(regras):
        rep = wc.validate(quarta, quarta + timedelta(days=1), 2, [p], celulas, [], {}, {}, lambda d: regras, None)
        return [i for i in rep.issues if i.rule == "folgas_nao_seguidas"]

    assert checar(CLT) == []
    achados = checar(LIGADA)
    assert len(achados) == 1
    assert achados[0].severity == wc.OBRIGATORIA
    assert "quarta 23/12 e quinta 24/12" in achados[0].message


def test_celulas_mantidas_com_folgas_seguidas_nao_tornam_a_geracao_impossivel():
    pessoas = [pessoa() for _ in range(3)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    fim = D0 + timedelta(days=6)
    alvo = pessoas[0]
    fixos = [wc.Cell(alvo.id, D0 + timedelta(days=2), "folga"), wc.Cell(alvo.id, D0 + timedelta(days=3), "folga")]
    res = _gerar(pessoas, fim, historico, LIGADA, fixos=fixos)
    assert res.ok, res.message
    rep = wc.validate(D0, fim, 2, pessoas, res.cells, [], NATAL, VESPERA, lambda d: LIGADA, historico)
    achados = [i for i in rep.issues if i.rule == "folgas_nao_seguidas"]
    # Só quem recebeu as folgas encostadas à mão aparece (o domingo alternado obrigatório pode somar outra).
    assert achados and {i.employee_id for i in achados} == {alvo.id}
