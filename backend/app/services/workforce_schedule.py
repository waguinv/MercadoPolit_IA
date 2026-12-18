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

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.user import Role, User
from app.models.workforce import (
    WfAssignment,
    WfContract,
    WfDayLimit,
    WfDemand,
    WfEmployee,
    WfEmployeeSkill,
    WfHistoryDay,
    WfSchedule,
    WfScheduleRevision,
    WfSector,
    WfShiftTemplate,
)
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_check as wc
from app.services import workforce_engine as we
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


# Afastamentos lidos antes do início: cobre a janela de histórico (dias seguidos, descanso e domingos).
LEAVE_HISTORY_DAYS = 60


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
    afastados = base.leave_days(db, s.store_id, s.starts_on - timedelta(days=LEAVE_HISTORY_DAYS), s.ends_on)
    banco = holiday_bank(db, s.store_id, s.starts_on, set(by_emp), excluir=s.id)
    turnos_loja = db.scalars(select(WfShiftTemplate).where(WfShiftTemplate.store_id == s.store_id))
    codigos = {t.id: t.code for t in turnos_loja}
    people = {
        eid: wc.Person(
            eid,
            emps[eid].sector_id,
            skills.get(eid, set()),
            [wc.Contract(c.starts_on, c.ends_on, c.regime, c.weekly_minutes) for c in cs],
            afastados.get(eid, {}),
            emps[eid].fixed_shift_id,
            codigos.get(emps[eid].fixed_shift_id),  # type: ignore[arg-type]
            emps[eid].fixed_day_off,
            banco.get(eid, []),
            emps[eid].fixed_day_off_2,
        )
        for eid, cs in by_emp.items()
    }
    shown = {eid: _contract_shown(cs, s.starts_on) for eid, cs in by_emp.items()}
    return [emps[eid] for eid in by_emp], people, shown


def holiday_bank(
    db: Session, store_id: UUID, before: date, people: set[UUID], excluir: UUID | None = None
) -> dict[UUID, list[date]]:
    """Banco de folgas de feriado até a véspera de `before`, pelas escalas publicadas da loja.

    Cada feriado trabalhado dá direito a uma folga; cada folga de feriado ("compensa") tira a mais antiga.
    Devolve, por pessoa, a data dos feriados trabalhados cuja folga ainda não foi tirada.
    """
    if not people:
        return {}
    escalas = list(
        db.scalars(
            select(WfSchedule)
            .where(
                WfSchedule.store_id == store_id,
                WfSchedule.status.in_(PUBLICADAS),
                WfSchedule.starts_on < before,
            )
            .order_by(WfSchedule.starts_on)
        )
    )
    escalas = [e for e in escalas if e.id != excluir]
    if not escalas:
        return {}
    celulas: dict[tuple[UUID, date], wc.Cell] = {}
    for e in escalas:
        rev = latest_revision(db, e.id)
        for d in rev.cells if rev else []:
            c = cell_from_json(d)
            if c.day < before and c.employee_id in people:
                celulas[(c.employee_id, c.day)] = c
    if not celulas:
        return {}
    feriados = base.active_holiday_names(db, store_id, min(d for _, d in celulas), before - timedelta(days=1))
    banco: dict[UUID, list[date]] = {}
    for (eid, d), c in sorted(celulas.items(), key=lambda kv: kv[0][1]):
        fila = banco.setdefault(eid, [])
        if c.kind == "turno" and d in feriados:
            fila.append(d)
        elif c.kind == "compensa" and fila:
            fila.pop(0)
    return {eid: fila for eid, fila in banco.items() if fila}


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
        a.kind == "compensa" and a.approved_at is not None,
    )


# Quem aprova folga de feriado trabalhado: o gerente da loja (ou o administrador).
APROVAM_FOLGA_FERIADO = (Role.ADMIN, Role.MANAGER)


EDITAVEIS = ("rascunho", "em_correcao")
PUBLICADAS = ("publicada", "em_correcao")


def cell_json(c: wc.Cell) -> dict[str, Any]:
    return {
        "employee_id": str(c.employee_id),
        "day": c.day.isoformat(),
        "kind": c.kind,
        "shift_code": c.shift_code,
        "sector_id": str(c.sector_id) if c.sector_id else None,
        "start_minute": c.start,
        "end_minute": c.end,
        "break_minutes": c.break_minutes,
        "break_start_minute": c.break_start,
        "approved": c.approved,
    }


def cell_from_json(d: dict[str, Any]) -> wc.Cell:
    return wc.Cell(
        UUID(d["employee_id"]),
        date.fromisoformat(d["day"]),
        d["kind"],
        UUID(d["sector_id"]) if d.get("sector_id") else None,
        d.get("start_minute"),
        d.get("end_minute"),
        d.get("break_minutes") or 0,
        d.get("break_start_minute"),
        d.get("shift_code"),
        bool(d.get("approved")),
    )


def latest_revision(db: Session, schedule_id: UUID) -> WfScheduleRevision | None:
    return db.scalar(
        select(WfScheduleRevision)
        .where(WfScheduleRevision.schedule_id == schedule_id)
        .order_by(WfScheduleRevision.number.desc())
        .limit(1)
    )


@dataclass
class Ctx:
    """Tudo o que o validador e o motor precisam de uma escala, carregado de uma vez."""

    s: WfSchedule
    emps: list[WfEmployee]
    people: dict[UUID, wc.Person]
    shown: dict[UUID, WfContract]
    sectors: list[WfSector]
    shifts: list[WfShiftTemplate]
    holidays: dict[date, str]
    limits: dict[date, tuple[int, str]]
    demands: list[wc.Demand]
    rules_on: Callable[[date], dict[str, Any]]
    hist_days: list[date]
    history: list[wc.Cell]
    hist_locked: set[tuple[UUID, date]]
    assignments: list[WfAssignment]

    def report(self, cells: list[wc.Cell] | None = None) -> wc.Report:
        return wc.validate(
            self.s.starts_on,
            self.s.ends_on,
            self.s.week_start,
            list(self.people.values()),
            [_cell_of(a) for a in self.assignments] if cells is None else cells,
            self.demands,
            self.holidays,
            self.limits,
            self.rules_on,
            self.history,
        )


def context(db: Session, s: WfSchedule) -> Ctx:
    emps, people, shown = _people(db, s)
    sectors = list(
        db.scalars(select(WfSector).where(WfSector.store_id == s.store_id).order_by(WfSector.name))
    )
    shifts = list(
        db.scalars(
            select(WfShiftTemplate)
            .where(WfShiftTemplate.store_id == s.store_id)
            .order_by(WfShiftTemplate.start_minute, WfShiftTemplate.code)
        )
    )
    holidays = base.active_holiday_names(db, s.store_id, s.starts_on, s.ends_on)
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

    janela = wc.history_window(rules_on(s.starts_on))
    hist_days = wc.periodo(s.starts_on - timedelta(days=janela), s.starts_on - timedelta(days=1))
    history, locked = _history(db, s, set(people), hist_days)
    assignments = list(db.scalars(select(WfAssignment).where(WfAssignment.schedule_id == s.id)))
    return Ctx(
        s,
        emps,
        people,
        shown,
        sectors,
        shifts,
        holidays,
        limits,
        demands,
        rules_on,
        hist_days,
        history,
        locked,
        assignments,
    )


def _history(
    db: Session, s: WfSchedule, people: set[UUID], hist_days: list[date]
) -> tuple[list[wc.Cell], set[tuple[UUID, date]]]:
    """Dias antes do período: vale o que está em escala publicada da loja; o resto, o histórico informado."""
    if not hist_days or not people:
        return [], set()
    first, last = hist_days[0], hist_days[-1]
    out: dict[tuple[UUID, date], wc.Cell] = {}
    for h in db.scalars(
        select(WfHistoryDay).where(
            WfHistoryDay.store_id == s.store_id,
            WfHistoryDay.employee_id.in_(people),
            WfHistoryDay.day >= first,
            WfHistoryDay.day <= last,
        )
    ):
        out[(h.employee_id, h.day)] = wc.Cell(
            h.employee_id,
            h.day,
            h.kind,
            h.sector_id,
            h.start_minute,
            h.end_minute,
            h.break_minutes or 0,
            h.break_start_minute,
            h.shift_code,
        )
    locked: set[tuple[UUID, date]] = set()
    outras = db.scalars(
        select(WfSchedule).where(
            WfSchedule.store_id == s.store_id,
            WfSchedule.id != s.id,
            WfSchedule.status.in_(PUBLICADAS),
            WfSchedule.starts_on <= last,
            WfSchedule.ends_on >= first,
        )
    )
    for o in outras:
        rev = latest_revision(db, o.id)
        if rev is None:
            continue
        for d in rev.cells:
            c = cell_from_json(d)
            if first <= c.day <= last and c.employee_id in people:
                out[(c.employee_id, c.day)] = c
                locked.add((c.employee_id, c.day))
        # Dia da pessoa sem célula na escala publicada (sem vínculo naquela data): também é fixo.
        for d in wc.periodo(max(o.starts_on, first), min(o.ends_on, last)):
            for p in people:
                locked.add((p, d))
    return list(out.values()), locked


def _cell_out(c: wc.Cell, locked: bool = False) -> sc.CellOut:
    return sc.CellOut(
        employee_id=c.employee_id,
        day=c.day,
        kind=c.kind,
        shift_code=c.shift_code,
        sector_id=c.sector_id,
        start_minute=c.start,
        end_minute=c.end,
        break_minutes=c.break_minutes if c.kind == "turno" else None,
        break_start_minute=c.break_start,
        locked=locked,
        approved=c.approved,
    )


def report_out(report: wc.Report) -> sc.ReportOut:
    return sc.ReportOut(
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
    )


def _grid_day(ctx: Ctx, d: date) -> sc.GridDay:
    return sc.GridDay(
        day=d,
        weekday=d.weekday(),
        holiday=ctx.holidays.get(d),
        latest_end_minute=ctx.limits[d][0] if d in ctx.limits else None,
    )


def grid(db: Session, user: User, schedule_id: UUID) -> sc.GridOut:
    s = _schedule(db, user, schedule_id)
    ctx = context(db, s)
    report = ctx.report()
    sector_name = {x.id: x.name for x in ctx.sectors}
    emps = sorted(ctx.emps, key=lambda e: (sector_name.get(e.sector_id, ""), e.full_name))
    rev = latest_revision(db, s.id)
    return sc.GridOut(
        schedule=sc.ScheduleOut.model_validate(s),
        days=[_grid_day(ctx, d) for d in wc.periodo(s.starts_on, s.ends_on)],
        history_days=[_grid_day(ctx, d) for d in ctx.hist_days],
        people=[
            sc.GridPerson(
                id=e.id,
                full_name=e.full_name,
                job_title=e.job_title,
                sector_id=e.sector_id,
                skill_sector_ids=sorted(ctx.people[e.id].skills, key=str),
                regime=ctx.shown[e.id].regime,
                weekly_minutes=ctx.shown[e.id].weekly_minutes,
                leave=ctx.people[e.id].leave,
                holiday_bank=ctx.people[e.id].holiday_bank,
            )
            for e in emps
        ],
        sectors=[sc.SectorOut.model_validate(x) for x in ctx.sectors],
        shifts=[base.shift_view(db, user, x) for x in ctx.shifts],
        cells=[
            _cell_out(_cell_of(a)) for a in sorted(ctx.assignments, key=lambda a: (a.day, str(a.employee_id)))
        ],
        history=[
            _cell_out(c, (c.employee_id, c.day) in ctx.hist_locked)
            for c in sorted(ctx.history, key=lambda c: (c.day, str(c.employee_id)))
        ],
        history_locked_days=sorted({d for _, d in ctx.hist_locked}),
        report=report_out(report),
        revision=rev.number if rev else None,
        generation=s.generation,
        can_undo=s.undo_cells is not None,
        holiday_off_approval=any(
            ctx.rules_on(d)["folga_feriado_exige_aprovacao"] for d in {s.starts_on, s.ends_on}
        ),
    )


def _lock(db: Session, s: WfSchedule, version: int, **values: Any) -> None:
    """Trava otimista: só grava se ninguém salvou outra versão no meio do caminho."""
    res = db.execute(
        update(WfSchedule)
        .where(WfSchedule.id == s.id, WfSchedule.version == version, WfSchedule.status == s.status)
        .values(version=version + 1, **values)
    )
    if res.rowcount != 1:
        db.rollback()
        raise ConflictError(
            "Outra pessoa alterou esta escala agora há pouco. A grade foi recarregada; "
            "confira e faça a mudança de novo."
        )


def _editable(s: WfSchedule) -> None:
    if s.status not in EDITAVEIS:
        raise ConflictError("Esta escala está publicada. Use Corrigir para abrir uma nova revisão.")


def _fill(a: Any, c: wc.Cell, shift_id: UUID | None) -> None:
    a.kind = c.kind
    if c.kind == "turno":
        a.shift_code, a.sector_id = c.shift_code, c.sector_id
        a.start_minute, a.end_minute = c.start, c.end
        a.break_minutes, a.break_start_minute = c.break_minutes, c.break_start
    else:
        a.shift_code = a.sector_id = None
        a.start_minute = a.end_minute = a.break_minutes = a.break_start_minute = None
    if hasattr(a, "shift_id"):
        a.shift_id = shift_id if c.kind == "turno" else None


def _template_cell(emp_id: UUID, day: date, sh: WfShiftTemplate, sector_id: UUID | None) -> wc.Cell:
    return wc.Cell(
        emp_id,
        day,
        "turno",
        sector_id,
        sh.start_minute,
        sh.end_minute,
        sh.break_minutes,
        sh.break_start_minute,
        sh.code,
    )


def update_cells(db: Session, actor: User, schedule_id: UUID, data: sc.CellsUpdate) -> WfSchedule:
    s = _schedule(db, actor, schedule_id)
    _editable(s)
    ctx = context(db, s)
    people = ctx.people
    shifts = {x.id: x for x in ctx.shifts}
    sectors = {x.id: x for x in ctx.sectors}
    hist_first = ctx.hist_days[0] if ctx.hist_days else s.starts_on
    final: dict[tuple[UUID, date], sc.CellEdit] = {}
    for ch in data.changes:
        final[(ch.employee_id, ch.day)] = ch  # a última mudança da mesma célula vale
    for (emp_id, day), ch in final.items():
        historico = hist_first <= day < s.starts_on
        if not historico and not s.starts_on <= day <= s.ends_on:
            raise _violation(f"{day:%d/%m/%Y} está fora do período da escala e do histórico que ela usa.")
        person = people.get(emp_id)
        if person is None:
            raise NotFoundError("Pessoa não encontrada nesta escala.")
        if historico and (emp_id, day) in ctx.hist_locked:
            raise _violation(
                f"{day:%d/%m}: este dia já está numa escala publicada; para mudar, corrija aquela escala."
            )
        if ch.kind == "vazio":
            continue
        if person.contract_on(day) is None:
            raise _violation(f"{day:%d/%m}: a pessoa não tem vínculo em vigor nesta data.")
        if ch.kind == "turno":
            sh = shifts.get(ch.shift_id) if ch.shift_id else None
            if sh is None:
                raise NotFoundError("Turno não encontrado nesta loja.")
            if not sh.is_active and not historico:
                raise _violation(f"O turno {sh.code} está fora de uso.")
            sector_id = ch.sector_id or person.sector_id
            if sector_id not in sectors or not sectors[sector_id].is_active:
                raise NotFoundError("Setor não encontrado nesta loja.")
            if not historico and not person.can_cover(sector_id):
                raise _violation(f"A pessoa não está habilitada no setor {sectors[sector_id].name}.")

    _lock(db, s, data.version)
    keys = {k[0] for k in final}
    existing = {
        (a.employee_id, a.day): a
        for a in db.scalars(
            select(WfAssignment).where(WfAssignment.schedule_id == s.id, WfAssignment.employee_id.in_(keys))
        )
    }
    existing_hist = {
        (h.employee_id, h.day): h
        for h in db.scalars(
            select(WfHistoryDay).where(
                WfHistoryDay.employee_id.in_(keys),
                WfHistoryDay.day >= hist_first,
                WfHistoryDay.day < s.starts_on,
            )
        )
    }
    hist_count = 0
    for key, ch in final.items():
        historico = key[1] < s.starts_on
        hist_count += historico
        a: Any = (existing_hist if historico else existing).get(key)
        if ch.kind == "vazio":
            if a is not None:
                db.delete(a)
            continue
        if a is None:
            if historico:
                a = WfHistoryDay(
                    organization_id=s.organization_id,
                    store_id=s.store_id,
                    employee_id=key[0],
                    day=key[1],
                    kind=ch.kind,
                    updated_by=actor.id,
                )
            else:
                a = WfAssignment(
                    organization_id=s.organization_id,
                    schedule_id=s.id,
                    employee_id=key[0],
                    day=key[1],
                    kind=ch.kind,
                    updated_by=actor.id,
                )
            db.add(a)
        a.updated_by = actor.id
        era_folga_feriado = a.kind == "compensa"
        if ch.kind == "turno":
            sh = shifts[ch.shift_id]  # type: ignore[index]
            _fill(a, _template_cell(key[0], key[1], sh, ch.sector_id or people[key[0]].sector_id), sh.id)
        else:
            _fill(a, wc.Cell(key[0], key[1], ch.kind), None)
        if not historico:
            # Folga de feriado marcada pelo gerente já sai aprovada; a de outra pessoa espera por ele.
            # A que já estava aprovada continua; qualquer outro conteúdo não tem aprovação.
            if ch.kind != "compensa":
                a.approved_by = a.approved_at = None
            elif not (era_folga_feriado and a.approved_at is not None):
                gerente = actor.role in APROVAM_FOLGA_FERIADO
                a.approved_by = actor.id if gerente else None
                a.approved_at = datetime.now(UTC) if gerente else None
    base._audit(
        db,
        actor,
        "wf.schedule.cells_updated",
        "wf_schedule",
        s.id,
        cells=len(final) - hist_count,
        history_days=hist_count,
        version=data.version + 1,
    )
    db.commit()
    db.refresh(s)
    return s


def _replace(
    db: Session, s: WfSchedule, cells: list[wc.Cell], shifts: list[WfShiftTemplate], actor: User
) -> None:
    by_sig = {
        (t.code, t.start_minute, t.end_minute, t.break_minutes, t.break_start_minute): t.id for t in shifts
    }
    # A folga de feriado que continua no mesmo dia da mesma pessoa mantém a aprovação do gerente.
    aprovadas: dict[tuple[UUID, date], tuple[UUID | None, datetime | None]] = {}
    for a in db.scalars(select(WfAssignment).where(WfAssignment.schedule_id == s.id)):
        if a.kind == "compensa" and a.approved_at is not None:
            aprovadas[(a.employee_id, a.day)] = (a.approved_by, a.approved_at)
        db.delete(a)
    db.flush()
    for c in cells:
        a = WfAssignment(
            organization_id=s.organization_id,
            schedule_id=s.id,
            employee_id=c.employee_id,
            day=c.day,
            kind=c.kind,
            updated_by=actor.id,
        )
        sig = (c.shift_code, c.start, c.end, c.break_minutes, c.break_start)
        _fill(a, c, by_sig.get(sig))  # type: ignore[arg-type]
        if c.kind == "compensa" and (c.employee_id, c.day) in aprovadas:
            a.approved_by, a.approved_at = aprovadas[(c.employee_id, c.day)]
        db.add(a)


def generate(db: Session, actor: User, schedule_id: UUID, data: sc.GenerateIn) -> we.Result:
    """Gera a escala com o motor. Só grava se achar solução; antes guarda as células para Desfazer."""
    s = _schedule(db, actor, schedule_id)
    _editable(s)
    ctx = context(db, s)
    atuais = [_cell_of(a) for a in ctx.assignments]
    turnos = [
        we.Shift(t.id, t.code, t.start_minute, t.end_minute, t.break_minutes, t.break_start_minute)
        for t in ctx.shifts
        if t.is_active
    ]
    setores = {x.id for x in ctx.sectors if x.is_active}
    periodo = (s.starts_on, s.ends_on, s.week_start)
    ctx.rules_on(s.starts_on)
    status_antes = s.status
    # A transação de leitura termina antes de resolver: o motor pode levar vários segundos.
    db.rollback()
    res = we.generate(
        *periodo,
        list(ctx.people.values()),
        turnos,
        setores,
        ctx.demands,
        ctx.holidays,
        ctx.limits,
        ctx.rules_on,
        ctx.history,
        atuais if data.keep_filled else [],
        time_limit_s=data.time_limit_s,
    )
    s = _schedule(db, actor, schedule_id)
    if s.status != status_antes:
        raise ConflictError("A escala mudou de estado enquanto o motor trabalhava. Confira e gere de novo.")
    info = {
        "status": res.status,
        "message": res.message,
        "seconds": res.seconds,
        "uncovered_minutes": res.uncovered_minutes,
        "keep_filled": data.keep_filled,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    if not res.ok:
        base._audit(db, actor, "wf.schedule.generation_failed", "wf_schedule", s.id, status=res.status)
        db.commit()
        return res
    _lock(db, s, data.version, undo_cells=[cell_json(c) for c in atuais], generation=info)
    _replace(db, s, res.cells, ctx.shifts, actor)
    base._audit(
        db,
        actor,
        "wf.schedule.generated",
        "wf_schedule",
        s.id,
        status=res.status,
        cells=len(res.cells),
        version=data.version + 1,
    )
    db.commit()
    return res


def undo_generation(db: Session, actor: User, schedule_id: UUID, data: sc.VersionIn) -> WfSchedule:
    s = _schedule(db, actor, schedule_id)
    _editable(s)
    if s.undo_cells is None:
        raise ConflictError("Não há geração para desfazer.")
    cells = [cell_from_json(d) for d in s.undo_cells]
    shifts = list(db.scalars(select(WfShiftTemplate).where(WfShiftTemplate.store_id == s.store_id)))
    _lock(db, s, data.version, undo_cells=None, generation=None)
    _replace(db, s, cells, shifts, actor)
    base._audit(db, actor, "wf.schedule.generation_undone", "wf_schedule", s.id, version=data.version + 1)
    db.commit()
    db.refresh(s)
    return s


def review_holiday_offs(db: Session, actor: User, schedule_id: UUID, data: sc.HolidayOffReview) -> WfSchedule:
    """O gerente aprova ou recusa folgas de feriado trabalhado da grade. Recusar deixa o dia em branco.

    Aprovar não muda a escala: vale também na publicada, sem nova revisão. Recusar (ou trocar o dia) muda a
    escala: na publicada, só por Corrigir.
    """
    if actor.role not in APROVAM_FOLGA_FERIADO:
        raise ConflictError("Só o gerente da loja ou o administrador aprova folga de feriado.")
    s = _schedule(db, actor, schedule_id)
    aprovar = {(x.employee_id, x.day) for x in data.approve}
    recusar = {(x.employee_id, x.day) for x in data.reject}
    if recusar and s.status not in EDITAVEIS:
        raise ConflictError(
            "Esta escala está publicada. Para recusar ou trocar o dia da folga, use Corrigir (nova revisão)."
        )
    if aprovar & recusar:
        raise _violation("A mesma folga não pode ser aprovada e recusada ao mesmo tempo.")
    if not aprovar and not recusar:
        raise _violation("Escolha ao menos uma folga de feriado para aprovar ou recusar.")
    celulas = {
        (a.employee_id, a.day): a
        for a in db.scalars(
            select(WfAssignment).where(WfAssignment.schedule_id == s.id, WfAssignment.kind == "compensa")
        )
    }
    faltam = (aprovar | recusar) - set(celulas)
    if faltam:
        _, dia = min(faltam, key=lambda k: k[1])
        raise _violation(f"{dia:%d/%m}: não há folga de feriado nesta célula. Recarregue a grade e confira.")
    _lock(db, s, data.version)
    agora = datetime.now(UTC)
    for key in aprovar:
        celulas[key].approved_by, celulas[key].approved_at = actor.id, agora
    for key in recusar:
        db.delete(celulas[key])
    base._audit(
        db,
        actor,
        "wf.schedule.holiday_offs_reviewed",
        "wf_schedule",
        s.id,
        approved=len(aprovar),
        rejected=len(recusar),
        version=data.version + 1,
    )
    db.commit()
    db.refresh(s)
    return s
