"""Botão do arquivo do Domínio (base da etapa 7.2): mostra o que falta e nunca gera arquivo sem o layout oficial.

Só dados fictícios. Reaproveita a competência 12/2026 da fixture `ctb`.
"""

from app.services import accounting as svc
from tests.test_accounting import API, _fecha_ponto, ctb  # noqa: F401  (fixture reaproveitada)
from tests.test_workforce_attendance import ponto, relogio  # noqa: F401
from tests.test_workforce_schedule import esc  # noqa: F401
from tests.test_workforce_timesheet import _resolve_pendencias


def _itens(client, c, quem="admin", entrega=None):
    r = client.get(f"{API}/deliveries/{entrega or c['a1']}/dominio", headers=c["hh"][quem])
    assert r.status_code == 200, r.text
    return r.json()


def test_botao_do_dominio_lista_o_que_falta_e_nao_gera_sem_layout(client, ctb, world):  # noqa: F811
    h = ctb["hh"]
    d = _itens(client, ctb)
    assert d["layout_installed"] is False and d["can_generate"] is False
    por = {i["label"]: i for i in d["items"]}
    assert not por["Layout oficial do Domínio"]["ok"]
    assert (
        not por["Ponto do mês fechado"]["ok"]
        and por["Ponto do mês fechado"]["link"]["destino"] == "ponto_fechamento"
    )
    assert not por["Código da empresa no Domínio"]["ok"]
    assert not por["Código de cada pessoa da equipe"]["ok"] and not por["Códigos das rubricas"]["ok"]
    assert "4 pessoas sem código" in por["Código de cada pessoa da equipe"]["message"]
    assert "Hora extra 50%" in por["Códigos das rubricas"]["message"]
    corpo = {"client_request_id": "dominio-gerar-1"}
    r = client.post(f"{API}/deliveries/{ctb['a1']}/dominio", json=corpo, headers=h["ger"])
    assert r.status_code == 409 and "layout oficial do domínio" in r.json()["detail"]

    # Com tudo resolvido, menos o layout, o botão continua só explicando: nenhum arquivo é inventado.
    _resolve_pendencias(client, ctb)
    _fecha_ponto(client, ctb)
    a1 = str(world["store_a1"].id)
    assert (
        client.put(
            f"{API}/mappings", json={"kind": "empresa", "key": a1, "code": "123"}, headers=h["admin"]
        ).status_code
        == 200
    )
    m = client.get(f"{API}/mappings", headers=h["admin"]).json()
    for n, e in enumerate(p for p in m["employees"] if p["store_name"] == "Loja A1"):
        assert (
            client.put(
                f"{API}/mappings",
                json={"kind": "empregado", "key": e["employee_id"], "code": str(10 + n)},
                headers=h["admin"],
            ).status_code
            == 200
        )
    for n, (k, _) in enumerate(svc.RUBRICAS):
        assert (
            client.put(
                f"{API}/mappings",
                json={"kind": "rubrica", "key": k, "code": str(100 + n), "unit": "horas_hhmm"},
                headers=h["admin"],
            ).status_code
            == 200
        )
    d = _itens(client, ctb)
    assert [i["ok"] for i in d["items"]] == [False, True, True, True, True]
    r = client.post(f"{API}/deliveries/{ctb['a1']}/dominio", json=corpo, headers=h["admin"])
    assert r.status_code == 409 and "Falta: layout oficial" in r.json()["detail"]
    assert all(
        f["kind"] != "dominio"
        for f in client.get(f"{API}/deliveries/{ctb['a1']}", headers=h["admin"]).json()["files"]
    )


def test_botao_do_dominio_respeita_perfis_e_isolamento(client, ctb):  # noqa: F811
    h = ctb["hh"]
    corpo = {"client_request_id": "dominio-gerar-2"}
    # Contabilidade e auditor veem o que falta, mas não geram; outra organização não enxerga.
    assert _itens(client, ctb, "ctb")["can_generate"] is False
    assert _itens(client, ctb, "aud")["can_generate"] is False
    for quem in ("ctb", "aud"):
        assert (
            client.post(f"{API}/deliveries/{ctb['a1']}/dominio", json=corpo, headers=h[quem]).status_code
            == 403
        )
    assert client.get(f"{API}/deliveries/{ctb['a1']}/dominio", headers=h["b"]).status_code == 404
    assert client.post(f"{API}/deliveries/{ctb['a1']}/dominio", json=corpo, headers=h["b"]).status_code == 404
    # Loja sem equipe: o item das pessoas avisa que não há ninguém.
    a2 = {i["label"]: i for i in _itens(client, ctb, entrega=ctb["a2"])["items"]}
    assert a2["Código de cada pessoa da equipe"]["message"].startswith("Nenhuma pessoa ativa")
