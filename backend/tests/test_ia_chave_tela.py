"""Chave da IA colada pela tela: só o admin, conferida, cifrada, nunca devolvida e usada antes da do servidor.

Nenhum teste fala com a Anthropic: `_testar_chave` e `_chamar_claude` são trocados por falsos. Chaves fictícias.
"""

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models.audit import AuditEvent
from app.models.automation import AiSetting
from app.services import assistant as ia
from app.services.locations import ConflictError
from tests.conftest import auth
from tests.test_assistant_automation import _com_conflito, _liga, ia_falsa  # noqa: F401
from tests.test_workforce_schedule import esc  # noqa: F401

API = "/api/v1"
CHAVE = "sk-ant-api03-chave-ficticia-de-teste-1234ABCD"


@pytest.fixture()
def conferidas(monkeypatch):
    vistas: list[str] = []

    def falso(chave: str) -> None:
        vistas.append(chave)
        if "recusada" in chave:
            raise ConflictError("A Anthropic recusou esta chave.")

    monkeypatch.setattr(ia, "_testar_chave", falso)
    return vistas


def test_admin_cola_a_chave_que_fica_cifrada_e_nunca_volta(
    client, esc, conferidas, ia_falsa, db, monkeypatch  # noqa: F811
):
    h = esc["h"]
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    r = client.put(f"{API}/assistant/key", json={"api_key": f"  {CHAVE}\n"}, headers=h)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["installed"] and s["key_source"] == "tela" and s["key_hint"] == "ABCD" and s["key_set_at"]
    assert CHAVE not in r.text and conferidas == [CHAVE]
    linha = db.scalar(select(AiSetting))
    assert linha.api_key_encrypted and CHAVE not in linha.api_key_encrypted
    logs = db.scalars(select(AuditEvent).where(AuditEvent.action == "ai.key.set")).all()
    assert len(logs) == 1 and CHAVE not in str(logs[0].details)

    # A IA passa a usar a chave da tela, mesmo havendo outra no arquivo do servidor.
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-chave-do-servidor-ficticia")
    _liga(client, h)
    g = _com_conflito(client, esc)
    assert (
        client.post(f"{API}/assistant/schedules/{g['schedule']['id']}/explain", headers=h).status_code == 200
    )
    assert ia_falsa.pedidos[-1]["api_key"] == CHAVE

    # Remover volta para a chave do servidor (se houver).
    s = client.delete(f"{API}/assistant/key", headers=h).json()
    assert s["key_source"] == "servidor" and s["key_hint"] is None
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    s = client.get(f"{API}/assistant/status", headers=h).json()
    assert not s["installed"] and not s["available"] and s["key_source"] is None


def test_chave_errada_recusada_e_so_admin_mexe(client, esc, conferidas, monkeypatch):  # noqa: F811
    h = esc["h"]
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    r = client.put(f"{API}/assistant/key", json={"api_key": "chave-sem-prefixo-0123456789"}, headers=h)
    assert r.status_code == 409 and "sk-ant-" in r.json()["detail"] and conferidas == []
    r = client.put(f"{API}/assistant/key", json={"api_key": "sk-ant-api03-recusada-0123456789"}, headers=h)
    assert r.status_code == 409 and "recusou" in r.json()["detail"]
    assert not client.get(f"{API}/assistant/status", headers=h).json()["installed"]
    for quem in ("manager@a.com", "auditor@a.com", "op@a.com"):
        hh = auth(client, quem)
        assert client.put(f"{API}/assistant/key", json={"api_key": CHAVE}, headers=hh).status_code == 403
        assert client.delete(f"{API}/assistant/key", headers=hh).status_code == 403
    # O gerente vê a situação, mas nunca a origem nem o final da chave.
    assert client.put(f"{API}/assistant/key", json={"api_key": CHAVE}, headers=h).status_code == 200
    s = client.get(f"{API}/assistant/status", headers=auth(client, "manager@a.com")).json()
    assert s["installed"] and s["key_source"] is None and s["key_hint"] is None


def test_chave_de_uma_organizacao_nao_serve_para_outra(client, esc, conferidas, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    assert client.put(f"{API}/assistant/key", json={"api_key": CHAVE}, headers=esc["h"]).status_code == 200
    s = client.get(f"{API}/assistant/status", headers=auth(client, "admin@b.com")).json()
    assert not s["installed"]
