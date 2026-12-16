"""Rotas do assistente de IA e da automação com o n8n (etapa 6.4b).

Assistente: admin e gerente usam; só o admin liga, desliga e define o limite do mês.
Automação: só o admin configura. O n8n lê com a chave de serviço no cabeçalho `X-Chave-Servico`
(sem login de pessoa) e só lê."""

from collections.abc import Callable
from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status

from app.api.deps import DbSession, block_accountant, require_roles
from app.models.automation import ServiceKey
from app.models.user import Role, User
from app.schemas import assistant as sc
from app.services import assistant as ia
from app.services import automation as auto
from app.services import workforce as wf
from app.services.locations import ConflictError, NotFoundError

router = APIRouter(tags=["assistant"], dependencies=[Depends(block_accountant)])
service_router = APIRouter(prefix="/automation", tags=["automation"])
User_ = Annotated[User, Depends(require_roles(Role.ADMIN, Role.MANAGER, Role.HR))]
Admin = Annotated[User, Depends(require_roles(Role.ADMIN))]


def _run(fn: Callable[..., Any], *args: Any) -> Any:
    try:
        return fn(*args)
    except NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (ConflictError, wf.ConflictError, ia.AssistantError, auto.AutomationOff) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except wf.RuleViolation as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


# ---------- assistente ----------


@router.get("/assistant/status", response_model=sc.AssistantStatus)
def assistant_status(db: DbSession, user: User_):
    return ia.status(db, user)


@router.put("/assistant/settings", response_model=sc.AssistantStatus)
def assistant_settings(body: sc.AssistantSettingsIn, db: DbSession, admin: Admin):
    return _run(ia.update_settings, db, admin, body)


@router.put("/assistant/key", response_model=sc.AssistantStatus)
def assistant_set_key(body: sc.AssistantKeyIn, db: DbSession, admin: Admin):
    """Guarda a chave da IA colada pelo admin (conferida com a Anthropic e cifrada). Nunca é devolvida."""
    return _run(ia.set_key, db, admin, body)


@router.delete("/assistant/key", response_model=sc.AssistantStatus)
def assistant_remove_key(db: DbSession, admin: Admin):
    return _run(ia.remove_key, db, admin)


@router.post("/assistant/schedules/{schedule_id}/explain", response_model=sc.AssistantAnswer)
def explain_schedule(schedule_id: UUID, db: DbSession, user: User_):
    """Explica em português simples os conflitos que o validador apontou. Não muda a escala."""
    return _run(ia.explain_schedule, db, user, schedule_id)


@router.post("/assistant/stores/{store_id}/weekly-summary", response_model=sc.AssistantAnswer)
def weekly_summary(store_id: UUID, db: DbSession, user: User_, start: date, end: date):
    """Resumo da semana do ponto feito só com os números dos indicadores."""
    return _run(ia.weekly_summary, db, user, store_id, start, end)


# ---------- configuração da automação (admin) ----------


@router.get("/automation/settings", response_model=sc.AutomationsOut)
def automation_settings(db: DbSession, admin: Admin):
    return auto.view(db, admin)


@router.put("/automation/settings/{key}", response_model=sc.AutomationsOut)
def set_automation(key: str, body: sc.AutomationIn, db: DbSession, admin: Admin):
    return _run(auto.set_automation, db, admin, key, body)


@router.post("/automation/keys", response_model=sc.ServiceKeyCreated, status_code=status.HTTP_201_CREATED)
def create_key(body: sc.ServiceKeyIn, db: DbSession, admin: Admin):
    """Cria a chave do n8n. Ela aparece só nesta resposta; o banco guarda apenas o resumo."""
    return auto.create_key(db, admin, body)


@router.post("/automation/keys/{key_id}/revoke", response_model=sc.AutomationsOut)
def revoke_key(key_id: UUID, db: DbSession, admin: Admin):
    return _run(auto.revoke_key, db, admin, key_id)


# ---------- leitura do n8n (chave de serviço) ----------


def service_key(
    db: DbSession, chave: Annotated[str | None, Header(alias=auto.CABECALHO)] = None
) -> ServiceKey:
    k = auto.authenticate(db, chave)
    if k is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Chave de serviço ausente, inválida ou revogada.")
    return k


Service = Annotated[ServiceKey, Depends(service_key)]


@service_router.get("/events", response_model=sc.EventsOut)
def events(db: DbSession, key: Service, after: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=100)):
    """Avisos novos (escala publicada, entrega pronta) em ordem. O n8n guarda `next_after` e pede de novo."""
    return auto.events(db, key, after, limit)


@service_router.get("/pending-entries", response_model=sc.PendingEntriesOut)
def pending_entries(db: DbSession, key: Service):
    return _run(auto.pending_entries, db, key)


@service_router.get("/weekly-summary", response_model=sc.WeeklySummaryOut)
def service_weekly_summary(db: DbSession, key: Service):
    return _run(auto.weekly_summary, db, key)
