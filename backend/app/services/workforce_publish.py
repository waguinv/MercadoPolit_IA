"""Etapa 6.3: publicação da escala, revisões imutáveis, mural e "Minha escala".

- Publicar é de uma vez (tudo ou nada) e com a versão da grade: dois gestores na mesma versão
  não se sobrescrevem.
- Só publica sem conflito obrigatório (inclui o histórico que falta). Alertas e lacunas de cobertura pedem a
  decisão registrada; a partir da segunda revisão, o motivo da correção.
- Revisão publicada não muda: corrigir abre a grade de novo e a revisão anterior continua valendo
  até a próxima.
- Mural e "Minha escala" mostram só nome, turnos e folgas da última revisão publicada.
- Auditoria sem dados pessoais.
"""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.organization import Store
from app.models.user import Role, User
from app.models.workforce import WfAssignment, WfEmployee, WfSchedule, WfScheduleRevision, WfSector
from app.schemas import workforce as sc
from app.services import audit, automation, refresh_tokens
from app.services import workforce as base
from app.services import workforce_attendance as att
from app.services import workforce_check as wc
from app.services import workforce_schedule as ws
from app.services.locations import NotFoundError

ConflictError = base.ConflictError


def _label(c: wc.Cell | None) -> str:
    if c is None:
        return "sem definição"
    if c.kind == "folga":
        return "folga"
    if c.kind == "compensa":
        return "folga do feriado"
    return f"{c.shift_code} {wc.hm(c.start or 0)}–{wc.hm((c.start or 0) + c.span)}"


def _protege_meses_fechados(
    db: Session, s: WfSchedule, anterior: WfScheduleRevision | None, celulas: list[wc.Cell]
) -> None:
    """Mês do ponto fechado não muda: a nova revisão precisa repetir, nesses dias, a escala que valia."""
    meses = {d.replace(day=1) for d in wc.periodo(s.starts_on, s.ends_on)}
    fechados = {m for m in meses if att.mes_fechado(db, s.store_id, m) is not None}
    if not fechados:
        return

    def do_mes(lista: list[dict], m: date) -> list[dict]:
        return sorted(
            (c for c in lista if date.fromisoformat(c["day"]).replace(day=1) == m),
            key=lambda c: (c["day"], c["employee_id"]),
        )

    antigas = anterior.cells if anterior is not None else []
    novas = [ws.cell_json(c) for c in celulas]
    for m in sorted(fechados):
        if do_mes(antigas, m) != do_mes(novas, m):
            raise ConflictError(
                f"O ponto de {m:%m/%Y} está fechado: a escala desses dias não pode mudar. "
                "Reabra o fechamento do mês (com motivo) ou mude só os dias de meses abertos."
            )


def publish(db: Session, actor: User, schedule_id: UUID, data: sc.PublishIn) -> WfScheduleRevision:
    s = ws._schedule(db, actor, schedule_id)
    if s.status not in ws.EDITAVEIS:
        raise ConflictError("Esta escala já está publicada. Use Corrigir para abrir uma nova revisão.")
    if s.version != data.version:
        raise ConflictError(
            "Outra pessoa alterou esta escala agora há pouco. Confira a grade antes de publicar."
        )
    sobrepostas = db.scalar(
        select(WfSchedule).where(
            WfSchedule.store_id == s.store_id,
            WfSchedule.id != s.id,
            WfSchedule.status.in_(ws.PUBLICADAS),
            WfSchedule.starts_on <= s.ends_on,
            WfSchedule.ends_on >= s.starts_on,
        )
    )
    if sobrepostas is not None:
        raise ConflictError(
            f"Já existe escala publicada de {sobrepostas.starts_on:%d/%m/%Y} a "
            f"{sobrepostas.ends_on:%d/%m/%Y} que cobre parte destes dias. "
            "Corrija aquela escala ou ajuste o período."
        )
    ctx = ws.context(db, s)
    report = ctx.report()
    bloqueios = report.blocking
    if bloqueios:
        raise ws._violation(
            f"A escala tem {len(bloqueios)} conflito(s) que bloqueiam a publicação. "
            f"Primeiro: {bloqueios[0].message}"
        )
    alertas = [i for i in report.issues if i.severity != wc.OBRIGATORIA]
    if (alertas or report.gaps) and not data.alert_decision:
        raise ws._violation(
            f"Há {len(alertas)} alerta(s) e {len(report.gaps)} faixa(s) abaixo da cobertura mínima: "
            "registre a decisão (por que publicar assim) antes de publicar."
        )
    anterior = ws.latest_revision(db, s.id)
    if anterior is not None and not data.reason:
        raise ws._violation("Informe o motivo da correção: ele fica guardado com a nova revisão.")
    numero = anterior.number + 1 if anterior else 1
    celulas = [ws._cell_of(a) for a in sorted(ctx.assignments, key=lambda a: (a.day, str(a.employee_id)))]
    _protege_meses_fechados(db, s, anterior, celulas)
    descoberto = sum(g.minutes for g in report.gaps)
    ws._lock(db, s, data.version, status="publicada", undo_cells=None)
    rev = WfScheduleRevision(
        organization_id=s.organization_id,
        schedule_id=s.id,
        number=numero,
        published_at=datetime.now(UTC),
        published_by=actor.id,
        reason=data.reason.strip() if data.reason else None,
        alert_decision=data.alert_decision.strip() if data.alert_decision else None,
        alerts=len(alertas) + len(report.gaps),
        uncovered_minutes=descoberto,
        cells=[ws.cell_json(c) for c in celulas],
        params={
            "week_start": s.week_start,
            "rules": ctx.rules_on(s.starts_on),
            "holidays": {d.isoformat(): n for d, n in ctx.holidays.items()},
            "day_limits": {d.isoformat(): list(v) for d, v in ctx.limits.items()},
            "history_days": len(ctx.hist_days),
            "demands": len(ctx.demands),
        },
    )
    db.add(rev)
    try:
        db.flush()
    except IntegrityError as exc:  # outra publicação simultânea criou a mesma revisão
        db.rollback()
        raise ConflictError("Outra pessoa publicou esta escala agora há pouco. Confira a grade.") from exc
    base._audit(
        db,
        actor,
        "wf.schedule.published",
        "wf_schedule",
        s.id,
        revision=numero,
        cells=len(celulas),
        alerts=rev.alerts,
    )
    loja = db.get(Store, s.store_id)
    automation.emit(
        db,
        s.organization_id,
        "escala_publicada",
        s.store_id,
        {
            "loja": loja.name if loja else "",
            "inicio": s.starts_on.isoformat(),
            "fim": s.ends_on.isoformat(),
            "revisao": numero,
            "correcao": numero > 1,
            "pessoas": len({c.employee_id for c in celulas}),
            "caminho": f"/escalas/periodos/{s.id}/mural",
        },
    )
    db.commit()
    return rev


def reopen(db: Session, actor: User, schedule_id: UUID, data: sc.VersionIn) -> WfSchedule:
    """Abre a correção: a grade volta a ser editável; a última revisão continua valendo até publicar outra."""
    s = ws._schedule(db, actor, schedule_id)
    if s.status != "publicada":
        raise ConflictError("Só uma escala publicada pode ser corrigida.")
    ws._lock(db, s, data.version, status="em_correcao")
    base._audit(db, actor, "wf.schedule.reopened", "wf_schedule", s.id, version=data.version + 1)
    db.commit()
    db.refresh(s)
    return s


def discard(db: Session, actor: User, schedule_id: UUID, data: sc.VersionIn) -> WfSchedule:
    """Descarta a correção: a grade volta a ser a da última revisão publicada."""
    s = ws._schedule(db, actor, schedule_id)
    if s.status != "em_correcao":
        raise ConflictError("Não há correção em andamento nesta escala.")
    rev = ws.latest_revision(db, s.id)
    assert rev is not None
    shifts = ws.context(db, s).shifts
    ws._lock(db, s, data.version, status="publicada", undo_cells=None, generation=None)
    ws._replace(db, s, [ws.cell_from_json(d) for d in rev.cells], shifts, actor)
    base._audit(db, actor, "wf.schedule.correction_discarded", "wf_schedule", s.id, revision=rev.number)
    db.commit()
    db.refresh(s)
    return s


def delete_draft(db: Session, actor: User, schedule_id: UUID, data: sc.VersionIn) -> None:
    """Exclui um rascunho que nunca foi publicado. Escala publicada (ou em correção) nunca é apagada."""
    s = ws._schedule(db, actor, schedule_id)
    publicada = db.scalar(
        select(WfScheduleRevision.id).where(WfScheduleRevision.schedule_id == s.id).limit(1)
    )
    if s.status != "rascunho" or publicada is not None:
        raise ConflictError("Só dá para excluir uma escala em rascunho que nunca foi publicada.")
    ws._lock(db, s, data.version)
    db.execute(delete(WfAssignment).where(WfAssignment.schedule_id == s.id))
    db.execute(delete(WfSchedule).where(WfSchedule.id == s.id))
    base._audit(
        db,
        actor,
        "wf.schedule.draft_deleted",
        "wf_schedule",
        s.id,
        store_id=str(s.store_id),
        starts_on=s.starts_on.isoformat(),
        ends_on=s.ends_on.isoformat(),
    )
    db.commit()


def revisions(db: Session, user: User, schedule_id: UUID) -> sc.RevisionsOut:
    s = ws._schedule(db, user, schedule_id)
    revs = list(
        db.scalars(
            select(WfScheduleRevision)
            .where(WfScheduleRevision.schedule_id == s.id)
            .order_by(WfScheduleRevision.number.desc())
        )
    )
    changes: list[sc.ChangeOut] = []
    if revs:
        antes = {(c.employee_id, c.day): c for c in map(ws.cell_from_json, revs[0].cells)}
        ctx = ws.context(db, s)
        agora = {(a.employee_id, a.day): ws._cell_of(a) for a in ctx.assignments}
        for key in sorted(set(antes) | set(agora), key=lambda k: (k[1], str(k[0]))):
            a, b = _label(antes.get(key)), _label(agora.get(key))
            if a != b or (antes.get(key) and agora.get(key) and antes[key].sector_id != agora[key].sector_id):
                changes.append(sc.ChangeOut(employee_id=key[0], day=key[1], before=a, after=b))
    return sc.RevisionsOut(revisions=[sc.RevisionOut.model_validate(r) for r in revs], changes=changes)


def mural(db: Session, user: User, schedule_id: UUID, versao: str | None) -> sc.MuralOut:
    """Escala para imprimir ou afixar: só nome, turnos e folgas, por setor."""
    s = ws._schedule(db, user, schedule_id)
    ctx = ws.context(db, s)
    rev: WfScheduleRevision | None = None
    if versao == "rascunho":
        cells = [ws._cell_of(a) for a in ctx.assignments]
    else:
        q = select(WfScheduleRevision).where(WfScheduleRevision.schedule_id == s.id)
        if versao:
            if not versao.isdigit():
                raise NotFoundError("Revisão não encontrada.")
            q = q.where(WfScheduleRevision.number == int(versao))
        rev = db.scalar(q.order_by(WfScheduleRevision.number.desc()).limit(1))
        if versao and rev is None:
            raise NotFoundError("Revisão não encontrada.")
        cells = (
            [ws.cell_from_json(d) for d in rev.cells] if rev else [ws._cell_of(a) for a in ctx.assignments]
        )
    nome_setor = {x.id: x.name for x in ctx.sectors}
    por_pessoa: dict[UUID, dict[str, str]] = {}
    legenda: dict[str, sc.MuralShift] = {}
    for c in cells:
        rotulo = "FF" if c.kind == "compensa" else "FER" if c.day in ctx.holidays else "FG"
        if c.kind == "turno":
            emp_setor = ctx.people[c.employee_id].sector_id if c.employee_id in ctx.people else None
            rotulo = c.shift_code or "?"
            if c.sector_id and c.sector_id != emp_setor:
                rotulo += " " + nome_setor.get(c.sector_id, "")[:3]
            legenda.setdefault(
                c.shift_code or "?",
                sc.MuralShift(
                    code=c.shift_code or "?",
                    start_minute=c.start or 0,
                    end_minute=c.end or 0,
                    break_minutes=c.break_minutes,
                ),
            )
        por_pessoa.setdefault(c.employee_id, {})[c.day.isoformat()] = rotulo
    setores: list[sc.MuralSector] = []
    for setor in ctx.sectors:
        gente = sorted((e for e in ctx.emps if e.sector_id == setor.id), key=lambda e: e.full_name)
        if gente:
            setores.append(
                sc.MuralSector(
                    id=setor.id,
                    name=setor.name,
                    people=[sc.MuralPerson(name=e.full_name, cells=por_pessoa.get(e.id, {})) for e in gente],
                )
            )
    store = db.get(Store, s.store_id)
    return sc.MuralOut(
        store_name=store.name if store else "",
        starts_on=s.starts_on,
        ends_on=s.ends_on,
        draft=rev is None,
        revision=rev.number if rev else None,
        published_at=rev.published_at if rev else None,
        days=[ws._grid_day(ctx, d) for d in wc.periodo(s.starts_on, s.ends_on)],
        sectors=setores,
        legend=sorted(legenda.values(), key=lambda x: (x.start_minute, x.code)),
    )


def my_schedule(db: Session, user: User) -> sc.MyScheduleOut:
    """Escala publicada da pessoa ligada ao usuário: da semana passada às próximas 8 semanas."""
    emp = db.scalar(
        select(WfEmployee).where(
            WfEmployee.user_id == user.id, WfEmployee.organization_id == user.organization_id
        )
    )
    if emp is None:
        return sc.MyScheduleOut(linked=False)
    store = db.get(Store, emp.store_id)
    assert store is not None
    hoje = base.store_today(store)
    ini, fim = hoje - timedelta(days=7), hoje + timedelta(days=56)
    setores = {x.id: x.name for x in db.scalars(select(WfSector).where(WfSector.store_id == emp.store_id))}
    dias: dict[date, sc.MyDay] = {}
    escalas = db.scalars(
        select(WfSchedule).where(
            WfSchedule.store_id == emp.store_id,
            WfSchedule.status.in_(ws.PUBLICADAS),
            WfSchedule.starts_on <= fim,
            WfSchedule.ends_on >= ini,
        )
    )
    for s in escalas:
        rev = ws.latest_revision(db, s.id)
        if rev is None:
            continue
        for d in rev.cells:
            if d["employee_id"] != str(emp.id):
                continue
            c = ws.cell_from_json(d)
            if ini <= c.day <= fim:
                dias[c.day] = sc.MyDay(
                    day=c.day,
                    weekday=c.day.weekday(),
                    kind=c.kind,
                    shift_code=c.shift_code,
                    start_minute=c.start,
                    end_minute=c.end,
                    break_minutes=c.break_minutes if c.kind == "turno" else None,
                    sector_name=setores.get(c.sector_id) if c.sector_id else None,
                    revision=rev.number,
                )
    return sc.MyScheduleOut(
        linked=True,
        full_name=emp.full_name,
        store_name=store.name,
        today=hoje,
        days=[dias[d] for d in sorted(dias)],
    )


def _ligavel(actor: User, alvo: User | None) -> bool:
    """Login que o ator pode ligar a uma pessoa: mesma organização, ativo, não é da contabilidade e, para quem
    é restrito a uma loja, só logins dessa loja (o DP de uma loja não mexe em logins de outra)."""
    return (
        alvo is not None
        and alvo.organization_id == actor.organization_id
        and alvo.is_active
        and alvo.role != Role.ACCOUNTANT
        and (actor.store_id is None or alvo.store_id == actor.store_id)
    )


def linkable_users(db: Session, actor: User) -> list[sc.LinkableUser]:
    """Logins para ligar a uma pessoa da equipe (Configuração cria o login; aqui só se escolhe)."""
    users = db.scalars(
        select(User).where(User.organization_id == actor.organization_id).order_by(User.full_name))
    ligados = {
        e.user_id: e.full_name
        for e in db.scalars(select(WfEmployee).where(
            WfEmployee.organization_id == actor.organization_id, WfEmployee.user_id.is_not(None)))
    }
    return [
        sc.LinkableUser(id=u.id, full_name=u.full_name, email=u.email, username=u.username, role=u.role.value,
                        linked_employee=ligados.get(u.id))
        for u in users if _ligavel(actor, u)
    ]


def link_user(db: Session, actor: User, employee_id: UUID, data: sc.EmployeeUserLink) -> WfEmployee:
    """Liga (ou desliga) o usuário do app à pessoa da equipe, para ela ver a própria escala."""
    emp = ws._own(actor, db.get(WfEmployee, employee_id), "Pessoa")
    if data.user_id is not None:
        alvo = db.get(User, data.user_id)
        if not _ligavel(actor, alvo):
            raise NotFoundError("Usuário não encontrado.")
        outro = db.scalar(select(WfEmployee).where(WfEmployee.user_id == alvo.id, WfEmployee.id != emp.id))
        if outro is not None:
            raise ConflictError("Este usuário já está ligado a outra pessoa da equipe.")
    emp.user_id = data.user_id
    base._audit(db, actor, "wf.employee.user_linked", "wf_employee", emp.id, linked=data.user_id is not None)
    db.commit()
    return emp


def create_access(db: Session, actor: User, employee_id: UUID, data: sc.EmployeeAccessCreate) -> WfEmployee:
    """Cria o login de funcionário pela ficha: entra com a matrícula e só vê a própria escala e o próprio ponto.
    Sempre papel Funcionário, restrito à loja da pessoa; quem cria (gerente, DP ou admin) não escolhe o papel."""
    emp = ws._own(actor, db.get(WfEmployee, employee_id), "Pessoa")
    if not emp.is_active:
        raise ConflictError("Pessoa desligada não recebe acesso ao app.")
    if emp.user_id is not None:
        raise ConflictError("Esta pessoa já tem acesso ao app.")
    matricula = data.username.strip()
    if emp.payroll_code and emp.payroll_code.lower() != matricula.lower():
        raise ConflictError(f"A matrícula desta pessoa é {emp.payroll_code}. Use a mesma no acesso.")
    login = matricula.lower()
    if db.scalar(select(User.id).where(User.username == login)) is not None:
        raise ConflictError("Já existe um acesso com essa matrícula. Confira o código na folha.")
    user = User(organization_id=emp.organization_id, store_id=emp.store_id, email=None, username=login,
                full_name=emp.full_name, password_hash=hash_password(data.password), role=Role.EMPLOYEE)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("Já existe um acesso com essa matrícula. Confira o código na folha.") from exc
    if not emp.payroll_code:
        emp.payroll_code = matricula
    emp.user_id = user.id
    audit.record(db, action="user.created", organization_id=actor.organization_id, actor_user_id=actor.id,
                 entity_type="user", entity_id=user.id,
                 details={"role": Role.EMPLOYEE.value, "store_id": str(emp.store_id), "origem": "ficha"})
    base._audit(db, actor, "wf.employee.access_created", "wf_employee", emp.id)
    db.commit()
    return emp


def update_access(db: Session, actor: User, employee_id: UUID, data: sc.EmployeeAccessUpdate) -> WfEmployee:
    """Nova senha ou bloquear/liberar. Só para acesso de Funcionário: os demais mudam em Configuração."""
    emp = ws._own(actor, db.get(WfEmployee, employee_id), "Pessoa")
    user = db.get(User, emp.user_id) if emp.user_id else None
    if user is None or user.organization_id != actor.organization_id:
        raise NotFoundError("Esta pessoa não tem acesso ao app.")
    if user.role != Role.EMPLOYEE:
        raise ConflictError("Este acesso não é de funcionário. Altere em Configuração, Usuários.")
    fields = []
    if data.password is not None:
        user.password_hash = hash_password(data.password)
        fields.append("password_reset")
    if data.is_active is not None and data.is_active != user.is_active:
        user.is_active = data.is_active
        fields.append("is_active")
    # Senha nova ou acesso bloqueado: nenhum aparelho continua conectado.
    if "password_reset" in fields or not user.is_active:
        refresh_tokens.revoke_user(db, user.id)
    audit.record(db, action="user.updated", organization_id=actor.organization_id, actor_user_id=actor.id,
                 entity_type="user", entity_id=user.id,
                 details={"fields": fields, "is_active": user.is_active, "origem": "ficha"})
    db.commit()
    return emp
