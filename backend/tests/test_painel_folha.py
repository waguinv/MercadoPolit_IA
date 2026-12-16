"""Etapa 7.3: indicadores da folha no painel da Contabilidade e caminho até os pedidos de ajuste.

Só dados fictícios. Reaproveita a competência 12/2026 da fixture `ctb` (loja A1 com ponto; A2 sem equipe).
"""

from tests.conftest import auth
from tests.test_accounting import API, MES, _fecha_ponto, _ver, ctb  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401
from tests.test_workforce_schedule import esc  # noqa: F401
from tests.test_workforce_timesheet import _resolve_pendencias

IND = f"{API}/indicators"


def _ind(client, h, mes=MES):
    r = client.get(IND, params={"month": mes}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _loja(dados, nome):
    return next(s for s in dados["stores"] if s["store_name"] == nome)


def test_indicadores_parciais_pedido_trava_fechamento_e_depois_numeros_fechados(client, ctb):  # noqa: F811
    h = ctb["hh"]
    # Pedido de ajuste ainda sem decisão: trava o fechamento do ponto e aparece com caminho na entrega.
    r = client.post("/api/v1/workforce/me/adjustments", headers=ctb["hp"], json={
        "day": "2026-12-17", "kind": "corrigir_marcacao", "punch_kind": "entrada", "minute": 360,
        "reason": "Celular sem internet na entrada", "client_request_id": "painel-ajuste-1",
    })
    assert r.status_code == 201, r.text
    pedido = r.json()["id"]
    antes = _loja(_ind(client, h["admin"]), "Loja A1")["current"]["totals"]
    assert antes["pending_days"] > 0 and 1 <= antes["people_pending"] <= 4
    _resolve_pendencias(client, ctb)
    m = client.get(f"{ctb['url']}/months/{MES}", headers=ctb["h"]).json()
    assert not m["can_close"] and any("pedido(s) de ajuste" in b for b in m["blockers"])
    fecha = {"month": MES, "client_request_id": "painel-fecha-0"}
    assert client.post(f"{ctb['url']}/closings", json=fecha, headers=ctb["h"]).status_code == 422
    avisos = _ver(client, ctb)["warnings"]
    aviso = next(a for a in avisos if "pedido de ajuste" in a["message"])
    assert aviso["link"]["destino"] == "ponto_ocorrencias"
    painel = client.get(f"{API}/dashboard", params={"month": MES}, headers=h["admin"]).json()
    assert any(b["link"] and b["link"]["destino"] == "ponto_ocorrencias" for b in painel["blockers"])

    # Mês aberto: números parciais, apurados na hora; a tendência traz 6 meses, sem número nos não fechados.
    d = _ind(client, h["admin"])
    a1 = _loja(d, "Loja A1")
    assert a1["current"]["state"] == "aberto" and a1["current"]["totals"]["people"] == 4
    assert a1["adjustments_pending"] == 1
    assert [t["month"] for t in a1["trend"]] == ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", MES]
    assert all(t["totals"] is None and t["state"] == "aberto" for t in a1["trend"][:-1])
    assert _loja(d, "Loja A2")["current"]["totals"]["people"] == 0
    assert d["total"]["state"] == "aberto"

    # Decidido o pedido, o ponto fecha; os indicadores passam a usar a versão fechada.
    r = client.post(f"/api/v1/workforce/adjustments/{pedido}/decide",
                    json={"approve": False, "note": "Entrada já corrigida"}, headers=h["ger"])
    assert r.status_code == 200, r.text
    _fecha_ponto(client, ctb)
    mes_ponto = client.get(f"{ctb['url']}/months/{MES}", headers=ctb["h"]).json()
    d = _ind(client, h["admin"])
    a1 = _loja(d, "Loja A1")
    assert a1["current"]["state"] == "fechado" and a1["current"]["version"] == 1
    assert a1["adjustments_pending"] == 0
    t = a1["current"]["totals"]
    for campo in ("worked_minutes", "extra_minutes", "special_minutes", "night_minutes", "balance_minutes",
                  "faltas_em_analise", "faltas_injustificadas", "atrasos"):
        assert t[campo] == mes_ponto["totals"][campo], campo
    assert t["faltas_em_analise"] == 15 and t["people_pending"] == 0
    # Total da organização soma as lojas.
    assert d["total"]["totals"]["people"] == 4 and d["total"]["totals"]["faltas_em_analise"] == 15
    assert d["total"]["totals"]["worked_minutes"] == sum(
        s["current"]["totals"]["worked_minutes"] for s in d["stores"]
    )
    # Só quantidades: nenhum nome de pessoa na resposta.
    assert "Pessoa" not in client.get(IND, params={"month": MES}, headers=h["ctb"]).text


def test_indicadores_respeitam_perfil_loja_e_organizacao(client, ctb):  # noqa: F811
    h = ctb["hh"]
    # Contabilidade e auditor leem; operador não.
    assert [s["store_name"] for s in _ind(client, h["ctb"])["stores"]] == ["Loja A1", "Loja A2"]
    assert _ind(client, h["aud"])["month"] == MES
    assert client.get(IND, headers=ctb["hp"]).status_code == 403
    # Contabilidade liberada só para a A2 vê só a A2; outra organização não vê as lojas da A.
    assert [s["store_name"] for s in _ind(client, auth(client, "contab.a2@a.com"))["stores"]] == ["Loja A2"]
    assert "Loja A1" not in [s["store_name"] for s in _ind(client, h["b"])["stores"]]
    # Mês que ainda não começou.
    d = _ind(client, h["admin"], "2027-03")
    assert {s["current"]["state"] for s in d["stores"]} == {"nao_iniciado"}
    assert d["total"]["totals"] is None
    # Sem mês: o mês atual da loja.
    relogio_atual = client.get(IND, headers=h["admin"]).json()["month"]
    assert relogio_atual == "2027-01"
