"""Rotas do módulo Contabilidade (etapa 7.1).

Leitura: admin, gerente, auditor e contabilidade. Gerar arquivo e marcar como pronta: admin e gerente.
Baixada e confirmada: contabilidade. Pendências: admin, gerente e contabilidade.
Fechar ou reabrir competência, reabrir entrega, códigos, prazos: só o admin."""

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from app.api.deps import DbSession, require_roles
from app.models.user import Role, User
from app.schemas import accounting as sc
from app.services import accounting as svc
from app.services import accounting_indicators as ind
from app.services.locations import ConflictError, NotFoundError

router = APIRouter(prefix="/accounting", tags=["accounting"])
Reader = Annotated[
    User, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.AUDITOR, Role.ACCOUNTANT, Role.HR))
]
Writer = Annotated[User, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.HR))]
Talker = Annotated[User, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.ACCOUNTANT, Role.HR))]
Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]
MesP = Annotated[str, Path(pattern=r"^20[2-9][0-9]-(0[1-9]|1[0-2])$")]
MesQ = Annotated[str | None, Query(pattern=r"^20[2-9][0-9]-(0[1-9]|1[0-2])$")]


def _run(fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return fn(*args)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except svc.Forbidden as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc


@router.get("/dashboard", response_model=sc.DashboardOut)
def dashboard(db: DbSession, user: Reader, month: MesQ = None):
    return _run(svc.dashboard, db, user, month)


@router.get("/indicators", response_model=sc.PayrollIndicatorsOut)
def payroll_indicators(db: DbSession, user: Reader, month: MesQ = None):
    """Indicadores da folha por loja: mês escolhido e tendência de 6 meses (etapa 7.3)."""
    return _run(ind.payroll, db, user, month)


@router.post("/periods", response_model=sc.PeriodOut, status_code=status.HTTP_201_CREATED)
def open_period(body: sc.PeriodIn, db: DbSession, actor: Writer):
    return _run(svc.open_period, db, actor, body)


@router.get("/periods/{month}", response_model=sc.PeriodOut)
def period(month: MesP, db: DbSession, user: Reader):
    return _run(svc.period_view, db, user, month)


@router.post("/periods/{month}/close", response_model=sc.PeriodOut)
def close_period(month: MesP, body: sc.RequestIn, db: DbSession, actor: Admin):
    return _run(svc.close_period, db, actor, month, body)


@router.post("/periods/{month}/reopen", response_model=sc.PeriodOut)
def reopen_period(month: MesP, body: sc.ReasonIn, db: DbSession, actor: Admin):
    return _run(svc.reopen_period, db, actor, month, body)


@router.get("/deliveries/{delivery_id}", response_model=sc.DeliveryOut)
def delivery(delivery_id: UUID, db: DbSession, user: Reader):
    return _run(svc.delivery_view, db, user, delivery_id)


@router.post("/deliveries/{delivery_id}/files", response_model=sc.DeliveryOut)
def generate_file(delivery_id: UUID, body: sc.RequestIn, db: DbSession, actor: Writer):
    return _run(svc.generate_file, db, actor, delivery_id, body)


@router.get("/deliveries/{delivery_id}/dominio", response_model=sc.DominioCheck)
def dominio_check(delivery_id: UUID, db: DbSession, user: Reader):
    """O que falta para o arquivo no layout do Domínio (o layout oficial entra na etapa 7.2)."""
    return _run(svc.dominio_check, db, user, delivery_id)


@router.post("/deliveries/{delivery_id}/dominio", response_model=sc.DominioCheck)
def generate_dominio(delivery_id: UUID, body: sc.RequestIn, db: DbSession, actor: Writer):
    return _run(svc.generate_dominio, db, actor, delivery_id, body)


@router.post("/deliveries/{delivery_id}/transition", response_model=sc.DeliveryOut)
def transition(delivery_id: UUID, body: sc.TransitionIn, db: DbSession, actor: Talker):
    return _run(svc.transition, db, actor, delivery_id, body)


@router.get("/files/{file_id}/download")
def download(file_id: UUID, db: DbSession, user: Reader):
    """Baixa a versão pedida e registra quem baixou.

    A contabilidade, ao baixar, marca a entrega como baixada."""
    conteudo, nome, tipo = _run(svc.download, db, user, file_id)
    return Response(
        content=conteudo.encode("utf-8"),
        media_type=tipo,
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.post(
    "/deliveries/{delivery_id}/issues", response_model=sc.DeliveryOut, status_code=status.HTTP_201_CREATED
)
def open_issue(delivery_id: UUID, body: sc.IssueIn, db: DbSession, actor: Talker):
    return _run(svc.open_issue, db, actor, delivery_id, body)


@router.post(
    "/issues/{issue_id}/messages", response_model=sc.DeliveryOut, status_code=status.HTTP_201_CREATED
)
def add_message(issue_id: UUID, body: sc.MessageIn, db: DbSession, actor: Talker):
    return _run(svc.add_message, db, actor, issue_id, body)


@router.post("/issues/{issue_id}/resolve", response_model=sc.DeliveryOut)
def resolve_issue(issue_id: UUID, body: sc.RequestIn, db: DbSession, actor: Talker):
    return _run(svc.resolve_issue, db, actor, issue_id, body)


@router.get("/mappings", response_model=sc.MappingsOut)
def mappings(db: DbSession, admin: Admin):
    return _run(svc.mappings, db, admin)


@router.put("/mappings", response_model=sc.MappingsOut)
def set_mapping(body: sc.MappingIn, db: DbSession, admin: Admin):
    return _run(svc.set_mapping, db, admin, body)


@router.put("/settings/{area}", response_model=sc.MappingsOut)
def set_setting(area: str, body: sc.SettingIn, db: DbSession, admin: Admin):
    return _run(svc.set_setting, db, admin, area, body)
