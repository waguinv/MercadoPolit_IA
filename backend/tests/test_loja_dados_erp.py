"""Cadastro da loja preenchido pelo ERP: só leitura, só dados da empresa, nada gravado sem o admin salvar."""
import httpx

from app.api.erp_deps import get_erp_adapter
from app.integrations.erp_port import ErpAuthError
from app.integrations.mock_erp import MockErpAdapter
from app.integrations.sysordem.adapter import SysordemErpAdapter
from tests.conftest import auth

EMPRESA = {
    "razaoSocial": "Mercado Fictício Ltda", "fantasia": "Mercado Fictício", "cnpjCpf": "11.222.333/0001-81",
    "logradouro": "Rua das Flores", "numero": "45", "complemento": "Sala 2", "bairro": "Centro",
    "municipio": "Marabá", "uf": "pa", "cep": 6850000, "fone": "(94) 0000-0000",
    "nomeResponsavel": "Fulano Responsável", "cpfResponsavel": "12345678909",
    "logradouroResponsavel": "Rua Particular", "emailResponsavel": "pessoa@exemplo.com.br",
}


def adapter(payload):
    calls: list[httpx.Request] = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=payload)

    a = SysordemErpAdapter("https://erp.exemplo", "tok-teste-123", transport=httpx.MockTransport(handler),
                           sleep=lambda _s: None)
    return a, calls


def test_adapter_le_so_a_empresa_e_junta_endereco():
    a, calls = adapter(EMPRESA)
    c = a.get_company()
    assert [r.method for r in calls] == ["GET"] and calls[0].url.path.endswith("/api/empresa/v1")
    assert c.trade_name == "Mercado Fictício" and c.legal_name == "Mercado Fictício Ltda"
    assert c.cnpj == "11222333000181"
    assert c.street == "Rua das Flores, 45 - Sala 2" and c.district == "Centro"
    assert c.city == "Marabá" and c.state == "PA"
    # O CEP vem como número no ERP: o zero da frente volta.
    assert c.postal_code == "06850000"
    # Nada do responsável (pessoa física) sai do adaptador.
    texto = repr(c)
    for dado in ("Fulano", "12345678909", "Particular", "pessoa@exemplo"):
        assert dado not in texto


def test_adapter_descarta_valores_invalidos():
    a, _ = adapter({**EMPRESA, "cnpjCpf": "123", "uf": "Pará", "cep": None, "numero": None, "complemento": None})
    c = a.get_company()
    assert c.cnpj is None and c.state is None and c.postal_code is None and c.street == "Rua das Flores"


def test_municipio_em_codigo_nao_vira_cidade():
    # No Cristal, o SysOrdem mandou "municipio": "6028" (código): a cidade fica para a pessoa digitar.
    a, _ = adapter({**EMPRESA, "municipio": "6028"})
    assert a.get_company().city is None
    a, _ = adapter({**EMPRESA, "municipio": 6028, "nomeMunicipio": "Marabá"})
    assert a.get_company().city == "Marabá"


def test_admin_recebe_dados_e_nada_e_gravado(client, world, db):
    loja = world["store_a1"]
    r = client.get(f"/api/v1/stores/{loja.id}/erp-data", headers=auth(client, "admin@a.com"))
    assert r.status_code == 200
    assert r.json()["cnpj"] == MockErpAdapter().get_company().cnpj
    db.refresh(loja)
    assert loja.cnpj is None and loja.city is None


def test_so_admin_e_so_a_propria_organizacao(client, world):
    loja = world["store_a1"]
    assert client.get(f"/api/v1/stores/{loja.id}/erp-data", headers=auth(client, "manager@a.com")).status_code == 403
    assert client.get(f"/api/v1/stores/{loja.id}/erp-data", headers=auth(client, "admin@b.com")).status_code == 404


def test_erro_do_erp_vira_mensagem_clara(client, world):
    class Recusa(MockErpAdapter):
        def get_company(self):
            raise ErpAuthError("x")

    client.app.dependency_overrides[get_erp_adapter] = lambda: Recusa()
    try:
        r = client.get(f"/api/v1/stores/{world['store_a1'].id}/erp-data", headers=auth(client, "admin@a.com"))
    finally:
        client.app.dependency_overrides.pop(get_erp_adapter, None)
    assert r.status_code == 502 and "credenciais" in r.json()["detail"]


def test_admin_troca_o_nome_da_loja_e_nome_vazio_e_recusado(client, world, db):
    loja = world["store_a1"]
    h = auth(client, "admin@a.com")
    r = client.patch(f"/api/v1/stores/{loja.id}", json={"name": "  Supermercado Exemplo  "}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "Supermercado Exemplo"
    assert client.patch(f"/api/v1/stores/{loja.id}", json={"name": "   "}, headers=h).status_code == 422
    # Nome nulo é ignorado (não apaga o nome da loja).
    assert client.patch(f"/api/v1/stores/{loja.id}", json={"name": None}, headers=h).json()["name"] == "Supermercado Exemplo"
    db.refresh(loja)
    assert loja.name == "Supermercado Exemplo"
