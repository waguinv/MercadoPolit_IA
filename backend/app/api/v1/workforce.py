"""Rotas do módulo Escalas e Ponto (etapas 6.1 a 6.5).

Leitura: admin, gerente e auditor. Escrita: admin e gerente.
Regras trabalhistas: só o admin cria, valida ou encerra."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from app.api.deps import CurrentUser, DbSession, require_roles
from app.models.user import Role, User
from app.schemas import workforce as sc
from app.services import workforce as svc
from app.services import workforce_adjustments as adj
from app.services import workforce_attendance as att
from app.services import workforce_bank as bank
from app.services import workforce_leaves as lv
from app.services import workforce_publish as pub
from app.services import workforce_schedule as sched
from app.services import workforce_timesheet as ts
from app.services.locations import NotFoundError

router = APIRouter(tags=["workforce"])
Reader = Annotated[User, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.AUDITOR, Role.HR))]
Writer = Annotated[User, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.HR))]
# Regras, ligação de login à pessoa e reabertura do mês: administrador e Departamento Pessoal.
Admin = Annotated[User, Depends(require_roles(Role.ADMIN, Role.HR))]


def _run(fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return fn(*args)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except svc.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except svc.RuleViolation as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


# ---------- setores ----------


@router.get("/stores/{store_id}/workforce/sectors", response_model=list[sc.SectorOut])
def list_sectors(store_id: UUID, db: DbSession, user: Reader):
    return _run(svc.list_sectors, db, user, store_id)


@router.post("/stores/{store_id}/workforce/sectors", response_model=sc.SectorOut, status_code=201)
def create_sector(store_id: UUID, body: sc.SectorCreate, db: DbSession, actor: Writer):
    return _run(svc.create_sector, db, actor, store_id, body)


@router.patch("/workforce/sectors/{sector_id}", response_model=sc.SectorOut)
def update_sector(sector_id: UUID, body: sc.SectorUpdate, db: DbSession, actor: Writer):
    return _run(svc.update_sector, db, actor, sector_id, body)


# ---------- pessoas ----------


@router.get("/stores/{store_id}/workforce/employees", response_model=list[sc.EmployeeOut])
def list_employees(store_id: UUID, db: DbSession, user: Reader, include_inactive: bool = False):
    emps = _run(svc.list_employees, db, user, store_id, include_inactive)
    return [svc.employee_view(db, e, with_history=True) for e in emps]


@router.post("/stores/{store_id}/workforce/employees", response_model=sc.EmployeeOut)
def create_employee(
    store_id: UUID, body: sc.EmployeeCreate, response: Response, db: DbSession, actor: Writer
):
    emp, created, warnings = _run(svc.create_employee, db, actor, store_id, body)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return svc.employee_view(db, emp, with_history=True, warnings=warnings)


@router.get("/workforce/employees/{employee_id}", response_model=sc.EmployeeOut)
def get_employee(employee_id: UUID, db: DbSession, user: Reader):
    return svc.employee_view(db, _run(svc.get_employee, db, user, employee_id), with_history=True)


@router.patch("/workforce/employees/{employee_id}", response_model=sc.EmployeeOut)
def update_employee(employee_id: UUID, body: sc.EmployeeUpdate, db: DbSession, actor: Writer):
    return svc.employee_view(db, _run(svc.update_employee, db, actor, employee_id, body), with_history=True)


@router.post("/workforce/employees/{employee_id}/contracts", response_model=sc.EmployeeOut, status_code=201)
def add_contract(employee_id: UUID, body: sc.ContractData, db: DbSession, actor: Writer):
    emp, warnings = _run(svc.add_contract, db, actor, employee_id, body)
    return svc.employee_view(db, emp, with_history=True, warnings=warnings)


@router.post("/workforce/employees/{employee_id}/terminate", response_model=sc.EmployeeOut)
def terminate(employee_id: UUID, body: sc.Terminate, db: DbSession, actor: Writer):
    return svc.employee_view(db, _run(svc.terminate, db, actor, employee_id, body), with_history=True)


# ---------- férias e afastamentos ----------


@router.get("/workforce/employees/{employee_id}/leaves", response_model=sc.LeavesOut)
def list_leaves(employee_id: UUID, db: DbSession, user: Reader):
    return _run(lv.list_leaves, db, user, employee_id)


@router.post("/workforce/employees/{employee_id}/leaves", response_model=sc.LeavesOut)
def create_leave(employee_id: UUID, body: sc.LeaveCreate, response: Response, db: DbSession, actor: Writer):
    out, created = _run(lv.create_leave, db, actor, employee_id, body)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return out


@router.post("/workforce/leaves/{leave_id}/cancel", response_model=sc.LeavesOut)
def cancel_leave(leave_id: UUID, body: sc.LeaveCancel, db: DbSession, actor: Writer):
    return _run(lv.cancel_leave, db, actor, leave_id, body)


# ---------- turnos ----------


@router.get("/stores/{store_id}/workforce/holiday-bank", response_model=sc.HolidayBankOut)
def holiday_bank(store_id: UUID, db: DbSession, user: Reader):
    return _run(bank.holiday_bank_report, db, user, store_id)


@router.get("/stores/{store_id}/workforce/shifts", response_model=list[sc.ShiftOut])
def list_shifts(store_id: UUID, db: DbSession, user: Reader):
    return [svc.shift_view(db, user, s) for s in _run(svc.list_shifts, db, user, store_id)]


@router.post("/stores/{store_id}/workforce/shifts/check", response_model=sc.ShiftCheckOut)
def check_shift(store_id: UUID, body: sc.ShiftData, db: DbSession, user: Reader):
    """Confere um turno sem gravar, para a tela mostrar o resultado enquanto a pessoa digita."""
    chk = _run(
        svc.check_shift,
        db,
        user,
        store_id,
        body.start_minute,
        body.end_minute,
        body.break_minutes,
        body.break_start_minute,
    )
    return sc.ShiftCheckOut(
        span_minutes=chk.span_minutes,
        worked_minutes=chk.worked_minutes,
        crosses_midnight=chk.crosses_midnight,
        problems=[sc.Problem(rule=p.rule, severity=p.severity, message=p.message) for p in chk.problems],
    )


@router.post("/stores/{store_id}/workforce/shifts", response_model=sc.ShiftOut, status_code=201)
def create_shift(store_id: UUID, body: sc.ShiftData, db: DbSession, actor: Writer):
    return svc.shift_view(db, actor, _run(svc.create_shift, db, actor, store_id, body))


@router.patch("/workforce/shifts/{shift_id}", response_model=sc.ShiftOut)
def update_shift(shift_id: UUID, body: sc.ShiftUpdate, db: DbSession, actor: Writer):
    return svc.shift_view(db, actor, _run(svc.update_shift, db, actor, shift_id, body))


# ---------- feriados ----------


@router.get("/stores/{store_id}/workforce/holidays", response_model=list[sc.HolidayOut])
def list_holidays(
    store_id: UUID, db: DbSession, user: Reader, year: Annotated[int | None, Query(ge=2020, le=2100)] = None
):
    return _run(svc.list_holidays, db, user, store_id, year)


@router.post("/stores/{store_id}/workforce/holidays", response_model=sc.HolidayOut, status_code=201)
def create_holiday(store_id: UUID, body: sc.HolidayCreate, db: DbSession, actor: Writer):
    return _run(svc.create_holiday, db, actor, store_id, body)


@router.post("/stores/{store_id}/workforce/holidays/national", response_model=list[sc.HolidayOut])
def load_national(store_id: UUID, body: sc.NationalLoad, db: DbSession, actor: Writer):
    return _run(svc.load_national, db, actor, store_id, body.year)


@router.get("/stores/{store_id}/workforce/holidays/suggestions", response_model=list[sc.HolidaySuggestion])
def holiday_suggestions(
    store_id: UUID, db: DbSession, user: Reader, year: Annotated[int, Query(ge=2020, le=2100)]
):
    return _run(svc.holiday_suggestions, db, user, store_id, year)


@router.post(
    "/stores/{store_id}/workforce/holidays/suggestions", response_model=sc.HolidayOut, status_code=201
)
def add_suggested_holiday(
    store_id: UUID, body: sc.HolidaySuggestionAdd, db: DbSession, actor: Writer,
    year: Annotated[int, Query(ge=2020, le=2100)],
):
    return _run(svc.add_suggested_holiday, db, actor, store_id, body.rule, year)


@router.post("/stores/{store_id}/workforce/holidays/dismiss", response_model=sc.HolidayOut, status_code=201)
def dismiss_holiday(store_id: UUID, body: sc.HolidayDismiss, db: DbSession, actor: Writer):
    return _run(svc.dismiss_holiday, db, actor, store_id, body)


@router.post("/workforce/holidays/{holiday_id}/restore", response_model=sc.HolidayOut)
def restore_holiday(holiday_id: UUID, db: DbSession, actor: Writer):
    return _run(svc.set_holiday_active, db, actor, holiday_id, True)


@router.post("/workforce/holidays/{holiday_id}/stop-repeat", status_code=204)
def stop_repeating(holiday_id: UUID, db: DbSession, actor: Writer):
    _run(svc.stop_repeating, db, actor, holiday_id)


@router.delete("/workforce/holidays/{holiday_id}", status_code=204)
def delete_holiday(holiday_id: UUID, db: DbSession, actor: Writer):
    _run(svc.delete_holiday, db, actor, holiday_id)


# ---------- regras ----------


@router.get("/stores/{store_id}/workforce/rules", response_model=list[sc.RuleOut])
def effective_rules(store_id: UUID, db: DbSession, user: Reader, on: date | None = None):
    """Valor em vigor de cada regra na data (padrão: hoje na loja): loja > organização > CLT."""
    rules = _run(svc.effective_rules, db, user, store_id, on)
    return [svc.rule_out(r) for r in rules.values()]


@router.get("/stores/{store_id}/workforce/rules/history", response_model=list[sc.RuleOut])
def rule_history(store_id: UUID, db: DbSession, user: Reader):
    return [svc.rule_out(r) for r in _run(svc.rule_history, db, user, store_id)]


@router.post("/workforce/rules", response_model=sc.RuleOut, status_code=201)
def create_rule(body: sc.RuleCreate, db: DbSession, actor: Admin):
    return svc.rule_out(svc.row_of(_run(svc.create_rule, db, actor, body)))


@router.post("/workforce/rules/{rule_id}/validate", response_model=sc.RuleOut)
def validate_rule(rule_id: UUID, db: DbSession, actor: Admin):
    return svc.rule_out(svc.row_of(_run(svc.validate_rule, db, actor, rule_id)))


@router.post("/workforce/rules/{rule_id}/end", response_model=sc.RuleOut)
def end_rule(rule_id: UUID, body: sc.RuleEnd, db: DbSession, actor: Admin):
    return svc.rule_out(svc.row_of(_run(svc.end_rule, db, actor, rule_id, body)))


# ---------- etapa 6.2: cobertura mínima, horário máximo em datas e grade ----------


@router.get("/stores/{store_id}/workforce/demands", response_model=list[sc.DemandOut])
def list_demands(store_id: UUID, db: DbSession, user: Reader):
    return _run(sched.list_demands, db, user, store_id)


@router.post("/stores/{store_id}/workforce/demands", response_model=sc.DemandOut, status_code=201)
def create_demand(store_id: UUID, body: sc.DemandData, db: DbSession, actor: Writer):
    return _run(sched.create_demand, db, actor, store_id, body)


@router.patch("/workforce/demands/{demand_id}", response_model=sc.DemandOut)
def update_demand(demand_id: UUID, body: sc.DemandUpdate, db: DbSession, actor: Writer):
    return _run(sched.update_demand, db, actor, demand_id, body)


@router.delete("/workforce/demands/{demand_id}", status_code=204)
def delete_demand(demand_id: UUID, db: DbSession, actor: Writer):
    _run(sched.delete_demand, db, actor, demand_id)


@router.get("/stores/{store_id}/workforce/day-limits", response_model=list[sc.DayLimitOut])
def list_day_limits(store_id: UUID, db: DbSession, user: Reader):
    return _run(sched.list_day_limits, db, user, store_id)


@router.post("/stores/{store_id}/workforce/day-limits", response_model=sc.DayLimitOut, status_code=201)
def create_day_limit(store_id: UUID, body: sc.DayLimitCreate, db: DbSession, actor: Writer):
    return _run(sched.create_day_limit, db, actor, store_id, body)


@router.delete("/workforce/day-limits/{limit_id}", status_code=204)
def delete_day_limit(limit_id: UUID, db: DbSession, actor: Writer):
    _run(sched.delete_day_limit, db, actor, limit_id)


@router.get("/stores/{store_id}/workforce/schedules", response_model=list[sc.ScheduleOut])
def list_schedules(store_id: UUID, db: DbSession, user: Reader):
    return _run(sched.list_schedules, db, user, store_id)


@router.post("/stores/{store_id}/workforce/schedules", response_model=sc.ScheduleOut)
def create_schedule(
    store_id: UUID, body: sc.ScheduleCreate, response: Response, db: DbSession, actor: Writer
):
    s, created = _run(sched.create_schedule, db, actor, store_id, body)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return s


@router.get("/workforce/schedules/{schedule_id}", response_model=sc.GridOut)
def get_grid(schedule_id: UUID, db: DbSession, user: Reader):
    """Grade completa com o relatório do validador (conflitos, lacunas de cobertura e saldo por pessoa)."""
    return _run(sched.grid, db, user, schedule_id)


@router.put("/workforce/schedules/{schedule_id}/cells", response_model=sc.GridOut)
def update_cells(schedule_id: UUID, body: sc.CellsUpdate, db: DbSession, actor: Writer):
    _run(sched.update_cells, db, actor, schedule_id, body)
    return _run(sched.grid, db, actor, schedule_id)


# ---------- etapa 6.3: geração, publicação, mural e minha escala ----------


@router.post("/workforce/schedules/{schedule_id}/generate", response_model=sc.GenerateOut)
def generate(schedule_id: UUID, body: sc.GenerateIn, db: DbSession, actor: Writer):
    """Gera a escala com o motor (OR-Tools). Sem solução, nada muda e o motivo volta em `status`/`message`."""
    res = _run(sched.generate, db, actor, schedule_id, body)
    return sc.GenerateOut(
        status=res.status,
        message=res.message,
        seconds=res.seconds,
        uncovered_minutes=res.uncovered_minutes,
        grid=_run(sched.grid, db, actor, schedule_id),
    )


@router.post("/workforce/schedules/{schedule_id}/undo", response_model=sc.GridOut)
def undo_generation(schedule_id: UUID, body: sc.VersionIn, db: DbSession, actor: Writer):
    _run(sched.undo_generation, db, actor, schedule_id, body)
    return _run(sched.grid, db, actor, schedule_id)


@router.post("/workforce/schedules/{schedule_id}/publish", response_model=sc.RevisionOut)
def publish(schedule_id: UUID, body: sc.PublishIn, db: DbSession, actor: Writer):
    return _run(pub.publish, db, actor, schedule_id, body)


@router.post("/workforce/schedules/{schedule_id}/reopen", response_model=sc.GridOut)
def reopen(schedule_id: UUID, body: sc.VersionIn, db: DbSession, actor: Writer):
    _run(pub.reopen, db, actor, schedule_id, body)
    return _run(sched.grid, db, actor, schedule_id)


@router.post("/workforce/schedules/{schedule_id}/discard", response_model=sc.GridOut)
def discard(schedule_id: UUID, body: sc.VersionIn, db: DbSession, actor: Writer):
    _run(pub.discard, db, actor, schedule_id, body)
    return _run(sched.grid, db, actor, schedule_id)


@router.post("/workforce/schedules/{schedule_id}/holiday-offs/review", response_model=sc.GridOut)
def review_holiday_offs(schedule_id: UUID, body: sc.HolidayOffReview, db: DbSession, actor: Writer):
    _run(sched.review_holiday_offs, db, actor, schedule_id, body)
    return _run(sched.grid, db, actor, schedule_id)


@router.post("/workforce/schedules/{schedule_id}/delete-draft", status_code=204)
def delete_draft(schedule_id: UUID, body: sc.VersionIn, db: DbSession, actor: Writer):
    _run(pub.delete_draft, db, actor, schedule_id, body)


@router.get("/workforce/schedules/{schedule_id}/revisions", response_model=sc.RevisionsOut)
def revisions(schedule_id: UUID, db: DbSession, user: Reader):
    return _run(pub.revisions, db, user, schedule_id)


@router.get("/workforce/schedules/{schedule_id}/mural", response_model=sc.MuralOut)
def mural(
    schedule_id: UUID,
    db: DbSession,
    user: Reader,
    versao: Annotated[str | None, Query(max_length=10)] = None,
):
    """Mural para imprimir: última revisão publicada, uma revisão (`versao=2`) ou `versao=rascunho`."""
    return _run(pub.mural, db, user, schedule_id, versao)


@router.get("/workforce/me/schedule", response_model=sc.MyScheduleOut)
def my_schedule(db: DbSession, user: CurrentUser):
    """Escala publicada da própria pessoa (qualquer perfil, desde que ligado a uma pessoa da equipe)."""
    return pub.my_schedule(db, user)


@router.get("/workforce/linkable-users", response_model=list[sc.LinkableUser])
def linkable_users(db: DbSession, actor: Admin):
    """Logins que podem ser ligados a uma pessoa da equipe (administrador e DP)."""
    return pub.linkable_users(db, actor)


@router.put("/workforce/employees/{employee_id}/user", response_model=sc.EmployeeOut)
def link_user(employee_id: UUID, body: sc.EmployeeUserLink, db: DbSession, actor: Admin):
    emp = _run(pub.link_user, db, actor, employee_id, body)
    return svc.employee_view(db, emp, with_history=True)


@router.post("/workforce/employees/{employee_id}/access", response_model=sc.EmployeeOut,
             status_code=status.HTTP_201_CREATED)
def create_access(employee_id: UUID, body: sc.EmployeeAccessCreate, db: DbSession, actor: Writer):
    """Cria o acesso de funcionário (matrícula e senha) pela ficha da pessoa."""
    emp = _run(pub.create_access, db, actor, employee_id, body)
    return svc.employee_view(db, emp, with_history=True)


@router.patch("/workforce/employees/{employee_id}/access", response_model=sc.EmployeeOut)
def update_access(employee_id: UUID, body: sc.EmployeeAccessUpdate, db: DbSession, actor: Writer):
    emp = _run(pub.update_access, db, actor, employee_id, body)
    return svc.employee_view(db, emp, with_history=True)


# ---------- etapa 6.4: assiduidade ----------


@router.get("/workforce/me/punch-day", response_model=sc.MyPunchDay)
def my_punch_day(db: DbSession, user: CurrentUser):
    """Jornada de hoje da própria pessoa: turno previsto, marcações e a próxima marcação possível."""
    return att.my_day(db, user)


@router.post("/workforce/me/punches", response_model=sc.PunchOut, status_code=201)
def punch(body: sc.PunchIn, db: DbSession, user: CurrentUser):
    """Marca ponto com a hora do servidor. Repetir o mesmo `client_request_id` devolve a mesma marcação."""
    p = _run(att.punch, db, user, body)
    return att.punch_view(db, p)


@router.get("/stores/{store_id}/workforce/day", response_model=sc.DayOut)
def day_view(store_id: UUID, db: DbSession, user: Reader, day: date | None = None):
    """Tela Hoje: quem entra, quem está, entradas pendentes, ausências decididas e faixas em risco."""
    return _run(att.day_view, db, user, store_id, day)


@router.get("/stores/{store_id}/workforce/coverage-candidates", response_model=sc.CandidatesOut)
def coverage_candidates(
    store_id: UUID,
    db: DbSession,
    user: Reader,
    day: date,
    sector_id: UUID,
    start: Annotated[int, Query(ge=0, le=1439)],
    end: Annotated[int, Query(ge=1, le=1440)],
):
    return _run(att.candidates, db, user, store_id, day, sector_id, start, end)


@router.post("/stores/{store_id}/workforce/substitutions", response_model=sc.SubstitutionOut, status_code=201)
def substitute(store_id: UUID, body: sc.SubstitutionIn, db: DbSession, actor: Writer):
    sub = _run(att.substitute, db, actor, store_id, body)
    return att.substitution_view(db, actor, sub)


@router.get("/stores/{store_id}/workforce/occurrences", response_model=sc.OccurrencesOut)
def occurrences(store_id: UUID, db: DbSession, user: Reader, start: date, end: date):
    return _run(att.occurrences, db, user, store_id, start, end)


@router.post("/stores/{store_id}/workforce/occurrences", response_model=sc.OccurrenceOut, status_code=201)
def decide(store_id: UUID, body: sc.OccurrenceIn, db: DbSession, actor: Writer):
    """Decisão do gestor sobre a jornada (atraso, falta, correção). Não altera marcações nem a escala."""
    return att.occurrence_view(_run(att.decide, db, actor, store_id, body))


# ---------- etapa 6.5: espelho, fechamento do mês e indicadores ----------

MesQ = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Mês no formato AAAA-MM")]
MesP = Annotated[str, Path(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


# ---------- etapa 6.4d: pedidos de ajuste ----------

AjusteStatus = Annotated[
    str | None, Query(alias="status", pattern="^(pendente|aprovado|recusado|cancelado)$")
]


@router.get("/workforce/me/adjustments", response_model=list[sc.AdjustmentOut])
def my_adjustments(db: DbSession, user: CurrentUser):
    """Pedidos de ajuste da própria pessoa (qualquer perfil ligado a uma pessoa da equipe)."""
    return adj.mine(db, user)


@router.post("/workforce/me/adjustments", response_model=sc.AdjustmentOut, status_code=201)
def request_adjustment(body: sc.AdjustmentIn, db: DbSession, user: CurrentUser):
    return _run(adj.create, db, user, body)


@router.post("/workforce/me/adjustments/{request_id}/cancel", response_model=sc.AdjustmentOut)
def cancel_adjustment(request_id: UUID, db: DbSession, user: CurrentUser):
    return _run(adj.cancel, db, user, request_id)


@router.get("/workforce/adjustments", response_model=list[sc.AdjustmentOut])
def list_adjustments(db: DbSession, user: Reader, situacao: AjusteStatus = None):
    """Pedidos das lojas que a pessoa acessa (administrador, gerente, auditor e DP)."""
    return adj.for_managers(db, user, situacao)


@router.post("/workforce/adjustments/{request_id}/decide", response_model=sc.AdjustmentOut)
def decide_adjustment(request_id: UUID, body: sc.AdjustmentDecisionIn, db: DbSession, actor: Writer):
    return _run(adj.decide, db, actor, request_id, body)


@router.get("/workforce/me/timesheet", response_model=sc.TimesheetOut)
def my_timesheet(db: DbSession, user: CurrentUser, month: MesQ):
    """Espelho do mês da própria pessoa."""
    return _run(ts.my_timesheet, db, user, month)


@router.get("/stores/{store_id}/workforce/timesheet/{employee_id}", response_model=sc.TimesheetOut)
def timesheet(store_id: UUID, employee_id: UUID, db: DbSession, user: Reader, month: MesQ):
    return _run(ts.timesheet, db, user, store_id, employee_id, month)


@router.get("/stores/{store_id}/workforce/months/{month}", response_model=sc.MonthOut)
def month_view(store_id: UUID, month: MesP, db: DbSession, user: Reader):
    """Totais do mês por pessoa, o que impede o fechamento e o histórico de fechamentos."""
    return _run(ts.month_view, db, user, store_id, month)


@router.post("/stores/{store_id}/workforce/closings", response_model=sc.ClosingOut, status_code=201)
def close_month(store_id: UUID, body: sc.ClosingIn, db: DbSession, actor: Writer):
    """Fecha o mês do ponto: grava a fotografia dos totais. Só sem pendências e depois do fim do mês."""
    return ts.closing_view(_run(ts.close_month, db, actor, store_id, body))


@router.post("/stores/{store_id}/workforce/months/{month}/reopen", response_model=sc.ClosingOut)
def reopen_month(store_id: UUID, month: MesP, body: sc.ReopenIn, db: DbSession, actor: Admin):
    """Reabre o mês fechado (só admin, com motivo). A versão fechada fica guardada."""
    return ts.closing_view(_run(ts.reopen_month, db, actor, store_id, month, body))


@router.get("/stores/{store_id}/workforce/months/{month}/csv")
def closing_csv(store_id: UUID, month: MesP, db: DbSession, user: Reader):
    """Planilha de conferência (CSV ;) da versão fechada do mês."""
    texto, nome = _run(ts.closing_csv, db, user, store_id, month)
    return Response(
        content=texto.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.get("/stores/{store_id}/workforce/indicators", response_model=sc.IndicatorsOut)
def indicators(store_id: UUID, db: DbSession, user: Reader, start: date, end: date):
    return _run(ts.indicators, db, user, store_id, start, end)
