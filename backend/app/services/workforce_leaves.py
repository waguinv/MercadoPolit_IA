"""Férias e afastamentos por pessoa.

Registro de controle interno: o período tira a pessoa da escala (o motor não a escala, a grade mostra o
afastamento e o ponto não cobra marcação). Férias adiantadas ficam como dias a descontar das próximas férias;
quem desconta informa quantos dias ao lançar as férias. O sistema não calcula direito a férias, abono nem
valores: isso é do Departamento Pessoal e da folha.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.workforce import WfLeave, WfSchedule
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_attendance as att
from app.services import workforce_check as wc
from app.services import workforce_schedule as ws
from app.services.locations import NotFoundError

MAX_DIAS = 366


def _dias(lv: WfLeave) -> int:
    return (lv.ends_on - lv.starts_on).days + 1


def leave_out(lv: WfLeave) -> sc.LeaveOut:
    return sc.LeaveOut(
        id=lv.id,
        employee_id=lv.employee_id,
        kind=lv.kind,
        starts_on=lv.starts_on,
        ends_on=lv.ends_on,
        days=_dias(lv),
        advance_days_deducted=lv.advance_days_deducted,
        note=lv.note,
        cancelled_at=lv.cancelled_at,
        cancel_reason=lv.cancel_reason,
        created_at=lv.created_at,
    )


def _todos(db: Session, employee_id: UUID) -> list[WfLeave]:
    return list(
        db.scalars(
            select(WfLeave).where(WfLeave.employee_id == employee_id).order_by(WfLeave.starts_on.desc())
        )
    )


def _saldo(leaves: list[WfLeave]) -> tuple[int, int]:
    """(dias de férias adiantadas tirados, dias já descontados em férias), só dos não cancelados."""
    ativos = [lv for lv in leaves if lv.cancelled_at is None]
    tirados = sum(_dias(lv) for lv in ativos if lv.kind == "ferias_adiantadas")
    descontados = sum(lv.advance_days_deducted for lv in ativos if lv.kind == "ferias")
    return tirados, descontados


def _view(leaves: list[WfLeave], warnings: list[str] | None = None) -> sc.LeavesOut:
    tirados, descontados = _saldo(leaves)
    return sc.LeavesOut(
        leaves=[leave_out(lv) for lv in leaves],
        advance_days_taken=tirados,
        advance_days_deducted=descontados,
        advance_days_pending=max(tirados - descontados, 0),
        warnings=warnings or [],
    )


def list_leaves(db: Session, user: User, employee_id: UUID) -> sc.LeavesOut:
    emp = base._employee(db, user, employee_id)
    return _view(_todos(db, emp.id))


def _meses_fechados(db: Session, store_id: UUID, ini: date, fim: date) -> list[str]:
    meses: list[str] = []
    d = ini.replace(day=1)
    while d <= fim:
        if att.mes_fechado(db, store_id, d) is not None:
            meses.append(f"{d:%m/%Y}")
        d = (d + timedelta(days=32)).replace(day=1)
    return meses


def _turnos_publicados(db: Session, store_id: UUID, employee_id: UUID, ini: date, fim: date) -> list[str]:
    """Avisos de escalas publicadas que ainda têm turno da pessoa nos dias do afastamento."""
    avisos: list[str] = []
    escalas = db.scalars(
        select(WfSchedule).where(
            WfSchedule.store_id == store_id,
            WfSchedule.status.in_(ws.PUBLICADAS),
            WfSchedule.starts_on <= fim,
            WfSchedule.ends_on >= ini,
        )
    )
    for s in escalas:
        rev = ws.latest_revision(db, s.id)
        if rev is None:
            continue
        dias = sorted(
            c.day
            for c in (ws.cell_from_json(x) for x in rev.cells)
            if c.employee_id == employee_id and c.kind == "turno" and ini <= c.day <= fim
        )
        if dias:
            avisos.append(
                f"A escala publicada de {s.starts_on:%d/%m} a {s.ends_on:%d/%m} tem turno desta pessoa em "
                + ", ".join(wc.dm(d) for d in dias[:5])
                + ("…" if len(dias) > 5 else "")
                + ". Corrija a escala (nova revisão) para o mural ficar certo; o ponto já não cobra os dias."
            )
    return avisos


def create_leave(
    db: Session, actor: User, employee_id: UUID, data: sc.LeaveCreate
) -> tuple[sc.LeavesOut, bool]:
    emp = base._employee(db, actor, employee_id)
    existente = db.scalar(
        select(WfLeave).where(
            WfLeave.organization_id == actor.organization_id,
            WfLeave.client_request_id == data.client_request_id,
        )
    )
    if existente is not None:
        if (existente.employee_id, existente.kind, existente.starts_on, existente.ends_on) != (
            emp.id,
            data.kind,
            data.starts_on,
            data.ends_on,
        ):
            raise base.ConflictError("client_request_id já usado com dados diferentes.")
        return _view(_todos(db, emp.id)), False
    if data.ends_on < data.starts_on:
        raise base.ConflictError("O último dia não pode ser antes do primeiro.")
    if (data.ends_on - data.starts_on).days + 1 > MAX_DIAS:
        raise base.ConflictError(f"Período longo demais: no máximo {MAX_DIAS} dias por lançamento.")
    todos = _todos(db, emp.id)
    choque = next(
        (
            lv
            for lv in todos
            if lv.cancelled_at is None and lv.starts_on <= data.ends_on and lv.ends_on >= data.starts_on
        ),
        None,
    )
    if choque is not None:
        raise base.ConflictError(
            f"Já existe {base.LEAVE_LABEL[choque.kind].lower()} de {choque.starts_on:%d/%m/%Y} a "
            f"{choque.ends_on:%d/%m/%Y} nesses dias."
        )
    if data.advance_days_deducted:
        if data.kind != "ferias":
            raise base.ConflictError("Só dá para descontar dias adiantados ao lançar férias.")
        tirados, descontados = _saldo(todos)
        if data.advance_days_deducted > tirados - descontados:
            raise base.ConflictError(
                f"Esta pessoa tem {max(tirados - descontados, 0)} dia(s) de férias adiantadas a descontar."
            )
    fechados = _meses_fechados(db, emp.store_id, data.starts_on, data.ends_on)
    if fechados:
        raise base.ConflictError(
            f"O mês {', '.join(fechados)} já foi fechado no ponto: reabra o mês antes de lançar."
        )
    lv = WfLeave(
        organization_id=emp.organization_id,
        store_id=emp.store_id,
        employee_id=emp.id,
        kind=data.kind,
        starts_on=data.starts_on,
        ends_on=data.ends_on,
        advance_days_deducted=data.advance_days_deducted,
        note=data.note or None,
        client_request_id=data.client_request_id,
        created_by=actor.id,
    )
    db.add(lv)
    db.flush()
    base._audit(
        db,
        actor,
        "wf.leave.created",
        "wf_leave",
        lv.id,
        employee_id=str(emp.id),
        kind=data.kind,
        starts_on=data.starts_on.isoformat(),
        ends_on=data.ends_on.isoformat(),
        advance_days_deducted=data.advance_days_deducted,
    )
    avisos = _turnos_publicados(db, emp.store_id, emp.id, data.starts_on, data.ends_on)
    db.commit()
    return _view(_todos(db, emp.id), avisos), True


def cancel_leave(db: Session, actor: User, leave_id: UUID, data: sc.LeaveCancel) -> sc.LeavesOut:
    lv = db.scalar(
        select(WfLeave).where(WfLeave.id == leave_id, WfLeave.organization_id == actor.organization_id)
    )
    if lv is None or (actor.store_id is not None and lv.store_id != actor.store_id):
        raise NotFoundError("Afastamento não encontrado.")
    if lv.cancelled_at is not None:
        raise base.ConflictError("Este afastamento já foi cancelado.")
    fechados = _meses_fechados(db, lv.store_id, lv.starts_on, lv.ends_on)
    if fechados:
        raise base.ConflictError(f"O mês {', '.join(fechados)} já foi fechado no ponto: reabra antes.")
    todos = _todos(db, lv.employee_id)
    if lv.kind == "ferias_adiantadas":
        tirados, descontados = _saldo(todos)
        if tirados - _dias(lv) < descontados:
            raise base.ConflictError(
                "Estes dias adiantados já foram descontados em férias lançadas depois: cancele antes essas."
            )
    lv.cancelled_at = datetime.now(UTC)
    lv.cancelled_by = actor.id
    lv.cancel_reason = data.reason
    base._audit(db, actor, "wf.leave.cancelled", "wf_leave", lv.id, reason=data.reason)
    db.commit()
    return _view(_todos(db, lv.employee_id))

