from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import CurrentUser, DbSession, require_roles
from app.api.erp_deps import get_erp_adapter
from app.api.v1.catalog import erp_http_error
from app.integrations import geocoding
from app.integrations.erp_port import ErpAdapter, ErpError
from app.models.organization import Store
from app.models.user import Role, User
from app.schemas.auth import StoreCreate, StoreErpData, StoreOut, StoreUpdate
from app.schemas.workforce import GeocodeCandidate
from app.services import tenant_admin as svc

router = APIRouter(prefix="/stores", tags=["stores"])
AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
Erp = Annotated[ErpAdapter, Depends(get_erp_adapter)]


@router.post("", response_model=StoreOut, status_code=status.HTTP_201_CREATED)
def create_store(body: StoreCreate, db: DbSession, actor: AdminUser) -> Store:
    try:
        return svc.create_store(db, actor, body)
    except svc.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.patch("/{store_id}", response_model=StoreOut)
def update_store(store_id: UUID, body: StoreUpdate, db: DbSession, actor: AdminUser) -> Store:
    if actor.store_id is not None and actor.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loja não encontrada.")
    try:
        return svc.update_store(db, actor, store_id, body)
    except svc.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except svc.ConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.get("", response_model=list[StoreOut])
def list_stores(db: DbSession, user: CurrentUser) -> list[Store]:
    q = select(Store).where(Store.organization_id == user.organization_id)
    if user.store_id is not None:  # usuário restrito a uma loja
        q = q.where(Store.id == user.store_id)
    return list(db.scalars(q.order_by(Store.code)))


@router.get("/{store_id}", response_model=StoreOut)
def get_store(store_id: UUID, db: DbSession, user: CurrentUser) -> Store:
    if user.store_id is not None and user.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loja não encontrada.")
    try:
        return svc.get_store(db, user.organization_id, store_id)
    except svc.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/{store_id}/geocode", response_model=list[GeocodeCandidate])
def geocode_store(store_id: UUID, db: DbSession, actor: AdminUser) -> list[GeocodeCandidate]:
    """Sugere coordenadas pelo endereço salvo. Não grava: o admin confere e salva com PATCH."""
    if actor.store_id is not None and actor.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loja não encontrada.")
    try:
        store = svc.get_store(db, actor.organization_id, store_id)
    except svc.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    if not store.city or not (store.street or store.postal_code):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Salve o endereço (rua ou CEP, e cidade) antes de buscar no mapa.")
    try:
        found = geocoding.search(store.street, store.city, store.state, store.postal_code)
    except geocoding.GeocodingError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return [GeocodeCandidate(latitude=c.latitude, longitude=c.longitude, label=c.label) for c in found]


@router.get("/{store_id}/erp-data", response_model=StoreErpData)
def store_erp_data(store_id: UUID, db: DbSession, actor: AdminUser, erp: Erp) -> StoreErpData:
    """Lê no ERP (só leitura) a empresa do token. Não grava: o admin confere e salva com PATCH."""
    if actor.store_id is not None and actor.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loja não encontrada.")
    try:
        svc.get_store(db, actor.organization_id, store_id)
    except svc.NotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    try:
        c = erp.get_company()
    except ErpError as exc:
        raise erp_http_error(exc) from exc
    return StoreErpData(trade_name=c.trade_name, legal_name=c.legal_name, cnpj=c.cnpj, street=c.street,
                        district=c.district, city=c.city, state=c.state, postal_code=c.postal_code,
                        phone=c.phone)
