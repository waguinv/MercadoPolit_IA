"""Etapa 6.2: cobertura mínima, exceções de calendário e escala em rascunho (grade manual).

- Tudo dentro da organização do ator; usuário restrito a uma loja só enxerga a sua; outro caso = 404.
- Edição da grade com `version`: duas pessoas editando a mesma versão não se sobrescrevem
  (a segunda recebe 409).
- Célula com dado impossível (sem vínculo na data, setor sem habilitação, turno de outra loja)
  é recusada (422).
  Os demais conflitos (descanso, dias seguidos, domingos, feriado, cobertura) ficam no relatório do validador:
  o rascunho pode ficar incompleto; a publicação (6.3) só passa sem conflito obrigatório.
- Auditoria sem dados pessoais.
"""

from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.workforce import (
    WfAssignment,
    WfContract,
    WfDayLimit,
    WfDemand,
    WfEmployee,
    WfEmployeeSkill,
    WfHoliday,
    WfSchedule,
    WfSector,
    WfShiftTemplate,
)
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_check as wc
from app.services import workforce_rules as wr
from app.services.locations import NotFoundError, get_accessible_store

ConflictError = base.ConflictError
RuleViolation = base.RuleViolation
MAX_DIAS = 62


def _violation(msg: str) -> RuleViolation:
    return RuleViolation([wr.Problem("dados", wr.OBRIGATORIA, msg)])


def _own(user: User, obj: Any, what: str) -> Any:
    if (
        obj is None
        or obj.organization_id != user.organization_id
        or (user.store_id is not None and obj.store_id != user.store_id)
    ):
        raise NotFoundError(f"{what} não encontrado(a).")
    return obj


def _sector_of_store(db: Session, store_id: UUID, sector_id: UUID) -> WfSector:
    s = db.get(WfSector, sector_id)
    if s is None or s.store_id != store_id:
        raise NotFoundError("Setor não encontrado nesta loja.")
    return s


# ---------- cobertura mínima ----------


def _check_demand(start: int, end: int, weekdays: int, on_date: date | None) -> None:
    if end <= start:
        raise _violation("A faixa precisa terminar depois de começar (use 24:00 para o fim do dia).")
    if on_date is None and weekdays == 0:
        raise _violation("Escolha pelo menos um dia da semana.")


def list_demands(db: Session, user: User, store_id: UUID) -> list[WfDemand]:
    store = get_accessible_store(db, user, store_id)
    q = select(WfDemand).where(WfDemand.store_id == store.id)
    return list(db.scalars(q.order_by(WfDemand.on_date.nulls_first(), WfDemand.start_minute)))


def create_demand(db: Session, actor: User, store_id: UUID, data: sc.DemandData) -> WfDemand:
    store = get_accessible_store(db, actor, store_id)
    _sector_of_store(db, store.id, data.sector_id)
    _check_demand(data.start_minute, data.end_minute, data.weekdays, data.on_date)
    d = WfDemand(
        organization_id=store.organization_id,
        store_id=store.id,
        sector_id=data.sector_id,
        weekdays=127 if data.on_date else data.weekdays,
        on_date=data.on_date,
        start_minute=data.start_minute,
        end_minute=data.end_minute,
        min_people=data.min_people,
    )
    db.add(d)
    db.flush()
    base._audit(db, actor, "wf.demand.created", "wf_demand", d.id, store_id=str(store.id))
    db.commit()
    return d


def update_demand(db: Session, actor: User, demand_id: UUID, data: sc.DemandUpdate) -> WfDemand:
    d = _own(actor, db.get(WfDemand, demand_id), "Faixa")
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    novo = {k: changes.get(k, getattr(d, k)) for k in ("start_minute", "end_minute", "weekdays")}
    _check_demand(novo["start_minute"], novo["end_minute"], novo["weekdays"], d.on_date)
    for k, v in changes.items():
        setattr(d, k, v)
    base._audit(db, actor, "wf.demand.updated", "wf_demand", d.id, fields=sorted(changes))
    db.commit()
    return d


def delete_demand(db: Session, actor: User, demand_id: UUID) -> None:
    d = _own(actor, db.get(WfDemand, demand_id), "Faixa")
    base._audit(db, actor, "wf.demand.deleted", "wf_demand", d.id)
    db.delete(d)
    db.commit()


# ---------- horário máximo de saída em datas ----------


def list_day_limits(db: Session, user: User, store_id: UUID) -> list[WfDayLimit]:
    store = get_accessible_store(db, user, store_id)
    return list(
        db.scalars(select(WfDayLimit).where(WfDayLimit.store_id == store.id).order_by(WfDayLimit.day))
    )


def create_day_limit(db: Session, actor: User, store_id: UUID, data: sc.DayLimitCreate) -> WfDayLimit:
    store = get_accessible_store(db, actor, store_id)
    lim = WfDayLimit(
        organization_id=store.organization_id,
        store_id=store.id,
        day=data.day,
        latest_end_minute=data.latest_end_minute,
        reason=data.reason.strip(),
    )
    db.add(lim)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe horário máximo cadastrado nesta data.") from exc
    base._audit(db, actor, "wf.day_limit.created", "wf_day_limit", lim.id, day=data.day.isoformat())
    db.commit()
    return lim


def delete_day_limit(db: Session, actor: User, limit_id: UUID) -> None:
    lim = _own(actor, db.get(WfDayLimit, limit_id), "Data")
    base._audit(db, actor, "wf.day_limit.deleted", "wf_day_limit", lim.id, day=lim.day.isoformat())
    db.delete(lim)
    db.commit()


# ---------- escalas ----------


def list_schedules(db: Session, user: User, store_id: UUID) -> list[WfSchedule]:
    store = get_accessible_store(db, user, store_id)
    q = select(WfSchedule).where(WfSchedule.store_id == store.id).order_by(WfSchedule.starts_on.desc())
    return list(db.scalars(q))


def create_schedule(
    db: Session, actor: User, store_id: UUID, data: sc.ScheduleCreate
) -> tuple[WfSchedule, bool]:
    store = get_accessible_store(db, actor, store_id)
    existing = db.scalar(
        select(WfSchedule).where(
            WfSchedule.organization_id == actor.organization_id,
            WfSchedule.client_request_id == data.client_request_id,
        )
    )
    if existing is not None:
        if (existing.store_id, existing.starts_on, existing.ends_on) != (
            store.id,
            data.starts_on,
            data.ends_on,
        ):
            raise ConflictError("client_request_id já usado com dados diferentes.")
        return existing, False
    if data.ends_on < data.starts_on:
        raise _violation("O fim do período é antes do início.")
    if (data.ends_on - data.starts_on).days + 1 > MAX_DIAS:
        raise _violation(f"O período pode ter no máximo {MAX_DIAS} dias.")
    s = WfSchedule(
        organization_id=store.organization_id,
        store_id=store.id,
        starts_on=data.starts_on,
        ends_on=data.ends_on,
        week_start=data.starts_on.weekday() if data.week_start is None else data.week_start,
        status="rascunho",
        version=1,
        note=data.note,
        client_request_id=data.client_request_id,
        created_by=actor.id,
    )
    db.add(s)
    db.flush()
    base._audit(
        db,
        actor,
        "wf.schedule.created",
        "wf_schedule",
        s.id,
        store_id=str(store.id),
        starts_on=data.starts_on.isoformat(),
        ends_on=data.ends_on.isoformat(),
    )
    db.commit()
    return s, True


def _schedule(db: Session, user: User, schedule_id: UUID) -> WfSchedule:
    return _own(user, db.get(WfSchedule, schedule_id), "Escala")


def _people(
    db: Session, s: WfSchedule
) -> tuple[list[WfEmployee], dict[UUID, wc.Person], dict[UUID, WfContract]]:
    """Pessoas da loja com algum vínculo dentro do período da escala."""
    emps = {e.id: e for e in db.scalars(select(WfEmployee).where(WfEmployee.store_id == s.store_id))}
    if not emps:
        return [], {}, {}
    contracts = list(
        db.scalars(
            select(WfContract).where(
                WfContract.employee_id.in_(emps),
                WfContract.starts_on <= s.ends_on,
                (WfContract.ends_on.is_(None)) | (WfContract.ends_on >= s.starts_on),
            )
        )
    )
    by_emp: dict[UUID, list[WfContract]] = {}
    for c in contracts:
        by_emp.setdefault(c.employee_id, []).append(c)
    skills: dict[UUID, set[UUID]] = {}
    for sk in db.scalars(select(WfEmployeeSkill).where(WfEmployeeSkill.employee_id.in_(list(by_emp)))):
        skills.setdefault(sk.employee_id, set()).add(sk.sector_id)
    people = {
        eid: wc.Person(
            eid,
            emps[eid].sector_id,
            skills.get(eid, set()),
            [wc.Contract(c.starts_on, c.ends_on, c.regime, c.weekly_minutes) for c in cs],
        )
        for eid, cs in by_emp.items()
    }
    shown = {eid: _contract_shown(cs, s.starts_on) for eid, cs in by_emp.items()}
    return [emps[eid] for eid in by_emp], people, shown


def _contract_shown(cs: list[WfContract], on: date) -> WfContract:
    """Vínculo mostrado na grade: o que vale no início do período ou, se ainda não começou, o primeiro."""
    antes = [c for c in cs if c.starts_on <= on]
    return max(antes, key=lambda c: c.starts_on) if antes else min(cs, key=lambda c: c.starts_on)


def _cell_of(a: WfAssignment) -> wc.Cell:
    return wc.Cell(
        a.employee_id,
        a.day,
        a.kind,
        a.sector_id,
        a.start_minute,
        a.end_minute,
        a.break_minutes or 0,
        a.break_start_minute,
        a.shift_code,
    )


def grid(db: Session, user: User, schedule_id: UUID) -> sc.GridOut:
    s = _schedule(db, user, schedule_id)
    emps, people, shown = _people(db, s)
    sectors = list(
        db.scalars(select(WfSector).where(WfSector.store_id == s.store_id).order_by(WfSector.name))
    )
    sector_name = {x.id: x.name for x in sectors}
    shifts = base.list_shifts(db, user, s.store_id)
    assignments = list(db.scalars(select(WfAssignment).where(WfAssignment.schedule_id == s.id)))
    holidays = {
        h.day: h.name
        for h in db.scalars(
            select(WfHoliday).where(
                WfHoliday.store_id == s.store_id, WfHoliday.day >= s.starts_on, WfHoliday.day <= s.ends_on
            )
        )
    }
    limits = {
        x.day: (x.latest_end_minute, x.reason)
        for x in db.scalars(
            select(WfDayLimit).where(
                WfDayLimit.store_id == s.store_id, WfDayLimit.day >= s.starts_on, WfDayLimit.day <= s.ends_on
            )
        )
    }
    demands = [
        wc.Demand(d.sector_id, d.weekdays, d.on_date, d.start_minute, d.end_minute, d.min_people)
        for d in db.scalars(select(WfDemand).where(WfDemand.store_id == s.store_id))
    ]
    rows = base._rule_rows(db, s.organization_id, s.store_id)
    cache: dict[date, dict[str, Any]] = {}

    def rules_on(d: date) -> dict[str, Any]:
        if d not in cache:
            cache[d] = {k: v.value for k, v in wr.effective_rules(rows, d).items()}
        return cache[d]

    report = wc.validate(
        s.starts_on,
        s.ends_on,
        s.week_start,
        list(people.values()),
        [_cell_of(a) for a in assignments],
        demands,
        holidays,
        limits,
        rules_on,
    )
    emps.sort(key=lambda e: (sector_name.get(e.sector_id, ""), e.full_name))
    return sc.GridOut(
        schedule=sc.ScheduleOut.model_validate(s),
        days=[
            sc.GridDay(
                day=d,
                weekday=d.weekday(),
                holiday=holidays.get(d),
                latest_end_minute=limits[d][0] if d in limits else None,
            )
            for d in wc.periodo(s.starts_on, s.ends_on)
        ],
        people=[
            sc.GridPerson(
                id=e.id,
                full_name=e.full_name,
                job_title=e.job_title,
                sector_id=e.sector_id,
                skill_sector_ids=sorted(people[e.id].skills, key=str),
                regime=shown[e.id].regime,
                weekly_minutes=shown[e.id].weekly_minutes,
            )
            for e in emps
        ],
        sectors=[sc.SectorOut.model_validate(x) for x in sectors],
        shifts=[base.shift_view(db, user, x) for x in shifts],
        cells=[
            sc.CellOut(
                employee_id=a.employee_id,
                day=a.day,
                kind=a.kind,
                shift_code=a.shift_code,
                sector_id=a.sector_id,
                start_minute=a.start_minute,
                end_minute=a.end_minute,
                break_minutes=a.break_minutes,
                break_start_minute=a.break_start_minute,
            )
            for a in sorted(assignments, key=lambda a: (a.day, str(a.employee_id)))
        ],
        report=sc.ReportOut(
            issues=[sc.IssueOut(**i.__dict__) for i in report.issues],
            gaps=[
                sc.GapOut(
                    sector_id=g.sector_id,
                    day=g.day,
                    start_minute=g.start,
                    end_minute=g.end,
                    required=g.required,
                    scheduled=g.scheduled,
                    minutes=g.minutes,
                )
                for g in report.gaps
            ],
            coverage=[
                sc.CoverageOut(
                    sector_id=c.sector_id,
                    required_minutes=c.required_minutes,
                    covered_minutes=c.covered_minutes,
                    percent=c.percent,
                )
                for c in report.coverage
            ],
            summaries=[sc.SummaryOut(**x.__dict__) for x in report.summaries],
            notes=report.notes,
            blocking=len(report.blocking),
        ),
    )


def update_cells(db: Session, actor: User, schedule_id: UUID, data: sc.CellsUpdate) -> WfSchedule:
    s = _schedule(db, actor, schedule_id)
    if s.status != "rascunho":
        raise ConflictError("Só o rascunho pode ser alterado.")
    _, people, _ = _people(db, s)
    shifts = {
        x.id: x for x in db.scalars(select(WfShiftTemplate).where(WfShiftTemplate.store_id == s.store_id))
    }
    sectors = {x.id: x for x in db.scalars(select(WfSector).where(WfSector.store_id == s.store_id))}
    final: dict[tuple[UUID, date], sc.CellEdit] = {}
    for ch in data.changes:
        final[(ch.employee_id, ch.day)] = ch  # a última mudança da mesma célula vale
    for (emp_id, day), ch in final.items():
        if not s.starts_on <= day <= s.ends_on:
            raise _violation(f"{day:%d/%m/%Y} está fora do período da escala.")
        person = people.get(emp_id)
        if person is None:
            raise NotFoundError("Pessoa não encontrada nesta escala.")
        if ch.kind == "vazio":
            continue
        if person.contract_on(day) is None:
            raise _violation(f"{day:%d/%m}: a pessoa não tem vínculo em vigor nesta data.")
        if ch.kind == "turno":
            sh = shifts.get(ch.shift_id) if ch.shift_id else None
            if sh is None:
                raise NotFoundError("Turno não encontrado nesta loja.")
            if not sh.is_active:
                raise _violation(f"O turno {sh.code} está fora de uso.")
            sector_id = ch.sector_id or person.sector_id
            if sector_id not in sectors or not sectors[sector_id].is_active:
                raise NotFoundError("Setor não encontrado nesta loja.")
            if not person.can_cover(sector_id):
                raise _violation(f"A pessoa não está habilitada no setor {sectors[sector_id].name}.")

    # Trava otimista: só grava se ninguém salvou outra versão no meio do caminho.
    res = db.execute(
        update(WfSchedule)
        .where(WfSchedule.id == s.id, WfSchedule.version == data.version)
        .values(version=data.version + 1)
    )
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Outra pessoa alterou esta escala agora há pouco. A grade foi recarregada; "
            "confira e faça a mudança de novo."
        )
    existing = {
        (a.employee_id, a.day): a
        for a in db.scalars(
            select(WfAssignment).where(
                WfAssignment.schedule_id == s.id, WfAssignment.employee_id.in_({k[0] for k in final})
            )
        )
    }
    for key, ch in final.items():
        a = existing.get(key)
        if ch.kind == "vazio":
            if a is not None:
                db.delete(a)
            continue
        if a is None:
            a = WfAssignment(
                organization_id=s.organization_id,
                schedule_id=s.id,
                employee_id=key[0],
                day=key[1],
                kind=ch.kind,
                updated_by=actor.id,
            )
            db.add(a)
        a.kind, a.updated_by = ch.kind, actor.id
        if ch.kind == "turno":
            sh = shifts[ch.shift_id]  # type: ignore[index]
            a.shift_id, a.shift_code = sh.id, sh.code
            a.sector_id = ch.sector_id or people[key[0]].sector_id
            a.start_minute, a.end_minute = sh.start_minute, sh.end_minute
            a.break_minutes, a.break_start_minute = sh.break_minutes, sh.break_start_minute
        else:
            a.shift_id = a.shift_code = a.sector_id = None
            a.start_minute = a.end_minute = a.break_minutes = a.break_start_minute = None
    base._audit(
        db,
        actor,
        "wf.schedule.cells_updated",
        "wf_schedule",
        s.id,
        cells=len(final),
        version=data.version + 1,
    )
    db.commit()
    db.refresh(s)
    return s
