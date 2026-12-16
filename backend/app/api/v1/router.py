from fastapi import APIRouter, Depends

from app.api.deps import block_accountant, block_employee, only_store_ops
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
# Estoque: só administrador, gerente, operador e auditor (DP, Funcionário e Contabilidade ficam de fora).
_ESTOQUE = [Depends(only_store_ops)]
api_router.include_router(auth.router)
# Lojas: o DP precisa da lista para escolher a loja; Funcionário e Contabilidade não.
api_router.include_router(stores.router, dependencies=[Depends(block_employee)])
api_router.include_router(users.router, dependencies=_SEM_CONTADOR)
api_router.include_router(locations.router, dependencies=_ESTOQUE)
api_router.include_router(catalog.router, dependencies=_ESTOQUE)
api_router.include_router(erp.router, dependencies=_ESTOQUE)
api_router.include_router(inventory.router, dependencies=_ESTOQUE)
api_router.include_router(receivings.router, dependencies=_ESTOQUE)
api_router.include_router(consumptions.router, dependencies=_ESTOQUE)
api_router.include_router(losses.router, dependencies=_ESTOQUE)
api_router.include_router(supplier_returns.router, dependencies=_ESTOQUE)
# Escalas e Ponto: o Funcionário só passa pelas rotas `/workforce/me/...` (as outras exigem perfil de gestão).
api_router.include_router(workforce.router, dependencies=_SEM_CONTADOR)
api_router.include_router(accounting.router)
# Assistente de IA e configuração da automação (o perfil Contabilidade fica de fora pela própria rota).
api_router.include_router(assistant.router)
# Leitura do n8n: chave de serviço no cabeçalho, sem login de pessoa.
api_router.include_router(assistant.service_router)
