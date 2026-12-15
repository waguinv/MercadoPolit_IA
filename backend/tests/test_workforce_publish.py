"""Etapa 6.3: motor de geração, histórico (transição 6x1 → 5x2), publicação, revisões, mural e minha escala.

Só dados fictícios ("Pessoa 0", "Pessoa 1"...).
"""

import uuid
from datetime import date, timedelta

from app.models import Role
from app.services import workforce as base
from app.services import workforce_check as wc
from app.services import workforce_engine as we
from app.services import workforce_rules as wr
from tests.conftest import auth, make_user
from tests.test_workforce_schedule import _put, esc  # noqa: F401  (fixture reaproveitada)

CLT = {r.key: r.default for r in wr.CATALOG}
D0 = date(2026, 12, 16)  # quarta-feira
CAIXA = uuid.uuid4()
A = we.Shift(uuid.uuid4(), "A", 360, 948, 60, 600)  # 06:00–15:48
F = we.Shift(uuid.uuid4(), "F", 732, 1320, 60, 960)  # 12:12–22:00
NATAL = {date(2026, 12, 25): "Natal"}
VESPERA = {date(2026, 12, 24): (1260, "Convenção, cláusula de teste")}


def pessoa(inicio=date(2026, 1, 1)):
    return wc.Person(uuid.uuid4(), CAIXA, set(), [wc.Contract(inicio, None, "5x2", 2640)])


def hist(p, dias_folga=(), dias=14, turno=A):
    """Histórico de 14 dias antes de D0: trabalha em todos, menos nos dias (1 = véspera) de folga."""
    out = []
    for k in range(1, dias + 1):
        d = D0 - timedelta(days=k)
        if k in dias_folga:
            out.append(wc.Cell(p.id, d, "folga"))
        else:
            out.append(
                wc.Cell(p.id, d, "turno", CAIXA, turno.start, turno.end, 60, turno.break_start, turno.code)
            )
    return out


def gerar(pessoas, fim, historico, fixos=(), demandas=None, **kw):
    dem = demandas if demandas is not None else [wc.Demand(CAIXA, 127, None, 360, 1320, 1)]
    return we.generate(
        D0,
        fim,
        2,
        pessoas,
        [A, F],
        {CAIXA},
        dem,
        NATAL,
        VESPERA,
        lambda d: CLT,
        historico,
        list(fixos),
        time_limit_s=10,
        **kw,
    )


def validar(pessoas, res, fim, historico, demandas=None):
    dem = demandas if demandas is not None else [wc.Demand(CAIXA, 127, None, 360, 1320, 1)]
    return wc.validate(D0, fim, 2, pessoas, res.cells, dem, NATAL, VESPERA, lambda d: CLT, historico)


def de(res, p):
    return {c.day: c for c in res.cells if c.employee_id == p.id}


# ---------- motor (funções puras) ----------


def test_motor_gera_escala_que_o_validador_aprova_e_conta_a_cobertura_igual():
    pessoas = [pessoa() for _ in range(4)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    fim = D0 + timedelta(days=13)
    res = gerar(pessoas, fim, historico)
    assert res.status == "otima", res.message
    rep = validar(pessoas, res, fim, historico)
    assert rep.blocking == [], [i.message for i in rep.blocking]
    assert res.uncovered_minutes == sum(g.minutes for g in rep.gaps)
    for p in pessoas:
        g = de(res, p)
        assert len(g) == 14  # todo dia com turno ou folga
        assert g[date(2026, 12, 25)].kind == "folga"  # Natal sem convenção
        c24 = g[date(2026, 12, 24)]
        assert c24.kind == "folga" or c24.start + c24.span <= 1260  # saída até 21h em 24/12
        for semana in (wc.periodo(D0, D0 + timedelta(days=6)), wc.periodo(D0 + timedelta(days=7), fim)):
            assert sum(g[d].kind == "turno" for d in semana) <= 5


def test_domingo_alternado_conta_o_domingo_de_antes_do_periodo():
    trabalhou, folgou = pessoa(), pessoa()
    # 06/12 (k 10) de folga: só a regra quinzenal (não a de 3 semanas) obriga a folga em 20/12.
    historico = hist(trabalhou, dias_folga=(1, 2, 8, 9, 10)) + hist(
        folgou, dias_folga=(1, 3, 8, 9)
    )  # 13/12 = k 3
    dom = [wc.Demand(CAIXA, 1 << 6, None, 360, 948, 2)]  # só domingo, abertura, 2 pessoas
    res = gerar([trabalhou, folgou], D0 + timedelta(days=6), historico, demandas=dom)
    assert res.ok
    domingo = date(2026, 12, 20)
    assert de(res, trabalhou)[domingo].kind == "folga"  # trabalhou em 13/12: folga obrigatória em 20/12
    assert de(res, folgou)[domingo].kind == "turno"  # quem folgou em 13/12 cobre
    # Falta 1 pessoa no domingo inteiro (a regra vale mais que a cobertura) e a 2ª no intervalo.
    assert res.uncovered_minutes == (948 - 360) + 60


def test_motor_nao_passa_dos_dias_do_regime_mesmo_com_falta_de_gente():
    p = pessoa()
    historico = hist(p, dias_folga=(1, 2, 8, 9))
    res = gerar([p], D0 + timedelta(days=6), historico)
    assert res.ok and sum(c.kind == "turno" for c in res.cells) == 5  # 5x2: 5 dias, mesmo faltando gente


def test_descanso_conta_a_saida_do_ultimo_dia_do_historico():
    p = pessoa()
    historico = hist(p, dias_folga=(2, 3, 9, 10), turno=F)  # véspera: saída às 22h
    so_abertura = [wc.Demand(CAIXA, 127, None, 360, 948, 1)]
    res = gerar([p], D0 + timedelta(days=6), historico, demandas=so_abertura)
    assert res.ok
    primeiro = de(res, p)[D0]
    assert not (primeiro.kind == "turno" and primeiro.start == 360)  # 22h → 06h = 8h de descanso


def test_dias_seguidos_contam_o_historico():
    p = pessoa()
    historico = hist(p, dias_folga=(7, 8, 14))  # trabalhou os 6 dias antes de D0
    res = gerar([p], D0 + timedelta(days=6), historico)
    assert res.ok and de(res, p)[D0].kind == "folga"


def test_celulas_mantidas_ficam_e_impossivel_nao_devolve_escala():
    p = pessoa()
    historico = hist(p, dias_folga=(1, 2, 8, 9))
    fixa = wc.Cell(p.id, D0 + timedelta(days=1), "turno", CAIXA, F.start, F.end, 60, F.break_start, "F")
    res = gerar([p], D0 + timedelta(days=6), historico, fixos=[fixa])
    assert res.ok and de(res, p)[fixa.day].shift_code == "F"
    sete = [wc.Cell(p.id, D0 + timedelta(days=i), "turno", CAIXA, 360, 948, 60, 600, "A") for i in range(7)]
    res = gerar([p], D0 + timedelta(days=6), historico, fixos=sete)
    assert res.status == "impossivel" and res.cells == [] and "Nada foi alterado" in res.message


def test_historico_incompleto_vira_conflito_obrigatorio_so_com_vinculo():
    antiga, nova = pessoa(), pessoa(inicio=D0 - timedelta(days=3))
    rep = wc.validate(
        D0,
        D0,
        2,
        [antiga, nova],
        [wc.Cell(antiga.id, D0, "folga"), wc.Cell(nova.id, D0, "folga")],
        [],
        {},
        {},
        lambda d: CLT,
        [],
    )
    falta = {i.employee_id: i.message for i in rep.blocking if i.rule == "historico_incompleto"}
    assert "Faltam 14 dia(s)" in falta[antiga.id] and "Faltam 3 dia(s)" in falta[nova.id]


# ---------- API ----------


def _hist_changes(esc):  # noqa: F811
    """Histórico de 02/12 a 15/12 das duas pessoas com vínculo antes de 16/12."""
    out = []
    for emp in esc["p"][:2]:
        for k in range(1, 15):
            d = (D0 - timedelta(days=k)).isoformat()
            if k in (1, 2, 8, 9):
                out.append({"employee_id": emp, "day": d, "kind": "folga"})
            else:
                out.append({"employee_id": emp, "day": d, "kind": "turno", "shift_id": esc["A"]})
    return out


def _grid(client, esc, h=None):  # noqa: F811
    return client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=h or esc["h"]).json()


def _post(client, esc, acao, body, h=None):  # noqa: F811
    return client.post(
        f"/api/v1/workforce/schedules/{esc['esc']['id']}/{acao}", json=body, headers=h or esc["h"]
    )


def _pronta(client, esc):  # noqa: F811
    """Cobertura, histórico e escala gerada: pronta para publicar."""
    r = client.post(
        f"{esc['url']}/demands",
        headers=esc["h"],
        json={
            "sector_id": esc["caixa"],
            "weekdays": 127,
            "start_minute": 360,
            "end_minute": 1320,
            "min_people": 1,
        },
    )
    assert r.status_code == 201, r.text
    r = _put(client, esc, _hist_changes(esc))
    assert r.status_code == 200, r.text
    v = r.json()["schedule"]["version"]
    r = _post(client, esc, "generate", {"version": v, "time_limit_s": 10})
    assert r.status_code == 200 and r.json()["status"] == "otima", r.text
    return r.json()["grid"]


def test_historico_pela_grade_e_geracao_com_desfazer(client, esc):  # noqa: F811
    g = _grid(client, esc)
    assert len(g["history_days"]) == 14 and g["history_days"][0]["day"] == "2026-12-02"
    assert any(i["rule"] == "historico_incompleto" for i in g["report"]["issues"])
    g = _pronta(client, esc)
    assert len(g["history"]) == 28 and not any(c["locked"] for c in g["history"])
    assert g["report"]["blocking"] == 0, [i["message"] for i in g["report"]["issues"]]
    assert g["can_undo"] and g["generation"]["status"] == "otima"
    assert len(g["cells"]) == 7 + 7 + 3  # a terceira pessoa só tem vínculo a partir de 20/12
    r = _post(client, esc, "undo", {"version": g["schedule"]["version"]})
    assert r.status_code == 200 and r.json()["cells"] == [] and not r.json()["can_undo"]
    assert _post(client, esc, "undo", {"version": r.json()["schedule"]["version"]}).status_code == 409


def test_geracao_sem_historico_simula_mas_nao_publica(client, esc):  # noqa: F811
    r = _post(client, esc, "generate", {"version": 1, "time_limit_s": 5})
    assert r.status_code == 200 and r.json()["status"] in ("otima", "viavel")
    g = r.json()["grid"]
    r = _post(
        client, esc, "publish", {"version": g["schedule"]["version"], "alert_decision": "Teste de decisão"}
    )
    assert r.status_code == 422 and "histórico" in r.json()["detail"]
    assert _grid(client, esc)["schedule"]["status"] == "rascunho"


def test_geracao_impossivel_nao_altera_nada(client, esc):  # noqa: F811
    sete = [
        {
            "employee_id": esc["p"][0],
            "day": (D0 + timedelta(days=i)).isoformat(),
            "kind": "turno",
            "shift_id": esc["A"],
        }
        for i in range(7)
    ]
    v = _put(client, esc, _hist_changes(esc) + sete).json()["schedule"]["version"]
    r = _post(client, esc, "generate", {"version": v, "keep_filled": True, "time_limit_s": 5})
    assert r.status_code == 200 and r.json()["status"] == "impossivel"
    g = r.json()["grid"]
    assert g["schedule"]["version"] == v and len(g["cells"]) == 7 and not g["can_undo"]


def test_publicar_exige_decisao_motivo_e_versao_e_revisao_fica_imutavel(client, esc):  # noqa: F811
    g = _pronta(client, esc)
    v = g["schedule"]["version"]
    assert g["report"]["gaps"], "o intervalo da abertura deixa lacuna: precisa de decisão registrada"
    r = _post(client, esc, "publish", {"version": v})
    assert r.status_code == 422 and "decisão" in r.json()["detail"]
    assert (
        _post(client, esc, "publish", {"version": v - 1, "alert_decision": "Aceito as lacunas"}).status_code
        == 409
    )
    r = _post(client, esc, "publish", {"version": v, "alert_decision": "Aceito as lacunas do intervalo"})
    assert r.status_code == 200 and r.json()["number"] == 1, r.text
    g = _grid(client, esc)
    assert g["schedule"]["status"] == "publicada" and g["revision"] == 1
    v = g["schedule"]["version"]
    r = _post(
        client, esc, "publish", {"version": v, "alert_decision": "De novo", "reason": "Publicar de novo"}
    )
    assert r.status_code == 409 and "Corrigir" in r.json()["detail"]
    mudanca = [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "folga"}]
    assert _put(client, esc, mudanca, version=v).status_code == 409  # publicada não muda
    assert _post(client, esc, "generate", {"version": v}).status_code == 409

    g = _post(client, esc, "reopen", {"version": v}).json()
    assert g["schedule"]["status"] == "em_correcao"
    antes = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural", headers=esc["h"]).json()
    atual = next(c for c in g["cells"] if c["employee_id"] == esc["p"][0] and c["kind"] == "turno")
    esperado = "folga"
    r = _put(
        client,
        esc,
        [{"employee_id": esc["p"][0], "day": atual["day"], "kind": "folga"}],
        version=g["schedule"]["version"],
    )
    v = r.json()["schedule"]["version"]
    rev = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/revisions", headers=esc["h"]).json()
    assert len(rev["changes"]) == 1 and rev["changes"][0]["after"].startswith(esperado)
    r = _post(client, esc, "publish", {"version": v, "alert_decision": "Aceito as lacunas do intervalo"})
    assert r.status_code == 422 and "motivo" in r.json()["detail"]
    r = _post(
        client,
        esc,
        "publish",
        {
            "version": v,
            "alert_decision": "Aceito as lacunas do intervalo",
            "reason": "Troca pedida pela pessoa",
        },
    )
    assert r.status_code == 200 and r.json()["number"] == 2
    rev = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/revisions", headers=esc["h"]).json()
    assert [x["number"] for x in rev["revisions"]] == [2, 1] and rev["changes"] == []
    um = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural?versao=1", headers=esc["h"]).json()
    dois = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural", headers=esc["h"]).json()
    assert um == antes and um["revision"] == 1 and dois["revision"] == 2  # a revisão 1 ficou como estava
    assert um["sectors"][0]["people"] != dois["sectors"][0]["people"]


def test_descartar_correcao_volta_a_revisao_publicada(client, esc):  # noqa: F811
    g = _pronta(client, esc)
    _post(
        client, esc, "publish", {"version": g["schedule"]["version"], "alert_decision": "Aceito as lacunas"}
    )
    publicada = _grid(client, esc)["cells"]
    g = _post(client, esc, "reopen", {"version": _grid(client, esc)["schedule"]["version"]}).json()
    v = _put(
        client,
        esc,
        [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "vazio"}],
        version=g["schedule"]["version"],
    ).json()["schedule"]["version"]
    g = _post(client, esc, "discard", {"version": v}).json()
    assert g["schedule"]["status"] == "publicada"
    assert [(c["employee_id"], c["day"], c["kind"], c["shift_code"]) for c in g["cells"]] == [
        (c["employee_id"], c["day"], c["kind"], c["shift_code"]) for c in publicada
    ]


def test_escala_sobreposta_nao_publica_e_historico_publicado_fica_fixo(client, esc):  # noqa: F811
    g = _pronta(client, esc)
    _post(
        client, esc, "publish", {"version": g["schedule"]["version"], "alert_decision": "Aceito as lacunas"}
    )
    url = esc["url"]
    sobre = client.post(
        f"{url}/schedules",
        headers=esc["h"],
        json={"client_request_id": "req-escala-002", "starts_on": "2026-12-20", "ends_on": "2026-12-26"},
    ).json()
    cel = [{"employee_id": esc["p"][2], "day": "2026-12-20", "kind": "folga"}]
    client.put(
        f"/api/v1/workforce/schedules/{sobre['id']}/cells",
        headers=esc["h"],
        json={"version": 1, "changes": cel},
    )
    r = client.post(
        f"/api/v1/workforce/schedules/{sobre['id']}/publish",
        headers=esc["h"],
        json={"version": 2, "alert_decision": "Teste de sobreposição"},
    )
    assert r.status_code == 409 and "Já existe escala publicada" in r.json()["detail"]
    seguinte = client.post(
        f"{url}/schedules",
        headers=esc["h"],
        json={"client_request_id": "req-escala-003", "starts_on": "2026-12-23", "ends_on": "2026-12-29"},
    ).json()
    g2 = client.get(f"/api/v1/workforce/schedules/{seguinte['id']}", headers=esc["h"]).json()
    travados = {(c["employee_id"], c["day"]) for c in g2["history"] if c["locked"]}
    assert (esc["p"][0], "2026-12-22") in travados  # vem da escala publicada
    r = client.put(
        f"/api/v1/workforce/schedules/{seguinte['id']}/cells",
        headers=esc["h"],
        json={"version": 1, "changes": [{"employee_id": esc["p"][0], "day": "2026-12-22", "kind": "folga"}]},
    )
    assert r.status_code == 422 and "publicada" in r.json()["detail"]


def test_mural_so_tem_nome_turno_e_folga(client, esc):  # noqa: F811
    g = _pronta(client, esc)
    m = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural", headers=esc["h"]).json()
    assert m["draft"] and m["revision"] is None  # ainda não publicada: rascunho marcado
    _post(
        client, esc, "publish", {"version": g["schedule"]["version"], "alert_decision": "Aceito as lacunas"}
    )
    m = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural", headers=esc["h"]).json()
    assert not m["draft"] and m["revision"] == 1
    assert {p["name"] for p in m["sectors"][0]["people"]} == {"Pessoa 0", "Pessoa 1", "Pessoa 2"}
    texto = str(m)
    assert "Operador" not in texto and "employee_id" not in texto and "2640" not in texto
    assert [x["code"] for x in m["legend"]] <= ["A", "F"]
    assert (
        client.get(
            f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural?versao=9", headers=esc["h"]
        ).status_code
        == 404
    )


def test_minha_escala_mostra_so_a_escala_publicada_da_propria_pessoa(client, esc, world, db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(base, "store_today", lambda store: date(2026, 12, 15))
    make_user(db, world["org_a"], "pessoa0@a.com", Role.OPERATOR)
    make_user(db, world["org_a"], "pessoa1@a.com", Role.OPERATOR)
    hp = auth(client, "pessoa0@a.com")
    assert client.get("/api/v1/workforce/me/schedule", headers=hp).json() == {
        "linked": False,
        "full_name": None,
        "store_name": None,
        "today": None,
        "days": [],
    }
    users = {u["email"]: u["id"] for u in client.get("/api/v1/users", headers=esc["h"]).json()}
    link = f"/api/v1/workforce/employees/{esc['p'][0]}/user"
    gerente = auth(client, "gerente.a1@a.com")
    assert client.put(link, json={"user_id": users["pessoa0@a.com"]}, headers=gerente).status_code == 403
    r = client.put(link, json={"user_id": users["pessoa0@a.com"]}, headers=esc["h"])
    assert r.status_code == 200 and r.json()["user_id"] == users["pessoa0@a.com"]
    outro = f"/api/v1/workforce/employees/{esc['p'][1]}/user"
    assert client.put(outro, json={"user_id": users["pessoa0@a.com"]}, headers=esc["h"]).status_code == 409
    estranho = auth(client, "admin@b.com")
    assert client.put(link, json={"user_id": None}, headers=estranho).status_code == 404
    assert client.put(outro, json={"user_id": str(uuid.uuid4())}, headers=esc["h"]).status_code == 404
    de_outra_empresa = str(world["admin_b"].id)
    assert client.put(outro, json={"user_id": de_outra_empresa}, headers=esc["h"]).status_code == 404

    me = client.get("/api/v1/workforce/me/schedule", headers=hp).json()
    assert me["linked"] and me["full_name"] == "Pessoa 0" and me["days"] == []  # rascunho não aparece
    g = _pronta(client, esc)
    _post(
        client, esc, "publish", {"version": g["schedule"]["version"], "alert_decision": "Aceito as lacunas"}
    )
    me = client.get("/api/v1/workforce/me/schedule", headers=hp).json()
    assert len(me["days"]) == 7 and me["today"] == "2026-12-15" and {d["revision"] for d in me["days"]} == {1}
    minhas = {(c["day"], c["kind"]) for c in g["cells"] if c["employee_id"] == esc["p"][0]}
    assert {(d["day"], d["kind"]) for d in me["days"]} == minhas
    # Operador não vê a escala da loja, só a própria.
    assert client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=hp).status_code == 403


def test_isolamento_e_permissoes_da_publicacao(client, esc, world, db):  # noqa: F811
    g = _pronta(client, esc)
    v = g["schedule"]["version"]
    auditor = auth(client, "auditor@a.com")
    corpo = {"version": v, "alert_decision": "Aceito as lacunas"}
    assert _post(client, esc, "publish", corpo, auditor).status_code == 403
    assert _post(client, esc, "generate", {"version": v}, auditor).status_code == 403
    assert (
        client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/revisions", headers=auditor).status_code
        == 200
    )
    estranho = auth(client, "admin@b.com")
    assert _post(client, esc, "publish", corpo, estranho).status_code == 404
    assert _post(client, esc, "generate", {"version": v}, estranho).status_code == 404
    assert (
        client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural", headers=estranho).status_code
        == 404
    )
    # Gerente restrito à outra loja não enxerga esta escala.
    make_user(db, world["org_a"], "gerente.a2@a.com", Role.MANAGER, world["store_a2"])
    g2 = auth(client, "gerente.a2@a.com")
    assert _post(client, esc, "publish", corpo, g2).status_code == 404
    assert client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}/mural", headers=g2).status_code == 404
    gerente = auth(client, "gerente.a1@a.com")
    assert _post(client, esc, "publish", corpo, gerente).status_code == 200
