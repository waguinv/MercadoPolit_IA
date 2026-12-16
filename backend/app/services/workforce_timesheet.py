"""Etapa 6.5: apuração do ponto, espelho, fechamento do mês e indicadores.

- Só quantidades (minutos e dias). Valores, percentuais de extra e descontos são da contabilidade: aqui as
  horas ficam separadas (além do previsto em dia normal, em folga ou feriado, noturnas) para ela aplicar o
  contrato e a convenção.
- Vale o horário efetivo: a correção do gestor, se houver; senão a marcação recebida (que nunca muda).
- Tolerância (CLT art. 58 § 1º): variações até a tolerância por marcação, no máximo o dobro no dia, não contam
  nem como extra nem como atraso; passando disso, conta tudo.
- Sem marcação de intervalo, vale o intervalo previsto na escala (pré-assinalado).
- Noturno (CLT art. 73): minutos trabalhados entre 22h e 5h e o equivalente em hora reduzida (52min30s).
- Dia com pendência (marcação faltando, entrada sem decisão) fica fora do cálculo e impede o fechamento.
- Fechamento grava a fotografia dos totais com assinatura (SHA-256). Mês fechado não muda; reabrir pede motivo
  e fechar de novo gera outra versão.
"""

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import Store
from app.models.user import User
from app.models.workforce import WfAdjustmentRequest, WfEmployee, WfHoliday, WfMonthClosing
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_attendance as att
from app.services import workforce_check as wc
from app.services import workforce_schedule as ws
from app.services.locations import NotFoundError, get_accessible_store

ConflictError = base.ConflictError

NOTURNO = ((0, 300), (1320, 1740))  # 00h–05h e 22h–05h do dia seguinte (minutos da jornada)
LIMITE_EXTRA_DIA = 120  # CLT art. 59: até 2 horas além da jornada por dia
MAX_DIAS_INDICADORES = 31
NOTAS = [
    "Controle interno. Não substitui o registro de ponto oficial.",
    "Só quantidades: percentuais de hora extra, adicional noturno, descontos e banco de horas são "
    "aplicados pela contabilidade conforme o contrato e a convenção.",
    "Saldo = trabalhado − previsto no período. Banco de horas só vale com acordo (CLT art. 59).",
    "Noturno: minutos entre 22h e 5h; a hora noturna reduzida (52min30s) aparece ao lado. "
    "A prorrogação depois das 5h não está incluída.",
]


def _mes(texto: str) -> tuple[date, date]:
    ini = date.fromisoformat(f"{texto}-01")
    prox = (ini.replace(day=28) + timedelta(days=4)).replace(day=1)
    return ini, prox - timedelta(days=1)


def _sobrepoe(a: int, b: int, faixas: tuple[tuple[int, int], ...]) -> int:
    return sum(max(0, min(b, y) - max(a, x)) for x, y in faixas)


def _feriados(db: Session, store_id: UUID, ini: date, fim: date) -> dict[date, str]:
    return {
        h.day: h.name
        for h in db.scalars(
            select(WfHoliday).where(
                WfHoliday.store_id == store_id, WfHoliday.day >= ini, WfHoliday.day <= fim
            )
        )
    }


@dataclass
class _Calc:
    out: sc.TimesheetDay
    pendente: bool
    falta: str | None
    atraso: bool


def _vazio(
    day: date, feriado: str | None, previsto: str, minutos: int, status: str, texto: str
) -> sc.TimesheetDay:
    return sc.TimesheetDay(
        day=day,
        holiday=feriado,
        planned=previsto,
        planned_minutes=minutos,
        punches=[],
        status=status,
        status_text=texto,
        worked_minutes=None,
        diff_minutes=None,
        extra_minutes=0,
        special_minutes=0,
        special_reason=None,
        night_minutes=0,
        night_reduced_minutes=0,
        short_minutes=0,
        decisions=[],
        alerts=[],
    )


def _previsto(c: wc.Cell | None) -> tuple[str, int]:
    if c is None:
        return "Sem escala publicada", 0
    if c.kind != "turno":
        return "Folga", 0
    ini = c.start or 0
    return f"{c.shift_code or 'Turno'} {wc.hm(ini)}–{wc.hm(ini + c.span)}", c.worked


def _apura(dia: att._Dia, p: att._Pessoa | None, cell: wc.Cell | None, feriado: str | None) -> _Calc:
    """Apuração de um dia de uma pessoa a partir da escala publicada, das marcações e das decisões."""
    store, tol = dia.store, dia.tol
    previsto, planejado = _previsto(cell)
    if p is None or (not p.punches and not p.occs):
        if cell is None:
            # Sem escala publicada: não é folga, é dia sem base para apurar.
            return _Calc(_vazio(dia.day, feriado, previsto, 0, "sem_escala", ""), False, None, False)
        if cell.kind != "turno":
            return _Calc(_vazio(dia.day, feriado, previsto, 0, "folga", ""), False, None, False)
        if dia.day > dia.today:
            return _Calc(_vazio(dia.day, feriado, previsto, planejado, "futuro", ""), False, None, False)
        if planejado and p is not None and p.status == "aguardando":
            return _Calc(
                _vazio(dia.day, feriado, previsto, planejado, "aguardando", p.text), False, None, False
            )
        if planejado:
            # Turno sem marcação nem decisão: é pendência (a tela Ocorrências mostra para decidir).
            out = _vazio(dia.day, feriado, previsto, planejado, "pendente", "Sem marcação de entrada.")
            return _Calc(out, True, None, False)
        return _Calc(_vazio(dia.day, feriado, previsto, planejado, "folga", ""), False, None, False)

    decisoes = [o.kind for o in p.occs]
    rotulos = [att.ROTULO_OCORRENCIA[k] for k in decisoes]
    out = _vazio(dia.day, feriado, previsto, planejado, "ok", "")
    out.decisions = rotulos
    marcas: list[str] = []
    efetivo: dict[str, int | None] = {}
    for kind in ("entrada", "saida_intervalo", "volta_intervalo", "saida"):
        m = att._efetivo(p, kind, store)
        efetivo[kind] = m
        if m is not None:
            corrigida = any(o.kind == "correcao_ponto" and o.corrected_kind == kind for o in p.occs)
            marcas.append(f"{att.ROTULO_MARCACAO[kind]} {wc.hm(m)}" + (" (corrigida)" if corrigida else ""))
    out.punches = marcas

    falta = next((k for k in decisoes if k in att.FALTAS), None)
    if falta is not None:
        out.status, out.status_text, out.worked_minutes = "falta", att.ROTULO_OCORRENCIA[falta], 0
        return _Calc(out, False, falta, False)
    if p.needs:
        out.status = "pendente"
        out.status_text = p.text + " Decida em Ocorrências."
        return _Calc(out, True, None, False)

    ent, sai = efetivo["entrada"], efetivo["saida"]
    bi, bv = efetivo["saida_intervalo"], efetivo["volta_intervalo"]
    if ent is None:
        # Sem entrada, com decisão "Sem ocorrência": nada trabalhado registrado.
        out.status, out.status_text, out.worked_minutes = "ok", "Sem marcações; decisão registrada.", 0
        out.diff_minutes = -planejado
        out.short_minutes = planejado
        return _Calc(out, False, None, False)
    aberta = sai is None or (bi is not None) != (bv is not None)
    if aberta:
        ultima = p.punches[-1] if p.punches else None
        if (
            ultima is not None
            and att.agora() - att._aware(ultima.at) < att.JORNADA_ABERTA
            and dia.day >= dia.today - timedelta(days=1)
        ):
            out.status, out.status_text = "em_andamento", "Jornada em andamento."
            return _Calc(out, False, None, False)
        out.status = "incompleta"
        out.status_text = (
            "Falta marcação de "
            + ("saída" if sai is None else "intervalo")
            + ". Registre a correção de ponto."
        )
        return _Calc(out, True, None, False)
    assert sai is not None
    if bi is not None and bv is not None:
        trechos = [(ent, bi), (bv, sai)]
    elif cell is not None and cell.kind == "turno" and cell.break_minutes and sai - ent > cell.break_minutes:
        # Intervalo não marcado: vale o da escala (pré-assinalado).
        ini_i = (cell.start or 0) + cell.break_offset()
        ini_i = min(max(ini_i, ent), sai - cell.break_minutes)
        trechos = [(ent, ini_i), (ini_i + cell.break_minutes, sai)]
        out.alerts.append("Intervalo não marcado: considerado o previsto na escala.")
    else:
        trechos = [(ent, sai)]
    trabalhado = sum(max(0, b - a) for a, b in trechos)
    noturno = sum(_sobrepoe(a, b, NOTURNO) for a, b in trechos)
    out.worked_minutes = trabalhado
    out.night_minutes = noturno
    out.night_reduced_minutes = round(noturno * 60 / 52.5)

    especial = feriado is not None or cell is None or cell.kind != "turno"
    diff = trabalhado - planejado
    if not especial and cell is not None:
        ini = cell.start or 0
        fim = ini + cell.span
        ve, vs = abs(ent - ini), abs(sai - fim)
        if ve <= tol and vs <= tol and ve + vs <= 2 * tol:
            diff = 0  # variação dentro da tolerância (CLT art. 58 § 1º)
    out.diff_minutes = diff
    if especial:
        out.special_minutes = trabalhado
        out.special_reason = "feriado" if feriado is not None else "folga"
        out.status_text = f"Trabalhou em {'feriado' if feriado else 'dia sem turno na escala'}."
    else:
        out.extra_minutes = max(0, diff)
        out.short_minutes = max(0, -diff)
        out.status_text = (
            "Dentro do previsto."
            if diff == 0
            else f"{att._dur(diff)} {'além do' if diff > 0 else 'a menos que o'} previsto."
        )
    if out.extra_minutes > LIMITE_EXTRA_DIA:
        out.alerts.append("Mais de 2h além do previsto no dia (CLT art. 59).")
    if any(m.location_status == "fora" for m in p.punches):
        out.alerts.append("Marcação fora do raio da loja.")
    return _Calc(out, False, None, "atraso" in decisoes)


def _soma(t: sc.TimesheetTotals, c: _Calc) -> None:
    o = t
    d = c.out
    o.planned_minutes += d.planned_minutes if d.status != "futuro" else 0
    o.worked_minutes += d.worked_minutes or 0
    o.extra_minutes += d.extra_minutes
    o.special_minutes += d.special_minutes
    o.night_minutes += d.night_minutes
    o.night_reduced_minutes += d.night_reduced_minutes
    o.short_minutes += d.short_minutes
    o.balance_minutes += d.diff_minutes or 0
    o.days_worked += 1 if (d.worked_minutes or 0) > 0 else 0
    o.pending += 1 if c.pendente else 0
    o.atrasos += 1 if c.atraso else 0
    if c.falta == "falta_injustificada":
        o.faltas_injustificadas += 1
    elif c.falta == "falta_justificada":
        o.faltas_justificadas += 1
    elif c.falta == "falta_em_analise":
        o.faltas_em_analise += 1


def _soma_totais(alvo: sc.TimesheetTotals, t: sc.TimesheetTotals) -> None:
    for k, v in t.model_dump().items():
        setattr(alvo, k, getattr(alvo, k) + v)


def _dias(db: Session, store: Store, ini: date, fim: date) -> list[att._Dia]:
    return [att._carregar(db, store, d) for d in wc.periodo(ini, fim)]


def _apura_periodo(
    db: Session, store: Store, ini: date, fim: date, so: UUID | None = None
) -> tuple[list[att._Dia], dict[UUID, list[_Calc]]]:
    feriados = _feriados(db, store.id, ini, fim)
    dias = _dias(db, store, ini, fim)
    por: dict[UUID, list[_Calc]] = {}
    pessoas = {e for dia in dias for e in set(dia.cells) | set(dia.pessoas)}
    for emp_id in pessoas:
        if so is not None and emp_id != so:
            continue
        if emp_id not in dias[0].emps:
            continue
        por[emp_id] = [
            _apura(dia, dia.pessoas.get(emp_id), dia.cells.get(emp_id), feriados.get(dia.day)) for dia in dias
        ]
    return dias, por


def _totais(calcs: list[_Calc]) -> sc.TimesheetTotals:
    t = sc.TimesheetTotals()
    for c in calcs:
        _soma(t, c)
    return t


def _closing_out(c: WfMonthClosing) -> sc.ClosingOut:
    return sc.ClosingOut(
        id=c.id,
        month=f"{c.month:%Y-%m}",
        version=c.version,
        state=c.state,
        people=c.people,
        content_hash=c.content_hash,
        closed_at=c.closed_at,
        reopened_at=c.reopened_at,
        reopen_reason=c.reopen_reason,
    )


def _espelho(db: Session, store: Store, emp: WfEmployee, mes: str) -> sc.TimesheetOut:
    ini, fim = _mes(mes)
    dias, por = _apura_periodo(db, store, ini, fim, so=emp.id)
    calcs = por.get(emp.id) or [_apura(dia, None, None, None) for dia in dias]
    return sc.TimesheetOut(
        store_id=store.id,
        store_name=store.name,
        employee_id=emp.id,
        full_name=emp.full_name,
        month=mes,
        closed=att.mes_fechado(db, store.id, ini) is not None,
        tolerance_minutes=dias[0].tol,
        days=[c.out for c in calcs],
        totals=_totais(calcs),
        notes=NOTAS,
    )


def timesheet(db: Session, user: User, store_id: UUID, employee_id: UUID, mes: str) -> sc.TimesheetOut:
    store = get_accessible_store(db, user, store_id)
    emp = db.get(WfEmployee, employee_id)
    if emp is None or emp.organization_id != user.organization_id or emp.store_id != store.id:
        raise NotFoundError("Pessoa não encontrada.")
    return _espelho(db, store, emp, mes)


def my_timesheet(db: Session, user: User, mes: str) -> sc.TimesheetOut:
    emp = att._linked(db, user)
    if emp is None:
        raise NotFoundError("Seu usuário não está ligado a uma pessoa da equipe.")
    store = db.get(Store, emp.store_id)
    assert store is not None
    return _espelho(db, store, emp, mes)


def _historico(db: Session, store_id: UUID, ini: date) -> list[WfMonthClosing]:
    return list(
        db.scalars(
            select(WfMonthClosing)
            .where(WfMonthClosing.store_id == store_id, WfMonthClosing.month == ini)
            .order_by(WfMonthClosing.version.desc())
        )
    )


def pedidos_pendentes(db: Session, store_id: UUID, ini: date, fim: date) -> int:
    """Pedidos de ajuste (6.4d) ainda sem decisão nos dias do período."""
    return db.scalar(
        select(func.count()).select_from(WfAdjustmentRequest).where(
            WfAdjustmentRequest.store_id == store_id,
            WfAdjustmentRequest.status == "pendente",
            WfAdjustmentRequest.day >= ini,
            WfAdjustmentRequest.day <= fim,
        )
    ) or 0


def _resumo(db: Session, store: Store, mes: str) -> tuple[sc.MonthOut, dict[UUID, list[_Calc]]]:
    ini, fim = _mes(mes)
    hoje = att._hoje(store)
    if ini > hoje:
        raise ws._violation("Este mês ainda não começou.")
    dias, por = _apura_periodo(db, store, ini, fim)
    pessoas = sorted(
        (
            sc.MonthPerson(employee_id=e, full_name=dias[0].emps[e].full_name, totals=_totais(cs))
            for e, cs in por.items()
        ),
        key=lambda x: x.full_name,
    )
    total = sc.TimesheetTotals()
    for p in pessoas:
        _soma_totais(total, p.totals)
    encerrado = fim < hoje
    bloqueios: list[str] = []
    if not encerrado:
        bloqueios.append(f"O mês termina em {fim:%d/%m/%Y}: só dá para fechar depois disso.")
    if total.pending:
        bloqueios.append(f"{total.pending} dia(s) com marcação para decidir ou corrigir em Ocorrências.")
    pedidos = pedidos_pendentes(db, store.id, ini, fim)
    if pedidos:
        bloqueios.append(f"{pedidos} pedido(s) de ajuste das pessoas esperando decisão em Ocorrências.")
    sem_escala = [d.day for d in dias if not d.pub and d.day <= hoje]
    avisos: list[str] = []
    if sem_escala:
        avisos.append(f"{len(sem_escala)} dia(s) sem escala publicada: o previsto desses dias fica zerado.")
    hist = _historico(db, store.id, ini)
    atual = hist[0] if hist and hist[0].state == "fechado" else None
    if atual is not None:
        bloqueios = []
    out = sc.MonthOut(
        store_id=store.id,
        store_name=store.name,
        month=mes,
        ended=encerrado,
        can_close=atual is None and not bloqueios,
        blockers=bloqueios,
        warnings=avisos,
        people=pessoas,
        totals=total,
        closing=_closing_out(atual) if atual else None,
        history=[_closing_out(c) for c in hist],
    )
    return out, por


def month_view(db: Session, user: User, store_id: UUID, mes: str) -> sc.MonthOut:
    store = get_accessible_store(db, user, store_id)
    return _resumo(db, store, mes)[0]


def _fotografia(resumo: sc.MonthOut) -> list[dict]:
    return [
        {"employee_id": str(p.employee_id), "full_name": p.full_name, **p.totals.model_dump()}
        for p in resumo.people
    ]


def close_month(db: Session, actor: User, store_id: UUID, data: sc.ClosingIn) -> WfMonthClosing:
    store = get_accessible_store(db, actor, store_id)
    existente = db.scalar(
        select(WfMonthClosing).where(
            WfMonthClosing.organization_id == actor.organization_id,
            WfMonthClosing.client_request_id == data.client_request_id,
        )
    )
    if existente is not None:
        return existente
    resumo, _ = _resumo(db, store, data.month)
    if resumo.closing is not None:
        raise ConflictError("Este mês já está fechado.")
    if resumo.blockers:
        raise ws._violation("Ainda não dá para fechar: " + " ".join(resumo.blockers))
    foto = _fotografia(resumo)
    assinatura = hashlib.sha256(
        json.dumps({"month": data.month, "store": str(store.id), "people": foto}, sort_keys=True).encode()
    ).hexdigest()
    ini, _ = _mes(data.month)
    hist = _historico(db, store.id, ini)
    c = WfMonthClosing(
        organization_id=store.organization_id,
        store_id=store.id,
        month=ini,
        version=(hist[0].version + 1) if hist else 1,
        state="fechado",
        people=len(foto),
        totals=foto,
        content_hash=assinatura,
        closed_by=actor.id,
        closed_at=att.agora(),
        client_request_id=data.client_request_id,
    )
    db.add(c)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Outra pessoa fechou este mês agora há pouco. Recarregue a tela.") from exc
    base._audit(db, actor, "wf.month.closed", "wf_month_closing", c.id, month=data.month, version=c.version)
    db.commit()
    return c


def reopen_month(db: Session, actor: User, store_id: UUID, mes: str, data: sc.ReopenIn) -> WfMonthClosing:
    store = get_accessible_store(db, actor, store_id)
    ini, _ = _mes(mes)
    hist = _historico(db, store.id, ini)
    if hist and hist[0].reopen_request_id == data.client_request_id:
        return hist[0]
    if not hist or hist[0].state != "fechado":
        raise ConflictError("Este mês não está fechado.")
    c = hist[0]
    c.state = "reaberto"
    c.reopened_by = actor.id
    c.reopened_at = att.agora()
    c.reopen_reason = data.reason
    c.reopen_request_id = data.client_request_id
    base._audit(db, actor, "wf.month.reopened", "wf_month_closing", c.id, month=mes, version=c.version)
    db.commit()
    return c


def closing_view(c: WfMonthClosing) -> sc.ClosingOut:
    return _closing_out(c)


def _hh(m: int) -> str:
    sinal = "-" if m < 0 else ""
    h, mm = divmod(abs(m), 60)
    return f"{sinal}{h}:{mm:02d}"


COLUNAS = [
    ("Previsto", "planned_minutes"),
    ("Trabalhado", "worked_minutes"),
    ("Além do previsto (dia normal)", "extra_minutes"),
    ("Em folga ou feriado", "special_minutes"),
    ("Noturno (relógio)", "night_minutes"),
    ("Noturno (hora reduzida)", "night_reduced_minutes"),
    ("A menos que o previsto", "short_minutes"),
    ("Saldo do período", "balance_minutes"),
]
CONTAGENS = [
    ("Dias trabalhados", "days_worked"),
    ("Faltas injustificadas", "faltas_injustificadas"),
    ("Faltas justificadas", "faltas_justificadas"),
    ("Faltas em análise", "faltas_em_analise"),
    ("Atrasos", "atrasos"),
]


def closing_csv(db: Session, user: User, store_id: UUID, mes: str) -> tuple[str, str]:
    """CSV de conferência da versão fechada (separador ;, horas em H:MM). Só do mês fechado."""
    store = get_accessible_store(db, user, store_id)
    ini, _ = _mes(mes)
    hist = _historico(db, store.id, ini)
    if not hist or hist[0].state != "fechado":
        raise ConflictError("Feche o mês para baixar a planilha de conferência.")
    c = hist[0]
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Pessoa"] + [n for n, _ in COLUNAS] + [n for n, _ in CONTAGENS])
    for linha in sorted(c.totals, key=lambda x: x["full_name"]):
        w.writerow(
            [linha["full_name"]]
            + [_hh(int(linha[k])) for _, k in COLUNAS]
            + [int(linha[k]) for _, k in CONTAGENS]
        )
    w.writerow([])
    w.writerow(
        [f"{store.name} · ponto de {ini:%m/%Y} · versão {c.version} · fechado em {c.closed_at:%d/%m/%Y}"]
    )
    w.writerow([f"Assinatura SHA-256: {c.content_hash}"])
    w.writerow([NOTAS[0] + " " + NOTAS[1]])
    return "﻿" + buf.getvalue(), f"ponto_{mes}_v{c.version}.csv"


# ---------- indicadores


def _cobertura(dia: att._Dia, presenca: dict[UUID, list[tuple[int, int]]]) -> dict[UUID, tuple[int, int]]:
    """Por setor: (minutos de postos exigidos, minutos atendidos limitados à demanda da faixa)."""
    out: dict[UUID, tuple[int, int]] = {}
    for setor, lista in wc.demands_for(dia.day, dia.demands).items():
        faixas = [(d.start, d.end, d.min_people) for d in lista]
        estadias = presenca.get(setor, [])
        cortes = sorted({x for a, b, _ in faixas for x in (a, b)} | {x for a, b in estadias for x in (a, b)})
        exigido = atendido = 0
        for a, b in zip(cortes, cortes[1:], strict=False):
            r = max((m for s, e, m in faixas if s <= a and b <= e), default=0)
            if r == 0:
                continue
            p = sum(1 for s, e in estadias if s <= a and b <= e)
            exigido += (b - a) * r
            atendido += (b - a) * min(p, r)
        out[setor] = (exigido, atendido)
    return out


def _planejada(dia: att._Dia) -> dict[UUID, list[tuple[int, int]]]:
    out: dict[UUID, list[tuple[int, int]]] = {}
    for c in dia.cells.values():
        if c.kind != "turno" or c.sector_id is None:
            continue
        ini = c.start or 0
        fim = ini + c.span
        if c.break_minutes:
            bi = ini + c.break_offset()
            trechos = [(ini, bi), (bi + c.break_minutes, fim)]
        else:
            trechos = [(ini, fim)]
        out.setdefault(c.sector_id, []).extend(t for t in trechos if t[1] > t[0])
    return out


def _ind(n: int, d: int, formula: str) -> sc.Indicator:
    return sc.Indicator(
        value=round(100 * n / d, 1) if d else None, numerator=n, denominator=d, formula=formula
    )


F_COB_PLAN = (
    "100 × minutos de postos cobertos pela escala publicada (limitados à demanda da faixa) ÷ minutos exigidos"
)
F_COB_REAL = (
    "100 × minutos de postos com gente presente (limitados à demanda da faixa) ÷ minutos exigidos, "
    "dias encerrados"
)
F_PONT = (
    "100 × entradas dentro da tolerância ÷ entradas registradas em dia de turno (pendências e faltas à parte)"
)


def indicators(db: Session, user: User, store_id: UUID, ini: date, fim: date) -> sc.IndicatorsOut:
    store = get_accessible_store(db, user, store_id)
    hoje = att._hoje(store)
    fim = min(fim, hoje)
    if fim < ini:
        raise ws._violation("O período termina antes de começar (ou começa depois de hoje).")
    if (fim - ini).days + 1 > MAX_DIAS_INDICADORES:
        raise ws._violation(f"Escolha no máximo {MAX_DIAS_INDICADORES} dias.")
    dias, por = _apura_periodo(db, store, ini, fim)
    plan: dict[UUID, list[int]] = {}
    real: dict[UUID, list[int]] = {}
    encerrados = no_prazo = avaliaveis = pendentes = subs = 0
    for dia in dias:
        subs += len(dia.subs)
        if not dia.pub:
            continue  # sem escala publicada não há base para cobertura nem pontualidade
        for s, (e, a) in _cobertura(dia, _planejada(dia)).items():
            v = plan.setdefault(s, [0, 0])
            v[0] += a
            v[1] += e
        if dia.day >= hoje:
            continue
        encerrados += 1
        for s, (e, a) in _cobertura(dia, att._presenca(dia)).items():
            v = real.setdefault(s, [0, 0])
            v[0] += a
            v[1] += e
        for p in dia.pessoas.values():
            if p.cell is None or p.cell.kind != "turno" or p.status == "falta":
                continue
            if p.status == "entrada_pendente":
                pendentes += 1
                continue
            if att._efetivo(p, "entrada", dia.store) is None:
                continue
            avaliaveis += 1
            no_prazo += 1 if p.late <= dia.tol else 0
    total = sc.TimesheetTotals()
    for cs in por.values():
        _soma_totais(total, _totais(cs))
    setores = []
    nomes = dias[0].sectors
    for s in sorted(set(plan) | set(real), key=lambda x: nomes.get(x, "")):
        pa, pe = plan.get(s, [0, 0])
        ra, re_ = real.get(s, [0, 0])
        setores.append(
            sc.SectorIndicators(
                sector_id=s,
                sector_name=nomes.get(s, "Setor"),
                coverage_planned=_ind(pa, pe, F_COB_PLAN),
                coverage_actual=_ind(ra, re_, F_COB_REAL),
                uncovered_minutes=re_ - ra,
            )
        )
    pa = sum(v[0] for v in plan.values())
    pe = sum(v[1] for v in plan.values())
    ra = sum(v[0] for v in real.values())
    re_ = sum(v[1] for v in real.values())
    return sc.IndicatorsOut(
        store_id=store.id,
        store_name=store.name,
        start=ini,
        end=fim,
        closed_days=encerrados,
        coverage_planned=_ind(pa, pe, F_COB_PLAN),
        coverage_actual=_ind(ra, re_, F_COB_REAL),
        punctuality=_ind(no_prazo, avaliaveis, F_PONT),
        uncovered_minutes=re_ - ra,
        pending=pendentes,
        substitutions=subs,
        totals=total,
        sectors=setores,
        notes=[
            NOTAS[0],
            'Sem base no período aparece como "Sem dados". '
            "Excesso de gente numa faixa não compensa falta em outra.",
            "Hoje entra só na cobertura planejada; a realizada e a pontualidade usam os dias já encerrados.",
            "Dias sem escala publicada ficam fora da cobertura e da pontualidade.",
        ],
    )
