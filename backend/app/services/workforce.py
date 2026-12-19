"""Módulo Escalas e Ponto, etapa 6.1: setores, pessoas, vínculos, turnos, feriados e regras.

- Tudo dentro da organização do ator; usuário restrito a uma loja só enxerga essa loja (outro caso = 404).
- Regra obrigatória violada bloqueia (422); alerta é devolvido junto, sem bloquear.
- Vínculo não é editado: mudança de regime ou carga = novo vínculo, que encerra o anterior na véspera.
- Regra não é editada: troca de valor = nova linha com vigência; a antiga pode ser encerrada.
- Auditoria sem dados pessoais: só ids, chaves e nomes de campos.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.organization import Store
from app.models.user import User
from app.models.workforce import (
    WfContract,
    WfEmployee,
    WfEmployeeSkill,
    WfHoliday,
    WfLeave,
    WfRule,
    WfSector,
    WfShiftTemplate,
)
from app.schemas import workforce as sc
from app.services import audit
from app.services import workforce_rules as wr
from app.services.locations import NotFoundError, get_accessible_store


class ConflictError(Exception):
    pass


class RuleViolation(Exception):
    """Regra obrigatória violada: a ação é bloqueada e a mensagem explica o motivo."""

    def __init__(self, problems: list[wr.Problem]):
        self.problems = problems
        super().__init__(" ".join(p.message for p in problems))


def store_today(store: Store) -> date:
    return datetime.now(UTC).astimezone(ZoneInfo(store.timezone)).date()


def _audit(
    db: Session, actor: User, action: str, entity_type: str, entity_id: object, **details: Any
) -> None:
    audit.record(
        db,
        action=action,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or None,
    )


# ---------- regras em vigor ----------


def _rule_rows(db: Session, org_id: UUID, store_id: UUID) -> list[wr.RuleRow]:
    rows = db.scalars(
        select(WfRule).where(
            WfRule.organization_id == org_id, or_(WfRule.store_id.is_(None), WfRule.store_id == store_id)
        )
    )
    return [
        wr.RuleRow(
            r.key,
            r.value,
            r.origin,
            r.reference,
            r.severity,
            r.store_id,
            r.valid_from,
            r.valid_to,
            "loja" if r.store_id else "organizacao",
            r.id,
            r.validated_at is not None,
        )
        for r in rows
    ]


def effective_rules(db: Session, user: User, store_id: UUID, on: date | None = None) -> dict[str, wr.RuleRow]:
    store = get_accessible_store(db, user, store_id)
    return wr.effective_rules(_rule_rows(db, user.organization_id, store.id), on or store_today(store))


def _values(rules: dict[str, wr.RuleRow]) -> dict[str, Any]:
    return {k: v.value for k, v in rules.items()}


# ---------- setores ----------


def _sector(db: Session, user: User, sector_id: UUID) -> WfSector:
    s = db.scalar(
        select(WfSector).where(WfSector.id == sector_id, WfSector.organization_id == user.organization_id)
    )
    if s is None or (user.store_id is not None and s.store_id != user.store_id):
        raise NotFoundError("Setor não encontrado.")
    return s


def list_sectors(db: Session, user: User, store_id: UUID) -> list[WfSector]:
    store = get_accessible_store(db, user, store_id)
    return list(db.scalars(select(WfSector).where(WfSector.store_id == store.id).order_by(WfSector.name)))


def create_sector(db: Session, actor: User, store_id: UUID, data: sc.SectorCreate) -> WfSector:
    store = get_accessible_store(db, actor, store_id)
    s = WfSector(organization_id=store.organization_id, store_id=store.id, name=data.name)
    db.add(s)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe setor com esse nome nesta loja.") from exc
    _audit(db, actor, "wf.sector.created", "wf_sector", s.id, store_id=str(store.id))
    db.commit()
    return s


def update_sector(db: Session, actor: User, sector_id: UUID, data: sc.SectorUpdate) -> WfSector:
    s = _sector(db, actor, sector_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if changes.get("is_active") is False:
        em_uso = db.scalar(
            select(WfEmployee.id).where(WfEmployee.sector_id == s.id, WfEmployee.is_active.is_(True))
        )
        if em_uso is not None:
            raise ConflictError(
                "Há pessoas ativas lotadas neste setor. Mude a lotação delas antes de desativar."
            )
    for k, v in changes.items():
        setattr(s, k, v)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe setor com esse nome nesta loja.") from exc
    _audit(db, actor, "wf.sector.updated", "wf_sector", s.id, fields=sorted(changes))
    db.commit()
    return s


# ---------- pessoas e vínculos ----------


def _employee(db: Session, user: User, employee_id: UUID) -> WfEmployee:
    e = db.scalar(
        select(WfEmployee).where(
            WfEmployee.id == employee_id, WfEmployee.organization_id == user.organization_id
        )
    )
    if e is None or (user.store_id is not None and e.store_id != user.store_id):
        raise NotFoundError("Pessoa não encontrada.")
    return e


def _store_sectors(
    db: Session, store_id: UUID, ids: set[UUID], active_only: bool = True
) -> dict[UUID, WfSector]:
    if not ids:
        return {}
    q = select(WfSector).where(WfSector.store_id == store_id, WfSector.id.in_(ids))
    found = {s.id: s for s in db.scalars(q)}
    if len(found) != len(ids) or (active_only and not all(s.is_active for s in found.values())):
        raise NotFoundError("Setor não encontrado nesta loja.")
    return found


def check_contract(data: sc.ContractData, rules: dict[str, Any]) -> list[wr.Problem]:
    """Confere o vínculo contra as regras em vigor. Devolve todos os problemas; os obrigatórios bloqueiam."""
    problems: list[wr.Problem] = []
    if data.weekly_minutes > rules["jornada_semanal_max_min"]:
        problems.append(
            wr.Problem(
                "jornada_semanal_max_min",
                wr.OBRIGATORIA,
                f"Carga semanal de {wr.hhmm(data.weekly_minutes)} passa do máximo de "
                f"{wr.hhmm(rules['jornada_semanal_max_min'])}.",
            )
        )
    dias = 5 if data.regime == "5x2" else 6
    diaria = data.weekly_minutes // dias
    if diaria > 360 and data.daily_break_minutes < rules["intervalo_acima_6h_min"]:
        problems.append(
            wr.Problem(
                "intervalo_acima_6h_min",
                wr.OBRIGATORIA,
                f"Jornada diária de {wr.hhmm(diaria)} exige intervalo de pelo menos "
                f"{rules['intervalo_acima_6h_min']} min.",
            )
        )
    elif 240 < diaria <= 360 and data.daily_break_minutes < rules["intervalo_4_a_6h_min"]:
        problems.append(
            wr.Problem(
                "intervalo_4_a_6h_min",
                wr.OBRIGATORIA,
                f"Jornada diária de {wr.hhmm(diaria)} exige intervalo de pelo menos "
                f"{rules['intervalo_4_a_6h_min']} min.",
            )
        )
    if data.daily_break_minutes > rules["intervalo_max_min"]:
        problems.append(
            wr.Problem(
                "intervalo_max_min", wr.OBRIGATORIA, f"Intervalo acima de {rules['intervalo_max_min']} min."
            )
        )
    if diaria > rules["jornada_diaria_normal_min"]:
        problems.append(
            wr.Problem(
                "jornada_diaria_normal_min",
                wr.ALERTA,
                f"No {data.regime}, a carga dá {wr.hhmm(diaria)} por dia, acima de "
                f"{wr.hhmm(rules['jornada_diaria_normal_min'])}: exige acordo de compensação "
                "de jornada por escrito (CLT art. 59, § 6º; Súmula 85 do TST).",
            )
        )
    return problems


def _raise_blocking(problems: list[wr.Problem]) -> list[wr.Problem]:
    blocking = [p for p in problems if p.severity == wr.OBRIGATORIA]
    if blocking:
        raise RuleViolation(blocking)
    return problems


def _set_skills(db: Session, emp: WfEmployee, sector_ids: list[UUID]) -> None:
    wanted = set(sector_ids) - {emp.sector_id}
    _store_sectors(db, emp.store_id, wanted)
    for sk in db.scalars(select(WfEmployeeSkill).where(WfEmployeeSkill.employee_id == emp.id)):
        if sk.sector_id not in wanted:
            db.delete(sk)
        else:
            wanted.discard(sk.sector_id)
    for sid in wanted:
        db.add(WfEmployeeSkill(organization_id=emp.organization_id, employee_id=emp.id, sector_id=sid))


def create_employee(
    db: Session, actor: User, store_id: UUID, data: sc.EmployeeCreate
) -> tuple[WfEmployee, bool, list[wr.Problem]]:
    store = get_accessible_store(db, actor, store_id)
    existing = db.scalar(
        select(WfEmployee).where(
            WfEmployee.organization_id == actor.organization_id,
            WfEmployee.client_request_id == data.client_request_id,
        )
    )
    if existing is not None:
        if existing.store_id != store.id or existing.full_name != data.full_name:
            raise ConflictError("client_request_id já usado com dados diferentes.")
        return existing, False, []
    _store_sectors(db, store.id, {data.sector_id})
    problems = _raise_blocking(
        check_contract(data.contract, _values(effective_rules(db, actor, store.id, data.contract.starts_on)))
    )
    emp = WfEmployee(
        organization_id=store.organization_id,
        store_id=store.id,
        full_name=data.full_name,
        job_title=data.job_title,
        sector_id=data.sector_id,
        payroll_code=data.payroll_code or None,
        client_request_id=data.client_request_id,
        created_by=actor.id,
    )
    db.add(emp)
    db.flush()
    _set_skills(db, emp, data.skill_sector_ids)
    c = data.contract
    db.add(
        WfContract(
            organization_id=emp.organization_id,
            employee_id=emp.id,
            starts_on=c.starts_on,
            regime=c.regime,
            weekly_minutes=c.weekly_minutes,
            daily_break_minutes=c.daily_break_minutes,
            note=c.note,
            created_by=actor.id,
        )
    )
    _audit(db, actor, "wf.employee.created", "wf_employee", emp.id, store_id=str(store.id))
    db.commit()
    return emp, True, problems


def update_employee(db: Session, actor: User, employee_id: UUID, data: sc.EmployeeUpdate) -> WfEmployee:
    emp = _employee(db, actor, employee_id)
    changes = data.model_dump(exclude_unset=True)
    skills = changes.pop("skill_sector_ids", None)
    if "payroll_code" in changes:
        changes["payroll_code"] = changes["payroll_code"] or None
    anulaveis = {"payroll_code", "fixed_shift_id", "fixed_day_off", "fixed_day_off_2"}
    changes = {k: v for k, v in changes.items() if v is not None or k in anulaveis}
    if changes.get("fixed_shift_id") is not None:
        turno = db.get(WfShiftTemplate, changes["fixed_shift_id"])
        if turno is None or turno.store_id != emp.store_id or not turno.is_active:
            raise ConflictError("Escolha um turno ativo desta loja para o turno fixo.")
    if "sector_id" in changes:
        _store_sectors(db, emp.store_id, {changes["sector_id"]})
    for k, v in changes.items():
        setattr(emp, k, v)
    if skills is not None or "sector_id" in changes:
        current = [
            s.sector_id
            for s in db.scalars(select(WfEmployeeSkill).where(WfEmployeeSkill.employee_id == emp.id))
        ]
        _set_skills(db, emp, skills if skills is not None else current)
    _audit(
        db,
        actor,
        "wf.employee.updated",
        "wf_employee",
        emp.id,
        fields=sorted(list(changes) + (["skill_sector_ids"] if skills is not None else [])),
    )
    db.commit()
    return emp


def contracts_of(db: Session, employee_id: UUID) -> list[WfContract]:
    return list(
        db.scalars(
            select(WfContract)
            .where(WfContract.employee_id == employee_id)
            .order_by(WfContract.starts_on.desc())
        )
    )


def current_contract(contracts: list[WfContract], on: date) -> WfContract | None:
    for c in contracts:
        if c.starts_on <= on and (c.ends_on is None or c.ends_on >= on):
            return c
    return None


def add_contract(
    db: Session, actor: User, employee_id: UUID, data: sc.ContractData
) -> tuple[WfEmployee, list[wr.Problem]]:
    """Novo vínculo (ex.: 6x1 → 5x2). Encerra o vínculo aberto na véspera; nunca sobrepõe vigências.

    Mesma data de início de um vínculo aberto que ainda não começou = correção de cadastro: o vínculo é
    corrigido no lugar (auditado com os valores antigos), pois nenhuma jornada dependeu dele ainda.
    """
    emp = _employee(db, actor, employee_id)
    problems = _raise_blocking(
        check_contract(data, _values(effective_rules(db, actor, emp.store_id, data.starts_on)))
    )
    contracts = contracts_of(db, emp.id)
    latest = contracts[0] if contracts else None
    loja = db.get(Store, emp.store_id)
    if (
        latest is not None and latest.ends_on is None and data.starts_on == latest.starts_on
        and loja is not None and latest.starts_on > store_today(loja)
    ):
        antes = {"regime": latest.regime, "weekly_minutes": latest.weekly_minutes,
                 "daily_break_minutes": latest.daily_break_minutes}
        latest.regime = data.regime
        latest.weekly_minutes = data.weekly_minutes
        latest.daily_break_minutes = data.daily_break_minutes
        latest.note = data.note
        _audit(db, actor, "wf.contract.corrected", "wf_employee", emp.id,
               starts_on=data.starts_on.isoformat(), before=antes, regime=data.regime,
               weekly_minutes=data.weekly_minutes)
        db.commit()
        return emp, problems
    if latest is not None:
        if data.starts_on <= latest.starts_on:
            raise ConflictError(
                "O novo vínculo precisa começar depois do início do vínculo atual "
                f"({latest.starts_on:%d/%m/%Y})."
            )
        if latest.ends_on is None:
            latest.ends_on = data.starts_on - timedelta(days=1)
        elif data.starts_on <= latest.ends_on:
            raise ConflictError(f"O vínculo anterior vai até {latest.ends_on:%d/%m/%Y}.")
    db.add(
        WfContract(
            organization_id=emp.organization_id,
            employee_id=emp.id,
            starts_on=data.starts_on,
            regime=data.regime,
            weekly_minutes=data.weekly_minutes,
            daily_break_minutes=data.daily_break_minutes,
            note=data.note,
            created_by=actor.id,
        )
    )
    emp.is_active = True
    _audit(
        db,
        actor,
        "wf.contract.created",
        "wf_employee",
        emp.id,
        regime=data.regime,
        starts_on=data.starts_on.isoformat(),
    )
    db.commit()
    return emp, problems


def terminate(db: Session, actor: User, employee_id: UUID, data: sc.Terminate) -> WfEmployee:
    """Desligamento: encerra o vínculo em vigor. A pessoa não é apagada e mantém o histórico."""
    emp = _employee(db, actor, employee_id)
    contracts = contracts_of(db, emp.id)
    latest = contracts[0] if contracts else None
    if latest is None or latest.ends_on is not None:
        raise ConflictError("Não há vínculo em aberto para encerrar.")
    if data.ends_on < latest.starts_on:
        raise ConflictError("A data de saída é anterior ao início do vínculo.")
    latest.ends_on = data.ends_on
    emp.is_active = False
    _audit(db, actor, "wf.employee.terminated", "wf_employee", emp.id, ends_on=data.ends_on.isoformat())
    db.commit()
    return emp


def list_employees(db: Session, user: User, store_id: UUID, include_inactive: bool) -> list[WfEmployee]:
    store = get_accessible_store(db, user, store_id)
    q = select(WfEmployee).where(WfEmployee.store_id == store.id)
    if not include_inactive:
        q = q.where(WfEmployee.is_active.is_(True))
    return list(db.scalars(q.order_by(WfEmployee.full_name)))


def get_employee(db: Session, user: User, employee_id: UUID) -> WfEmployee:
    return _employee(db, user, employee_id)


def employee_view(
    db: Session, emp: WfEmployee, with_history: bool = False, warnings: list[wr.Problem] | None = None
) -> sc.EmployeeOut:
    store = db.get(Store, emp.store_id)
    sectors = {s.id: s for s in db.scalars(select(WfSector).where(WfSector.store_id == emp.store_id))}
    skills = [
        sectors[s.sector_id]
        for s in db.scalars(select(WfEmployeeSkill).where(WfEmployeeSkill.employee_id == emp.id))
        if s.sector_id in sectors
    ]
    contracts = contracts_of(db, emp.id)
    cur = current_contract(contracts, store_today(store))
    fixo = db.get(WfShiftTemplate, emp.fixed_shift_id) if emp.fixed_shift_id else None
    login = db.get(User, emp.user_id) if emp.user_id else None
    return sc.EmployeeOut(
        id=emp.id,
        store_id=emp.store_id,
        full_name=emp.full_name,
        job_title=emp.job_title,
        sector_id=emp.sector_id,
        sector_name=sectors[emp.sector_id].name,
        skills=[sc.SkillOut(id=s.id, name=s.name) for s in sorted(skills, key=lambda s: s.name)],
        payroll_code=emp.payroll_code,
        is_active=emp.is_active,
        current_contract=sc.ContractOut.model_validate(cur) if cur else None,
        user_id=emp.user_id,
        fixed_shift_id=emp.fixed_shift_id,
        fixed_shift_code=fixo.code if fixo else None,
        fixed_day_off=emp.fixed_day_off,
        fixed_day_off_2=emp.fixed_day_off_2,
        access=sc.EmployeeAccess(user_id=login.id, username=login.username, email=login.email,
                                 role=login.role.value, is_active=login.is_active) if login else None,
        contracts=[sc.ContractOut.model_validate(c) for c in contracts] if with_history else [],
        warnings=[sc.Problem(rule=p.rule, severity=p.severity, message=p.message) for p in (warnings or [])],
    )


# ---------- turnos ----------


def _shift(db: Session, user: User, shift_id: UUID) -> WfShiftTemplate:
    s = db.scalar(
        select(WfShiftTemplate).where(
            WfShiftTemplate.id == shift_id, WfShiftTemplate.organization_id == user.organization_id
        )
    )
    if s is None or (user.store_id is not None and s.store_id != user.store_id):
        raise NotFoundError("Turno não encontrado.")
    return s


def check_shift(
    db: Session, user: User, store_id: UUID, start: int, end: int, brk: int, brk_start: int | None
) -> wr.ShiftCheck:
    rules = _values(effective_rules(db, user, store_id))
    try:
        return wr.check_shift(start, end, brk, rules, brk_start)
    except wr.RuleValueError as exc:
        raise RuleViolation([wr.Problem("turno", wr.OBRIGATORIA, str(exc))]) from exc


def shift_view(db: Session, user: User, s: WfShiftTemplate) -> sc.ShiftOut:
    chk = check_shift(
        db, user, s.store_id, s.start_minute, s.end_minute, s.break_minutes, s.break_start_minute
    )
    return sc.ShiftOut(
        id=s.id,
        store_id=s.store_id,
        code=s.code,
        name=s.name,
        start_minute=s.start_minute,
        end_minute=s.end_minute,
        break_minutes=s.break_minutes,
        break_start_minute=s.break_start_minute,
        is_active=s.is_active,
        worked_minutes=chk.worked_minutes,
        crosses_midnight=chk.crosses_midnight,
        problems=[sc.Problem(rule=p.rule, severity=p.severity, message=p.message) for p in chk.problems],
    )


def list_shifts(db: Session, user: User, store_id: UUID) -> list[WfShiftTemplate]:
    store = get_accessible_store(db, user, store_id)
    return list(
        db.scalars(
            select(WfShiftTemplate)
            .where(WfShiftTemplate.store_id == store.id)
            .order_by(WfShiftTemplate.start_minute, WfShiftTemplate.code)
        )
    )


def create_shift(db: Session, actor: User, store_id: UUID, data: sc.ShiftData) -> WfShiftTemplate:
    store = get_accessible_store(db, actor, store_id)
    chk = check_shift(
        db, actor, store.id, data.start_minute, data.end_minute, data.break_minutes, data.break_start_minute
    )
    if chk.blocking:
        raise RuleViolation(chk.blocking)
    s = WfShiftTemplate(
        organization_id=store.organization_id,
        store_id=store.id,
        code=data.code.upper(),
        name=data.name,
        start_minute=data.start_minute,
        end_minute=data.end_minute,
        break_minutes=data.break_minutes,
        break_start_minute=data.break_start_minute,
    )
    db.add(s)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe turno com esse código nesta loja.") from exc
    _audit(db, actor, "wf.shift.created", "wf_shift", s.id, store_id=str(store.id), code=s.code)
    db.commit()
    return s


def update_shift(db: Session, actor: User, shift_id: UUID, data: sc.ShiftUpdate) -> WfShiftTemplate:
    s = _shift(db, actor, shift_id)
    changes = data.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if v is not None or k == "break_start_minute"}
    novo = {
        k: changes.get(k, getattr(s, k))
        for k in ("start_minute", "end_minute", "break_minutes", "break_start_minute")
    }
    if any(k in changes for k in novo):
        chk = check_shift(
            db,
            actor,
            s.store_id,
            novo["start_minute"],
            novo["end_minute"],
            novo["break_minutes"],
            novo["break_start_minute"],
        )
        if chk.blocking:
            raise RuleViolation(chk.blocking)
    for k, v in changes.items():
        setattr(s, k, v)
    _audit(db, actor, "wf.shift.updated", "wf_shift", s.id, fields=sorted(changes))
    db.commit()
    return s


# ---------- feriados ----------


_DEFAULT_RULES = {r for r, _n, _s in wr.DEFAULT_HOLIDAY_RULES}
_SUGGESTED = {r: (n, sc_) for r, n, sc_ in wr.SUGGESTED_HOLIDAY_RULES}


def _holiday_out(h: WfHoliday) -> sc.HolidayOut:
    return sc.HolidayOut(
        id=h.id, store_id=h.store_id, day=h.day, name=h.name, scope=h.scope, rule=h.rule,
        is_active=h.is_active, automatic=False, by_law=h.rule in _DEFAULT_RULES,
    )


def _desired_rules(db: Session, store_id: UUID) -> dict[str, tuple[str, str]]:
    """Regras que geram feriado todo ano: as da lei e as que a loja pediu para repetir."""
    regras = {r: (n, s_) for r, n, s_ in wr.DEFAULT_HOLIDAY_RULES}
    for h in db.scalars(
        select(WfHoliday)
        .where(WfHoliday.store_id == store_id, WfHoliday.rule.is_not(None))
        .order_by(WfHoliday.day)
    ):
        regras.setdefault(h.rule, (h.name, h.scope))
    return regras


def effective_holidays(db: Session, store_id: UUID, ini: date, fim: date) -> list[sc.HolidayOut]:
    """Feriados do período, gravados ou gerados pelas regras, sem gravar nada.

    Gerado só entra se não houver feriado gravado no mesmo dia (gravado e inativo = dispensado pela loja).
    Nacional é lei: só um feriado gravado *ativo* no mesmo dia o substitui; nada o desliga.
    """
    gravados = list(
        db.scalars(
            select(WfHoliday)
            .where(WfHoliday.store_id == store_id, WfHoliday.day >= ini, WfHoliday.day <= fim)
            .order_by(WfHoliday.day)
        )
    )
    dias = {h.day for h in gravados}
    dias_ativos = {h.day for h in gravados if h.is_active}
    saida = [_holiday_out(h) for h in gravados]
    for ano in range(ini.year, fim.year + 1):
        for regra, (nome, abrangencia) in _desired_rules(db, store_id).items():
            dia = wr.holiday_rule_day(regra, ano)
            lei = regra in _DEFAULT_RULES
            if dia is None or not (ini <= dia <= fim) or dia in (dias_ativos if lei else dias):
                continue
            dias.add(dia)
            saida.append(
                sc.HolidayOut(
                    id=None, store_id=store_id, day=dia, name=nome, scope=abrangencia, rule=regra,
                    is_active=True, automatic=True, by_law=lei,
                )
            )
    return sorted(saida, key=lambda h: h.day)


def active_holiday_names(db: Session, store_id: UUID, ini: date, fim: date) -> dict[date, str]:
    """Feriados que valem para a escala e o ponto (os dispensados ficam de fora)."""
    return {h.day: h.name for h in effective_holidays(db, store_id, ini, fim) if h.is_active}


def list_holidays(db: Session, user: User, store_id: UUID, year: int | None) -> list[sc.HolidayOut]:
    store = get_accessible_store(db, user, store_id)
    if year is None:
        return [_holiday_out(h) for h in db.scalars(
            select(WfHoliday).where(WfHoliday.store_id == store.id).order_by(WfHoliday.day))]
    return effective_holidays(db, store.id, date(year, 1, 1), date(year, 12, 31))


def load_national(db: Session, actor: User, store_id: UUID, year: int) -> list[sc.HolidayOut]:
    """Antigo botão "Carregar nacionais": agora entram sozinhos; mantido para clientes antigos."""
    return list_holidays(db, actor, store_id, year)


def holiday_suggestions(db: Session, user: User, store_id: UUID, year: int) -> list[sc.HolidaySuggestion]:
    store = get_accessible_store(db, user, store_id)
    ja = _desired_rules(db, store.id)
    saida = []
    for regra, (nome, abrangencia) in _SUGGESTED.items():
        dia = wr.holiday_rule_day(regra, year)
        if regra not in ja and dia is not None:
            saida.append(sc.HolidaySuggestion(rule=regra, name=nome, scope=abrangencia, day=dia))
    return sorted(saida, key=lambda x: x.day)


def _gravar_feriado(db: Session, store: Store, dia: date, nome: str, abrangencia: str, regra: str | None,
                    ativo: bool = True) -> WfHoliday:
    h = WfHoliday(organization_id=store.organization_id, store_id=store.id, day=dia, name=nome,
                  scope=abrangencia, rule=regra, is_active=ativo)
    db.add(h)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe feriado nesta data.") from exc
    return h


def create_holiday(db: Session, actor: User, store_id: UUID, data: sc.HolidayCreate) -> sc.HolidayOut:
    store = get_accessible_store(db, actor, store_id)
    regra = wr.fixed_rule(data.day) if data.repeat else None
    h = _gravar_feriado(db, store, data.day, data.name, data.scope, regra)
    _audit(db, actor, "wf.holiday.created", "wf_holiday", h.id, day=data.day.isoformat(), rule=regra)
    db.commit()
    return _holiday_out(h)


def add_suggested_holiday(db: Session, actor: User, store_id: UUID, rule: str, year: int) -> sc.HolidayOut:
    """Aceita uma sugestão: grava no ano mostrado; nos outros anos, a regra gera sozinha."""
    store = get_accessible_store(db, actor, store_id)
    if rule not in _SUGGESTED:
        raise ConflictError("Sugestão desconhecida.")
    nome, abrangencia = _SUGGESTED[rule]
    dia = wr.holiday_rule_day(rule, year)
    assert dia is not None
    h = _gravar_feriado(db, store, dia, nome, abrangencia, rule)
    _audit(db, actor, "wf.holiday.created", "wf_holiday", h.id, day=dia.isoformat(), rule=rule)
    db.commit()
    return _holiday_out(h)


def dismiss_holiday(db: Session, actor: User, store_id: UUID, data: sc.HolidayDismiss) -> sc.HolidayOut:
    """Dispensa só neste ano um feriado que a loja escolheu repetir. Nacional é lei: não se dispensa."""
    store = get_accessible_store(db, actor, store_id)
    if data.rule in _DEFAULT_RULES:
        raise ConflictError("Feriado nacional é lei e vale todo ano: não dá para dispensar.")
    regras = _desired_rules(db, store.id)
    if data.rule not in regras:
        raise NotFoundError("Feriado não encontrado.")
    nome, abrangencia = regras[data.rule]
    dia = wr.holiday_rule_day(data.rule, data.year)
    assert dia is not None
    h = db.scalar(select(WfHoliday).where(WfHoliday.store_id == store.id, WfHoliday.day == dia,
                                          WfHoliday.rule == data.rule))
    if h is not None:
        h.is_active = False
    else:
        h = _gravar_feriado(db, store, dia, nome, abrangencia, data.rule, ativo=False)
    _audit(db, actor, "wf.holiday.dismissed", "wf_holiday", h.id, day=dia.isoformat(), rule=data.rule)
    db.commit()
    return _holiday_out(h)


def _feriado_da_org(db: Session, actor: User, holiday_id: UUID) -> WfHoliday:
    h = db.scalar(
        select(WfHoliday).where(
            WfHoliday.id == holiday_id, WfHoliday.organization_id == actor.organization_id
        )
    )
    if h is None or (actor.store_id is not None and h.store_id != actor.store_id):
        raise NotFoundError("Feriado não encontrado.")
    return h


def set_holiday_active(db: Session, actor: User, holiday_id: UUID, active: bool) -> sc.HolidayOut:
    h = _feriado_da_org(db, actor, holiday_id)
    h.is_active = active
    _audit(db, actor, "wf.holiday.updated", "wf_holiday", h.id, day=h.day.isoformat(), is_active=active)
    db.commit()
    return _holiday_out(h)


def stop_repeating(db: Session, actor: User, holiday_id: UUID) -> None:
    """Para de repetir um feriado da loja nos próximos anos. Os da lei não param: só se dispensa no ano."""
    h = _feriado_da_org(db, actor, holiday_id)
    if h.rule is None:
        return
    if h.rule in _DEFAULT_RULES:
        raise ConflictError("Feriado nacional repete todo ano por lei: dispense só no ano em que abrir.")
    regra = h.rule
    for x in db.scalars(select(WfHoliday).where(WfHoliday.store_id == h.store_id, WfHoliday.rule == regra)):
        x.rule = None
    _audit(db, actor, "wf.holiday.stop_repeat", "wf_holiday", h.id, rule=regra)
    db.commit()


def delete_holiday(db: Session, actor: User, holiday_id: UUID) -> None:
    """Feriado da loja que repete vira dispensado no ano (senão a regra o geraria de novo); avulso é apagado.

    Nacional gravado (pelo antigo botão) é apagado, e a regra o gera de novo: nacional não se desliga.
    """
    h = _feriado_da_org(db, actor, holiday_id)
    if h.rule is not None and h.rule not in _DEFAULT_RULES:
        h.is_active = False
        _audit(db, actor, "wf.holiday.dismissed", "wf_holiday", h.id, day=h.day.isoformat())
    else:
        _audit(db, actor, "wf.holiday.deleted", "wf_holiday", h.id, day=h.day.isoformat())
        db.delete(h)
    db.commit()


# ---------- regras ----------


def rule_out(row: wr.RuleRow) -> sc.RuleOut:
    rd = wr.BY_KEY[row.key]
    return sc.RuleOut(
        id=row.id,
        key=row.key,
        label=rd.label,
        kind=rd.kind,
        value=row.value,
        default=rd.default,
        origin=row.origin,
        reference=row.reference,
        severity=row.severity,
        store_id=row.store_id,
        valid_from=row.valid_from,
        valid_to=row.valid_to,
        source=row.source,
        validated=row.validated,
    )


def rule_history(db: Session, user: User, store_id: UUID) -> list[wr.RuleRow]:
    store = get_accessible_store(db, user, store_id)
    rows = _rule_rows(db, user.organization_id, store.id)
    return sorted(rows, key=lambda r: (r.key, r.valid_from or date.min), reverse=True)


def create_rule(db: Session, actor: User, data: sc.RuleCreate) -> WfRule:
    try:
        value = wr.check_value(data.key, data.value)
    except wr.RuleValueError as exc:
        raise ConflictError(str(exc)) from exc
    if data.store_id is not None:
        get_accessible_store(db, actor, data.store_id)
    elif actor.store_id is not None:
        raise NotFoundError("Loja não encontrada.")  # restrito a uma loja não muda regra da organização
    r = WfRule(
        organization_id=actor.organization_id,
        store_id=data.store_id,
        key=data.key,
        value=value,
        origin=data.origin,
        reference=data.reference,
        severity=wr.BY_KEY[data.key].severity,
        valid_from=data.valid_from,
        created_by=actor.id,
    )
    db.add(r)
    db.flush()
    _audit(
        db,
        actor,
        "wf.rule.created",
        "wf_rule",
        r.id,
        key=data.key,
        store_id=str(data.store_id) if data.store_id else None,
        valid_from=data.valid_from.isoformat(),
    )
    db.commit()
    return r


def _rule(db: Session, user: User, rule_id: UUID) -> WfRule:
    r = db.scalar(select(WfRule).where(WfRule.id == rule_id, WfRule.organization_id == user.organization_id))
    if r is None or (user.store_id is not None and r.store_id != user.store_id):
        raise NotFoundError("Regra não encontrada.")
    return r


def validate_rule(db: Session, actor: User, rule_id: UUID) -> WfRule:
    r = _rule(db, actor, rule_id)
    if r.validated_at is None:
        r.validated_by, r.validated_at = actor.id, datetime.now(UTC)
        _audit(db, actor, "wf.rule.validated", "wf_rule", r.id, key=r.key)
        db.commit()
    return r


def end_rule(db: Session, actor: User, rule_id: UUID, data: sc.RuleEnd) -> WfRule:
    r = _rule(db, actor, rule_id)
    if data.valid_to < r.valid_from:
        raise ConflictError("O fim da vigência é anterior ao início.")
    if r.valid_to is not None and data.valid_to > r.valid_to:
        raise ConflictError("A vigência já termina antes dessa data.")
    r.valid_to = data.valid_to
    _audit(db, actor, "wf.rule.ended", "wf_rule", r.id, key=r.key, valid_to=data.valid_to.isoformat())
    db.commit()
    return r


def row_of(r: WfRule) -> wr.RuleRow:
    return wr.RuleRow(
        r.key,
        r.value,
        r.origin,
        r.reference,
        r.severity,
        r.store_id,
        r.valid_from,
        r.valid_to,
        "loja" if r.store_id else "organizacao",
        r.id,
        r.validated_at is not None,
    )


# ---------- férias e afastamentos (consulta usada pela escala, pelo motor e pelo ponto) ----------

LEAVE_LABEL = {
    "ferias": "Férias",
    "ferias_adiantadas": "Férias adiantadas",
    "atestado": "Atestado médico",
    "licenca": "Licença",
    "outro": "Afastamento",
}


def leave_days(db: Session, store_id: UUID, ini: date, fim: date) -> dict[UUID, dict[date, str]]:
    """Dias de afastamento ativos (não cancelados) no intervalo, por pessoa: {pessoa: {dia: tipo}}."""
    out: dict[UUID, dict[date, str]] = {}
    for lv in db.scalars(
        select(WfLeave).where(
            WfLeave.store_id == store_id,
            WfLeave.cancelled_at.is_(None),
            WfLeave.starts_on <= fim,
            WfLeave.ends_on >= ini,
        )
    ):
        d = max(lv.starts_on, ini)
        while d <= min(lv.ends_on, fim):
            out.setdefault(lv.employee_id, {})[d] = lv.kind
            d += timedelta(days=1)
    return out
