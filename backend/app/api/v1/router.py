from fastapi import APIRouter, Depends

from app.api.deps import block_accountant
from app.api.v1 import (
    accounting,
    assistant,
    auth,
    catalog,
    consumptions,
    erp,
    inventory,
    locations,
    losses,
    receivings,
    stores,
    supplier_returns,
    users,
    workforce,
)

api_router = APIRouter(prefix="/api/v1")
# O perfil Contabilidade só enxerga o próprio módulo (e o login).
_SEM_CONTADOR = [Depends(block_accountant)]
api_router.include_router(auth.router)
api_router.include_router(stores.router, dependencies=_SEM_CONTADOR)
api_router.include_router(users.router, dependencies=_SEM_CONTADOR)
api_router.include_router(locations.router, dependencies=_SEM_CONTADOR)
api_router.include_router(catalog.router, dependencies=_SEM_CONTADOR)
api_router.include_router(erp.router, dependencies=_SEM_CONTADOR)
api_router.include_router(inventory.router, dependencies=_SEM_CONTADOR)
api_router.include_router(receivings.router, dependencies=_SEM_CONTADOR)
api_router.include_router(consumptions.router, dependencies=_SEM_CONTADOR)
api_router.include_router(losses.router, dependencies=_SEM_CONTADOR)
api_router.include_router(supplier_returns.router, dependencies=_SEM_CONTADOR)
api_router.include_router(workforce.router, dependencies=_SEM_CONTADOR)
api_router.include_router(accounting.router)
# Assistente de IA e configuração da automação (o perfil Contabilidade fica de fora pela própria rota).
api_router.include_router(assistant.router)
# Leitura do n8n: chave de serviço no cabeçalho, sem login de pessoa.
api_router.include_router(assistant.service_router)
