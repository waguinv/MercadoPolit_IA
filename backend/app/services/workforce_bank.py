"""Banco de feriados: horas que cada pessoa ganhou trabalhando em feriado e horas que já tirou de folga.

Crédito: feriado trabalhado, com as horas trabalhadas naquele dia (sem o intervalo).
Débito: folga de feriado ("compensa"), com um dia de trabalho do vínculo
(carga semanal ÷ dias de trabalho da semana).
Saldo positivo: a loja deve folga à pessoa. Saldo negativo: a pessoa tirou folga antes de ter o
feriado (deve horas).
Conta só as escalas publicadas; os rascunhos aparecem como previsão, à parte.
A folga de feriado entra no saldo mesmo aguardando a aprovação do gerente (aparece marcada como pendente).
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.workforce import WfAssignment, WfContract, WfEmployee, WfSchedule
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_check as wc
from app.services import workforce_schedule as ws
from app.services.locations import get_accessible_store

DIAS_DE_TRABALHO = {"5x2": 5, "6x1": 6}


@dataclass
class _Lanc:
    cell: wc.Cell
    published: bool


def minutos_do_dia(contrato: WfContract | None) -> int:
    """Um dia de trabalho do vínculo: o que uma folga de feriado desconta do banco."""
    if contrato is None:
        return 0
    return contrato.weekly_minutes // DIAS_DE_TRABALHO.get(contrato.regime, 6)


def holiday_bank_report(db: Session, user: User, store_id: UUID) -> sc.HolidayBankOut:
    store = get_accessible_store(db, user, store_id)
    escalas = list(db.scalars(select(WfSchedule).where(WfSchedule.store_id == store.id)))
    lanc: dict[tuple[UUID, date], _Lanc] = {}
    for e in escalas:
        if e.status in ws.PUBLICADAS:
            rev = ws.latest_revision(db, e.id)
            # O gerente pode aprovar depois de publicar: a aprovação fica na célula da grade.
            aprovadas = set(
                db.execute(
                    select(WfAssignment.employee_id, WfAssignment.day).where(
                        WfAssignment.schedule_id == e.id,
                        WfAssignment.kind == "compensa",
                        WfAssignment.approved_at.is_not(None),
                    )
                ).tuples()
            )
            for d in rev.cells if rev else []:
                c = ws.cell_from_json(d)
                if c.kind in ("turno", "compensa"):
                    c.approved = c.approved or (c.employee_id, c.day) in aprovadas
                    lanc[(c.employee_id, c.day)] = _Lanc(c, True)
    for e in escalas:
        if e.status == "rascunho":
            for a in db.scalars(
                select(WfAssignment).where(
                    WfAssignment.schedule_id == e.id, WfAssignment.kind.in_(("turno", "compensa"))
                )
            ):
                lanc.setdefault((a.employee_id, a.day), _Lanc(ws._cell_of(a), False))
    if not lanc:
        return sc.HolidayBankOut(store_id=store.id, people=[])
    dias = [d for _, d in lanc]
    feriados = base.active_holiday_names(db, store.id, min(dias), max(dias))
    emps = {e.id: e for e in db.scalars(select(WfEmployee).where(WfEmployee.store_id == store.id))}
    contratos: dict[UUID, list[WfContract]] = {}
    for c in db.scalars(select(WfContract).where(WfContract.employee_id.in_(emps))):
        contratos.setdefault(c.employee_id, []).append(c)

    def contrato_em(eid: UUID, d: date) -> WfContract | None:
        validos = [
            c for c in contratos.get(eid, []) if c.starts_on <= d and (c.ends_on is None or d <= c.ends_on)
        ]
        return max(validos, key=lambda c: c.starts_on) if validos else None

    pessoas: dict[UUID, sc.HolidayBankPerson] = {}
    for (eid, d), item in sorted(lanc.items(), key=lambda kv: kv[0][1]):
        c = item.cell
        if eid not in emps or (c.kind == "turno" and d not in feriados):
            continue
        p = pessoas.get(eid)
        if p is None:
            p = pessoas[eid] = sc.HolidayBankPerson(employee_id=eid, full_name=emps[eid].full_name)
        if c.kind == "turno":
            minutos, dias_ = c.worked, 1
            entrada = sc.HolidayBankEntry(
                day=d, kind="feriado", holiday_name=feriados[d], minutes=minutos, published=item.published
            )
        else:
            minutos, dias_ = -minutos_do_dia(contrato_em(eid, d)), -1
            aprovada = c.approved
            entrada = sc.HolidayBankEntry(
                day=d, kind="folga", minutes=minutos, published=item.published, approved=aprovada
            )
            p.pending_approval += not aprovada
        p.entries.append(entrada)
        p.planned_balance_minutes += minutos
        p.planned_balance_days += dias_
        if item.published:
            p.balance_minutes += minutos
            p.balance_days += dias_
    return sc.HolidayBankOut(
        store_id=store.id, people=sorted(pessoas.values(), key=lambda p: p.full_name)
    )
