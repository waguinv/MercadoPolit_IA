"""Etapa 6.4b: assistente de IA (explicar a escala, resumo da semana) e automação com o n8n.

Nenhum teste chama a API da IA: `_chamar_claude` é trocado por um falso que guarda o que receberia.
Só dados fictícios.
"""

from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.models import AiUsage, AutomationEvent, Role, ServiceKey
from app.models.audit import AuditEvent
from app.services import assistant as ia
from tests.conftest import auth, make_user
from tests.test_accounting import ctb  # noqa: F401
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_schedule import _put, esc  # noqa: F401

API = "/api/v1"
NOME_TESTE = "Fulana Teste Ficticia"


@pytest.fixture()
def ia_falsa(monkeypatch):
    """Chave fictícia no servidor e uma IA falsa: 1.000 tokens de entrada e 2.000 de saída por pedido."""
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "chave-ficticia-de-teste")
    pedidos: list[dict] = []
    resposta = {"texto": "Pessoa 1 está sem descanso entre jornadas: troque o turno.", "desfecho": "ok"}

    def falso(system: str, prompt: str, api_key: str) -> ia.Resposta:
        pedidos.append({"system": system, "prompt": prompt, "api_key": api_key})
        return ia.Resposta(resposta["texto"], "claude-opus-5-5", 1000, 2000, resposta["desfecho"])

    monkeypatch.setattr(ia, "_chamar_claude", falso)
    return SimpleNamespace(pedidos=pedidos, resposta=resposta)


def _liga(client, h, limite="5.00", enabled=True):
    r = client.put(
        f"{API}/assistant/settings", json={"enabled": enabled, "monthly_limit_usd": limite}, headers=h
    )
    assert r.status_code == 200, r.text
    return r.json()


def _com_conflito(client, esc):  # noqa: F811
    """Inclui uma pessoa com nome de teste e cria um conflito de descanso para a primeira pessoa."""
    corpo = {
        "client_request_id": "req-pessoa-ia-01",
        "full_name": NOME_TESTE,
        "job_title": "Operadora",
        "sector_id": esc["caixa"],
        "skill_sector_ids": [],
        "contract": {
            "starts_on": "2026-12-01",
            "regime": "5x2",
            "weekly_minutes": 2640,
            "daily_break_minutes": 60,
        },
    }
    assert client.post(f"{esc['url']}/employees", json=corpo, headers=esc["h"]).status_code in (200, 201)
    p0 = esc["p"][0]
    r = _put(
        client,
        esc,
        [
            {"employee_id": p0, "day": "2026-12-16", "kind": "turno", "shift_id": esc["F"]},
            {"employee_id": p0, "day": "2026-12-17", "kind": "turno", "shift_id": esc["A"]},
        ],
    )
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["report"]["issues"]
    return g


def test_assistente_nasce_desligado_e_so_o_admin_configura(client, esc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    ger = auth(client, "manager@a.com")
    s = client.get(f"{API}/assistant/status", headers=ger).json()
    assert not s["available"] and "falta a chave" in s["reason"].lower() and s["link"] is None
    s = client.get(f"{API}/assistant/status", headers=esc["h"]).json()
    assert s["link"]["destino"] == "/configuracao/automacao" and s["can_configure"]

    monkeypatch.setattr(get_settings(), "anthropic_api_key", "chave-ficticia-de-teste")
    s = client.get(f"{API}/assistant/status", headers=ger).json()
    assert not s["available"] and "desligado" in s["reason"]
    corpo = {"enabled": True, "monthly_limit_usd": "5"}
    assert client.put(f"{API}/assistant/settings", json=corpo, headers=ger).status_code == 403
    for quem in ("auditor@a.com", "op@a.com"):
        assert client.get(f"{API}/assistant/status", headers=auth(client, quem)).status_code == 403
    assert (
        client.put(
            f"{API}/assistant/settings", json={"enabled": True, "monthly_limit_usd": "1001"}, headers=esc["h"]
        ).status_code
        == 422
    )
    s = _liga(client, esc["h"], limite="0")
    assert not s["available"] and "limite de gasto" in s["reason"]
    s = _liga(client, esc["h"])
    assert s["available"] and s["model"] == "claude-opus-5-5" and Decimal(s["monthly_limit_usd"]) == 5
    # Outra organização tem a própria configuração (desligada).
    assert not client.get(f"{API}/assistant/status", headers=auth(client, "admin@b.com")).json()["enabled"]


def test_explicar_escala_sem_nomes_com_limite_e_auditoria(client, esc, ia_falsa, db):  # noqa: F811
    g = _com_conflito(client, esc)
    sid = esc["esc"]["id"]
    url = f"{API}/assistant/schedules/{sid}/explain"
    # Desligado: nada vai para a IA.
    r = client.post(url, headers=esc["h"])
    assert r.status_code == 409 and not ia_falsa.pedidos

    _liga(client, esc["h"], limite="0.05")
    ordem = [p["full_name"] for p in g["people"]]
    ia_falsa.resposta["texto"] = f"Pessoa 1 e Pessoa {ordem.index(NOME_TESTE) + 1} precisam de ajuste."
    r = client.post(url, headers=auth(client, "manager@a.com"))
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["used_ai"] and "validador" in a["notice"] and Decimal(a["cost_usd"]) == Decimal("0.044")
    # Nenhum nome sai do servidor; os nomes voltam só na resposta.
    enviado = ia_falsa.pedidos[0]["prompt"]
    assert NOME_TESTE not in enviado and "Fulana" not in enviado
    assert "descanso" in enviado and ("OBRIGATÓRIA" in enviado or "preferência" in enviado)
    assert a["text"] == f"{ordem[0]} e {NOME_TESTE} precisam de ajuste."

    # Uso guardado sem texto; auditoria sem texto.
    usos = list(db.scalars(select(AiUsage)))
    assert len(usos) == 1 and usos[0].feature == "explicar_escala" and usos[0].output_tokens == 2000
    ev = db.scalars(select(AuditEvent).where(AuditEvent.action == "ai.used")).one()
    assert "ajuste" not in str(ev.details) and ev.details["feature"] == "explicar_escala"

    # Limite do mês: 0,044 + 0,044 passa de 0,05; o terceiro pedido é recusado sem chamar a IA.
    assert client.post(url, headers=esc["h"]).status_code == 200
    r = client.post(url, headers=esc["h"])
    assert r.status_code == 409 and "limite" in r.json()["detail"] and len(ia_falsa.pedidos) == 2
    s = client.get(f"{API}/assistant/status", headers=esc["h"]).json()
    assert Decimal(s["spent_month_usd"]) == Decimal("0.088") and not s["available"]

    # Isolamento e perfis.
    assert client.post(url, headers=auth(client, "admin@b.com")).status_code == 404
    assert client.post(url, headers=auth(client, "auditor@a.com")).status_code == 403
    make_user(db, esc_org(db), "contab@a.com", Role.ACCOUNTANT)
    assert client.post(url, headers=auth(client, "contab@a.com")).status_code == 403


def esc_org(db):
    from app.models import Organization

    return db.scalars(select(Organization).where(Organization.name == "Rede A")).one()


def test_recusa_da_ia_conta_custo_e_nao_mostra_texto(client, esc, ia_falsa, db):  # noqa: F811
    _com_conflito(client, esc)
    _liga(client, esc["h"])
    ia_falsa.resposta["desfecho"] = "recusa"
    r = client.post(f"{API}/assistant/schedules/{esc['esc']['id']}/explain", headers=esc["h"])
    assert r.status_code == 409 and "não respondeu" in r.json()["detail"]
    assert db.scalars(select(AiUsage)).one().outcome == "recusa"


def test_escala_sem_conflito_nao_chama_a_ia(client, esc, ia_falsa, world):  # noqa: F811
    _liga(client, esc["h"])
    url = f"{API}/stores/{world['store_a2'].id}/workforce/schedules"
    corpo = {"client_request_id": "req-escala-a2-01", "starts_on": "2026-12-16", "ends_on": "2026-12-22"}
    s = client.post(url, json=corpo, headers=esc["h"])
    assert s.status_code == 201, s.text
    r = client.post(f"{API}/assistant/schedules/{s.json()['id']}/explain", headers=esc["h"])
    assert r.status_code == 200 and not r.json()["used_ai"] and not ia_falsa.pedidos
    assert "Nada para explicar" in r.json()["text"]


def test_resumo_da_semana_so_com_numeros(client, ponto, ia_falsa, monkeypatch):  # noqa: F811
    relogio(monkeypatch, "2026-12-23 10:00")
    _liga(client, ponto["h"])
    ia_falsa.resposta["texto"] = "Cobertura realizada baixa no caixa."
    url = f"{API}/assistant/stores/{ponto['sid']}/weekly-summary"
    r = client.post(url, params={"start": "2026-12-16", "end": "2026-12-22"}, headers=ponto["h"])
    assert r.status_code == 200, r.text
    assert r.json()["used_ai"] and "números" in r.json()["notice"]
    enviado = ia_falsa.pedidos[-1]["prompt"]
    assert "Pessoa" not in enviado and "cobertura_realizada" in enviado
    # Período sem escala nem marcação: não chama a IA.
    n = len(ia_falsa.pedidos)
    r = client.post(url, params={"start": "2026-11-02", "end": "2026-11-08"}, headers=ponto["h"])
    assert r.status_code == 200 and not r.json()["used_ai"] and len(ia_falsa.pedidos) == n
    b = auth(client, "admin@b.com")
    assert client.post(url, params={"start": "2026-12-16", "end": "2026-12-22"}, headers=b).status_code == 404


def test_chamada_real_monta_o_pedido_sem_parametros_proibidos(monkeypatch):
    """Confere o pedido montado para a API com um cliente falso (nenhuma rede)."""
    import anthropic

    visto: dict = {}

    class Falso:
        def __init__(self, **kw):
            visto["cliente"] = kw
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

        def _create(self, **kw):
            visto["pedido"] = kw
            return SimpleNamespace(
                model="claude-opus-5-5",
                stop_reason=visto.get("stop", "end_turn"),
                usage=SimpleNamespace(
                    input_tokens=100,
                    output_tokens=50,
                    cache_creation_input_tokens=None,
                    cache_read_input_tokens=0,
                ),
                content=[
                    SimpleNamespace(type="thinking", thinking=""),
                    SimpleNamespace(type="text", text=" Oi "),
                ],
            )

    monkeypatch.setattr(anthropic, "Anthropic", Falso)
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "chave-ficticia-de-teste")
    r = ia._chamar_claude("sistema", "pergunta", "chave-ficticia-de-teste")
    p = visto["pedido"]
    assert r.texto == "Oi" and r.entrada == 100 and r.saida == 50 and r.desfecho == "ok"
    assert p["model"] == "claude-opus-5-5" and p["thinking"] == {"type": "adaptive"}
    assert p["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in p["betas"]
    assert not {"temperature", "top_p", "top_k", "budget_tokens"} & set(p)
    assert visto["cliente"]["api_key"] == "chave-ficticia-de-teste"
    visto["stop"] = "refusal"
    assert ia._chamar_claude("s", "p", "chave-ficticia-de-teste").desfecho == "recusa"
    assert ia.custo("modelo-desconhecido", 1_000_000, 0) == Decimal("10.0000")


# ---------- automação (n8n) ----------


def _chave(client, h, nome="n8n da VPS"):
    r = client.post(f"{API}/automation/keys", json={"name": nome}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _automacao(client, h, chave, ligada=True):
    r = client.put(f"{API}/automation/settings/{chave}", json={"enabled": ligada}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_chave_de_servico_e_permissoes(client, ponto, db):  # noqa: F811
    h, ger = ponto["h"], auth(client, "manager@a.com")
    assert client.get(f"{API}/automation/events").status_code == 401
    assert client.get(f"{API}/automation/events", headers={"X-Chave-Servico": "mpk_falsa"}).status_code == 401
    assert client.post(f"{API}/automation/keys", json={"name": "x n8n"}, headers=ger).status_code == 403
    assert client.get(f"{API}/automation/settings", headers=ger).status_code == 403
    assert (
        client.put(
            f"{API}/automation/settings/escala_publicada", json={"enabled": True}, headers=ger
        ).status_code
        == 403
    )
    assert (
        client.put(f"{API}/automation/settings/nao_existe", json={"enabled": True}, headers=h).status_code
        == 404
    )

    k = _chave(client, h)
    assert k["key"].startswith("mpk_") and k["prefix"] == k["key"][:12]
    guardada = db.scalars(select(ServiceKey)).one()
    assert guardada.key_hash != k["key"] and k["key"] not in guardada.key_hash
    v = client.get(f"{API}/automation/settings", headers=h).json()
    assert v["header"] == "X-Chave-Servico" and "key" not in v["keys"][0]
    assert {a["key"] for a in v["automations"]} == {
        "escala_publicada",
        "entrada_pendente",
        "resumo_semanal",
        "entrega_contabil_pronta",
    }
    assert not any(a["enabled"] for a in v["automations"])  # tudo nasce desligado

    hk = {"X-Chave-Servico": k["key"]}
    assert client.get(f"{API}/automation/events", headers=hk).json() == {"events": [], "next_after": 0}
    r = client.get(f"{API}/automation/pending-entries", headers=hk)
    assert r.status_code == 409 and "desligada" in r.json()["detail"]
    # Chave não serve como login de pessoa.
    assert (
        client.get(f"{API}/assistant/status", headers={"Authorization": f"Bearer {k['key']}"}).status_code
        == 401
    )
    # Revogada: não entra mais; chave de outra organização não revoga.
    assert (
        client.post(
            f"{API}/automation/keys/{k['id']}/revoke", headers=auth(client, "admin@b.com")
        ).status_code
        == 404
    )
    assert client.post(f"{API}/automation/keys/{k['id']}/revoke", headers=h).status_code == 200
    assert client.get(f"{API}/automation/events", headers=hk).status_code == 401


def test_aviso_de_escala_publicada_so_com_a_automacao_ligada(client, ponto, db):  # noqa: F811
    h = ponto["h"]
    sid = ponto["esc"]["id"]
    assert not list(db.scalars(select(AutomationEvent)))  # publicada na fixture, com tudo desligado
    k = _chave(client, h)
    hk = {"X-Chave-Servico": k["key"]}
    _automacao(client, h, "escala_publicada")

    g = client.get(f"{API}/workforce/schedules/{sid}", headers=h).json()
    g = client.post(
        f"{API}/workforce/schedules/{sid}/reopen", json={"version": g["schedule"]["version"]}, headers=h
    )
    assert g.status_code == 200, g.text
    r = client.post(
        f"{API}/workforce/schedules/{sid}/publish",
        json={
            "version": g.json()["schedule"]["version"],
            "alert_decision": "Teste",
            "reason": "Ajuste de teste",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    e = client.get(f"{API}/automation/events", headers=hk).json()
    assert len(e["events"]) == 1 and e["next_after"] == e["events"][0]["seq"]
    d = e["events"][0]["data"]
    assert e["events"][0]["kind"] == "escala_publicada" and d["revisao"] == 2 and d["correcao"]
    assert d["loja"] == "Loja A1" and d["inicio"] == "2026-12-16" and "Pessoa" not in str(d)
    assert (
        client.get(f"{API}/automation/events", params={"after": e["next_after"]}, headers=hk).json()["events"]
        == []
    )

    # Outra organização não vê o aviso.
    hb = auth(client, "admin@b.com")
    kb = _chave(client, hb)
    _automacao(client, hb, "escala_publicada")  # ligada também em B: mesmo assim não vê o aviso de A
    assert (
        client.get(f"{API}/automation/events", headers={"X-Chave-Servico": kb["key"]}).json()["events"] == []
    )
    # Desligada depois: o n8n deixa de receber esse tipo.
    _automacao(client, h, "escala_publicada", ligada=False)
    assert client.get(f"{API}/automation/events", headers=hk).json()["events"] == []


def test_entradas_pendentes_e_resumo_semanal_para_o_n8n(client, ponto, monkeypatch):  # noqa: F811
    h = ponto["h"]
    hk = {"X-Chave-Servico": _chave(client, h)["key"]}
    _automacao(client, h, "entrada_pendente")
    relogio(monkeypatch, "2026-12-17 06:30")
    r = client.get(f"{API}/automation/pending-entries", headers=hk)
    assert r.status_code == 200, r.text
    p = [x for x in r.json()["entries"] if x["full_name"] == "Pessoa 0"]
    assert (
        p
        and p[0]["shift"] == "06:00-15:48"
        and p[0]["late_minutes"] == 30
        and p[0]["store_name"] == "Loja A1"
    )

    assert client.get(f"{API}/automation/weekly-summary", headers=hk).status_code == 409
    _automacao(client, h, "resumo_semanal")
    relogio(monkeypatch, "2026-12-23 10:00")
    r = client.get(f"{API}/automation/weekly-summary", headers=hk)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["start"] == "2026-12-14" and s["end"] == "2026-12-20"
    a1 = [x for x in s["stores"] if x["store_name"] == "Loja A1"][0]
    assert "pontualidade" in a1["data"] and "Pessoa" not in str(a1["data"])


def test_aviso_de_entrega_pronta_para_a_contabilidade(client, ctb, db):  # noqa: F811
    from tests.test_accounting import _fecha_ponto, _gera, _muda
    from tests.test_workforce_timesheet import _resolve_pendencias

    h = ctb["hh"]["admin"]
    hk = {"X-Chave-Servico": _chave(client, h)["key"]}
    _automacao(client, h, "entrega_contabil_pronta")
    _resolve_pendencias(client, ctb)
    _fecha_ponto(client, ctb)
    assert _gera(client, ctb, "req-arq-ia-01").status_code == 200
    assert client.get(f"{API}/automation/events", headers=hk).json()["events"] == []  # gerar não avisa
    assert _muda(client, ctb, "pronta", "req-mov-ia-01", "ger").status_code == 200
    e = client.get(f"{API}/automation/events", headers=hk).json()["events"]
    assert len(e) == 1 and e[0]["kind"] == "entrega_contabil_pronta"
    assert e[0]["data"] == {
        "loja": "Loja A1",
        "competencia": "2026-12",
        "area": "folha",
        "caminho": f"/contabilidade/entregas/{ctb['a1']}",
    }
