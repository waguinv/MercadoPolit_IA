"""Pedidos de ajuste do ponto (etapa 6.4d): a própria pessoa pede, o gestor ou o DP decide.

- A pessoa pede para corrigir uma marcação (esqueceu ou marcou errado) ou para justificar uma falta, só de
  dias que já chegaram, com turno publicado ou marcação, e com o mês do ponto aberto.
- A marcação recebida nunca muda. Aprovado, o pedido vira uma decisão em Ocorrências (correção de ponto ou
  falta justificada) registrada por quem aprovou, com as mesmas conferências de uma decisão feita à mão.
- Ninguém decide o próprio pedido. Recusar exige motivo. Nada vai para a folha sozinho.
- Controle interno: não substitui o registro de ponto oficial.
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.organization import Store
from app.models.user import Role, User
from app.models.workforce import WfAdjustmentRequest, WfEmployee
from app.schemas import workforce as sc
from app.services import workforce as base
from app.services import workforce_attendance as att
from app.services import workforce_schedule as ws
from app.services.locations import NotFoundError
from app.services.workforce import ConflictError

ROTULO = {"corrigir_marcacao": "Corrigir marcação", "justificar_falta": "Justificar falta"}
STATUS = ("pendente", "aprovado", "recusado", "cancelado")
# Até quantos dias para trás a pessoa pode pedir (o mês também precisa estar aberto).
PRAZO_DIAS = 45
DECIDEM = (Role.ADMIN, Role.MANAGER, Role.HR)


def _texto(r: WfAdjustmentRequest) -> str:
    if r.kind == "corrigir_marcacao" and r.punch_kind and r.minute is not None:
        h, m = divmod(r.minute % 1440, 60)
        return f"{att.ROTULO_MARCACAO[r.punch_kind]} às {h:02d}:{m:02d}"
    return ROTULO[r.kind]


def _out(r: WfAdjustmentRequest, nome: str, user: User) -> sc.AdjustmentOut:
    return sc.AdjustmentOut(
        id=r.id,
        employee_id=r.employee_id,
        full_name=nome,
        store_id=r.store_id,
        day=r.day,
        kind=r.kind,
        label=_texto(r),
        punch_kind=r.punch_kind,
        minute=r.minute,
        reason=r.reason,
        status=r.status,
        created_at=r.created_at,
        decided_at=r.decided_at,
        decision_note=r.decision_note,
        can_decide=r.status == "pendente" and user.role in DECIDEM and user.id != r.requested_by,
        can_cancel=r.status == "pendente" and user.id == r.requested_by,
    )


def create(db: Session, user: User, data: sc.AdjustmentIn) -> sc.AdjustmentOut:
    emp = att._linked(db, user)
    if emp is None:
        raise ConflictError(
            "Seu usuário não está ligado a uma pessoa da equipe. Peça ao DP ou ao administrador."
        )
    existente = db.scalar(select(WfAdjustmentRequest).where(
        WfAdjustmentRequest.organization_id == user.organization_id,
        WfAdjustmentRequest.client_request_id == data.client_request_id,
    ))
    if existente is not None:
        if existente.requested_by != user.id:
            raise ConflictError("Pedido repetido. Recarregue a tela.")
        return _out(existente, emp.full_name, user)
    store = db.get(Store, emp.store_id)
    hoje = att._hoje(store)
    if data.day > hoje:
        raise ws._violation("Só dá para pedir ajuste de um dia que já chegou.")
    if data.day < hoje - timedelta(days=PRAZO_DIAS):
        raise ws._violation(
            f"Peça ajustes de até {PRAZO_DIAS} dias atrás. Para dias mais antigos, fale com o DP."
        )
    att.exige_mes_aberto(db, store.id, data.day)
    if data.kind == "corrigir_marcacao":
        if data.punch_kind is None or data.minute is None:
            raise ws._violation("Informe qual marcação e o horário certo.")
        punch_kind, minute = data.punch_kind, data.minute
    else:
        punch_kind, minute = None, None
    dia = att._carregar(db, store, data.day)
    cel = dia.cells.get(emp.id)
    tem_marcacao = emp.id in dia.pessoas and bool(dia.pessoas[emp.id].punches)
    if (cel is None or cel.kind != "turno") and not tem_marcacao:
        raise ws._violation("Você não tem turno publicado nem marcação neste dia.")
    repetido = db.scalar(select(WfAdjustmentRequest).where(
        WfAdjustmentRequest.employee_id == emp.id,
        WfAdjustmentRequest.day == data.day,
        WfAdjustmentRequest.kind == data.kind,
        WfAdjustmentRequest.status == "pendente",
        WfAdjustmentRequest.punch_kind.is_(None) if punch_kind is None
        else WfAdjustmentRequest.punch_kind == punch_kind,
    ))
    if repetido is not None:
        raise ConflictError("Você já tem um pedido igual esperando decisão para este dia.")
    r = WfAdjustmentRequest(
        organization_id=user.organization_id,
        store_id=store.id,
        employee_id=emp.id,
        requested_by=user.id,
        day=data.day,
        kind=data.kind,
        punch_kind=punch_kind,
        minute=minute,
        reason=data.reason,
        status="pendente",
        created_at=att.agora(),
        client_request_id=data.client_request_id,
    )
    db.add(r)
    db.flush()
    # Auditoria sem o texto do motivo (pode ter dado pessoal).
    base._audit(db, user, "wf.adjustment.requested", "wf_adjustment_request", r.id, kind=r.kind)
    db.commit()
    return _out(r, emp.full_name, user)


def mine(db: Session, user: User) -> list[sc.AdjustmentOut]:
    emp = att._linked(db, user)
    if emp is None:
        return []
    rows = db.scalars(select(WfAdjustmentRequest).where(
        WfAdjustmentRequest.employee_id == emp.id,
        WfAdjustmentRequest.requested_by == user.id,
    ).order_by(WfAdjustmentRequest.created_at.desc()).limit(60))
    return [_out(r, emp.full_name, user) for r in rows]


def _do_usuario(db: Session, user: User, request_id: UUID) -> WfAdjustmentRequest:
    r = db.get(WfAdjustmentRequest, request_id)
    if (
        r is None
        or r.organization_id != user.organization_id
        or (user.store_id is not None and r.store_id != user.store_id)
    ):
        raise NotFoundError("Pedido não encontrado.")
    return r


def cancel(db: Session, user: User, request_id: UUID) -> sc.AdjustmentOut:
    r = db.get(WfAdjustmentRequest, request_id)
    if r is None or r.organization_id != user.organization_id or r.requested_by != user.id:
        raise NotFoundError("Pedido não encontrado.")
    if r.status != "pendente":
        raise ConflictError("Este pedido já foi decidido e não pode ser cancelado.")
    r.status = "cancelado"
    r.decided_at = att.agora()
    base._audit(db, user, "wf.adjustment.cancelled", "wf_adjustment_request", r.id)
    db.commit()
    return _out(r, db.get(WfEmployee, r.employee_id).full_name, user)


def for_managers(db: Session, user: User, status: str | None) -> list[sc.AdjustmentOut]:
    """Pedidos das lojas que a pessoa acessa (todas, ou só a dela); pendentes primeiro, do mais antigo."""
    q = select(WfAdjustmentRequest).where(WfAdjustmentRequest.organization_id == user.organization_id)
    if user.store_id is not None:
        q = q.where(WfAdjustmentRequest.store_id == user.store_id)
    if status is not None:
        q = q.where(WfAdjustmentRequest.status == status)
        q = q.order_by(WfAdjustmentRequest.created_at)
    else:
        q = q.order_by(WfAdjustmentRequest.created_at.desc())
    rows = list(db.scalars(q.limit(200)))
    ids = {r.employee_id for r in rows}
    nomes = (
        {e.id: e.full_name for e in db.scalars(select(WfEmployee).where(WfEmployee.id.in_(ids)))}
        if ids else {}
    )
    return [_out(r, nomes.get(r.employee_id, ""), user) for r in rows]


def decide(db: Session, actor: User, request_id: UUID, data: sc.AdjustmentDecisionIn) -> sc.AdjustmentOut:
    r = _do_usuario(db, actor, request_id)
    if r.status != "pendente":
        raise ConflictError("Este pedido já foi decidido ou cancelado. Recarregue a tela.")
    if r.requested_by == actor.id:
        raise ConflictError("Você não pode decidir o seu próprio pedido: outra pessoa decide.")
    att.exige_mes_aberto(db, r.store_id, r.day)
    if data.approve:
        occ = att.decide(db, actor, r.store_id, sc.OccurrenceIn(
            employee_id=r.employee_id,
            day=r.day,
            kind="correcao_ponto" if r.kind == "corrigir_marcacao" else "falta_justificada",
            corrected_kind=r.punch_kind,
            corrected_minute=r.minute,
            note=f"Pedido da pessoa: {r.reason}"[:500],
            client_request_id=f"ajuste-{r.id.hex}"[:64],
        ))
        r.status, r.occurrence_id = "aprovado", occ.id
    else:
        if not data.note:
            raise ws._violation("Escreva o motivo da recusa: a pessoa vê esse texto.")
        r.status = "recusado"
    r.decided_by, r.decided_at, r.decision_note = actor.id, att.agora(), data.note
    base._audit(db, actor, "wf.adjustment.decided", "wf_adjustment_request", r.id, status=r.status)
    db.commit()
    return _out(r, db.get(WfEmployee, r.employee_id).full_name, actor)
