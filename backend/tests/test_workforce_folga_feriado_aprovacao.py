"""Folga do feriado trabalhado: mínimo de dias depois do feriado, aprovação do gerente e banco de feriados.

Dados fictícios.
"""

from datetime import date, timedelta

from app.models.user import Role
from app.services import workforce_check as wc
from tests.conftest import auth, make_user
from tests.test_workforce_feriado_banco import LIBERA_FERIADO, NATAL_DIA, _gerar
from tests.test_workforce_publish import CAIXA, CLT, D0, NATAL, VESPERA, A, _hist_changes, de, hist, pessoa
from tests.test_workforce_schedule import _put, esc  # noqa: F401  (fixture reaproveitada)

MINIMO = {**LIBERA_FERIADO, "folga_feriado_dias_minimos": 15}
FIM = D0 + timedelta(days=34)  # 16/12 a 19/01


def test_padrao_sem_minimo_e_sem_aprovacao():
    assert CLT["folga_feriado_dias_minimos"] == 0 and CLT["folga_feriado_exige_aprovacao"] is False


def test_motor_so_da_a_folga_do_feriado_depois_de_15_dias():
    pessoas = [pessoa() for _ in range(3)]
    historico = [c for p in pessoas for c in hist(p, dias_folga=(1, 2, 8, 9))]
    res = _gerar(pessoas, FIM, historico, regras=MINIMO)
    assert res.ok, res.message
    ff = [d for p in pessoas for d, c in de(res, p).items() if c.kind == "compensa"]
    assert ff, "alguém trabalhou no Natal e devia ganhar a folga"
    assert all(d >= NATAL_DIA + timedelta(days=15) for d in ff), ff


def _grade(p, dia_ff, aprovada=False):
    cells = []
    for k in range(35):
        d = D0 + timedelta(days=k)
        if d == dia_ff:
            cells.append(wc.Cell(p.id, d, "compensa", approved=aprovada))
        elif d.weekday() in (0, 1):
            cells.append(wc.Cell(p.id, d, "folga"))
        else:
            cells.append(wc.Cell(p.id, d, "turno", CAIXA, A.start, A.end, 60, A.break_start, A.code))
    return cells


def _regras(p, cells, regras):
    rep = wc.validate(D0, FIM, 2, [p], cells, [], NATAL, VESPERA, lambda d: regras, hist(p, dias_folga=(1, 2, 8, 9)))
    return {i.rule for i in rep.issues}


def test_validador_bloqueia_folga_antes_de_15_dias_do_feriado():
    p = pessoa()
    cedo, depois = date(2027, 1, 6), date(2027, 1, 13)  # 12 e 19 dias depois do Natal
    assert "folga_feriado_dias_minimos" in _regras(p, _grade(p, cedo), MINIMO)
    assert "folga_feriado_dias_minimos" not in _regras(p, _grade(p, depois), MINIMO)
    assert "folga_feriado_dias_minimos" not in _regras(p, _grade(p, cedo), LIBERA_FERIADO)


def test_folga_aguardando_aprovacao_nao_trava_a_escala():
    # Pedido do dono: a aprovação não depende da publicação; o gerente aprova ou troca o dia depois.
    p = pessoa()
    regras = {**LIBERA_FERIADO, "folga_feriado_exige_aprovacao": True}
    assert "folga_feriado_exige_aprovacao" not in _regras(p, _grade(p, date(2027, 1, 13)), regras)


def _regra(client, esc, key, value):  # noqa: F811
    r = client.post("/api/v1/workforce/rules", headers=esc["h"], json={
        "key": key, "value": value, "store_id": str(esc["sid"]), "origin": "empresa",
        "reference": "Combinado de teste", "valid_from": "2026-12-01"})
    assert r.status_code in (200, 201), r.text


def _review(client, esc, body, h):  # noqa: F811
    return client.post(f"/api/v1/workforce/schedules/{esc['esc']['id']}/holiday-offs/review", json=body, headers=h)


def _celula(g, emp, dia):
    return next((c for c in g["cells"] if c["employee_id"] == emp and c["day"] == dia), None)


def test_gerente_aprova_ou_recusa_a_folga_do_feriado(client, esc, world, db):  # noqa: F811
    make_user(db, world["org_a"], "rh@a.com", Role.HR)
    rh, gerente = auth(client, "rh@a.com"), auth(client, "gerente.a1@a.com")
    _regra(client, esc, "folga_feriado_exige_aprovacao", True)
    p0, p1 = esc["p"][0], esc["p"][1]
    ff = [{"employee_id": p, "day": "2026-12-17", "kind": "compensa"} for p in (p0, p1)]
    r = _put(client, esc, ff, headers=rh)  # o RH marca: fica aguardando o gerente
    assert r.status_code == 200, r.text
    g = r.json()
    assert _celula(g, p0, "2026-12-17")["approved"] is False
    assert g["holiday_off_approval"] is True
    v = g["schedule"]["version"]
    corpo = {"version": v, "approve": [{"employee_id": p0, "day": "2026-12-17"}],
             "reject": [{"employee_id": p1, "day": "2026-12-17"}]}
    assert _review(client, esc, corpo, rh).status_code == 409  # o RH não aprova
    assert _review(client, esc, corpo, auth(client, "auditor@a.com")).status_code == 403
    assert _review(client, esc, corpo, auth(client, "admin@b.com")).status_code == 404
    assert _review(client, esc, {**corpo, "version": v - 1}, gerente).status_code == 409
    r = _review(client, esc, corpo, gerente)
    assert r.status_code == 200, r.text
    g = r.json()
    assert _celula(g, p0, "2026-12-17")["approved"] is True
    assert _celula(g, p1, "2026-12-17") is None  # recusada: o dia volta a ficar em branco
    # Marcar de novo a mesma folga mantém a aprovação; trocar e voltar perde.
    v = g["schedule"]["version"]
    g = _put(client, esc, ff[:1], version=v, headers=rh).json()
    assert _celula(g, p0, "2026-12-17")["approved"] is True
    g = _put(client, esc, [{**ff[0], "kind": "folga"}], version=g["schedule"]["version"], headers=rh).json()
    g = _put(client, esc, ff[:1], version=g["schedule"]["version"], headers=rh).json()
    assert _celula(g, p0, "2026-12-17")["approved"] is False
    # Marcada pelo gerente já sai aprovada.
    g = _put(client, esc, ff[1:], version=g["schedule"]["version"], headers=gerente).json()
    assert _celula(g, p1, "2026-12-17")["approved"] is True


def _publica_semana_do_feriado(client, esc, ff_p0=False, h=None):  # noqa: F811
    """Feriado em 18/12, que p0 trabalha; escala publicada. Com ff_p0, a folga de p0 em 20/12 é a do feriado."""
    h, url = h or esc["h"], esc["url"]
    r = client.post(f"{url}/holidays", headers=esc["h"], json={"day": "2026-12-18", "name": "Feriado da cidade",
                                                               "scope": "municipal"})
    assert r.status_code == 201, r.text
    _regra(client, esc, "feriado_exige_autorizacao", False)
    p0, p1, p2 = esc["p"]
    mudancas = [{"employee_id": p2, "day": "2026-12-20", "kind": "folga"}] + [
        {"employee_id": p2, "day": d, "kind": "turno", "shift_id": esc["A"]} for d in ("2026-12-21", "2026-12-22")
    ]
    for k in range(7):
        d = (D0 + timedelta(days=k)).isoformat()
        for p in (p0, p1):
            folga = (p == p0 and k in (3, 4)) or (p == p1 and k in (2, 4))  # p0 trabalha no feriado (18/12)
            tipo = "compensa" if ff_p0 and p == p0 and k == 4 else "folga"
            mudancas.append({"employee_id": p, "day": d, "kind": tipo} if folga
                            else {"employee_id": p, "day": d, "kind": "turno", "shift_id": esc["A"]})
    r = _put(client, esc, mudancas, headers=h)
    r = _put(client, esc, _hist_changes(esc), version=r.json()["schedule"]["version"], headers=h)
    r = client.post(f"/api/v1/workforce/schedules/{esc['esc']['id']}/publish", headers=esc["h"],
                    json={"version": r.json()["schedule"]["version"], "alert_decision": "Teste do banco"})
    assert r.status_code == 200, r.text
    return r.json()


def test_banco_de_feriados_em_horas(client, esc):  # noqa: F811
    h, url = esc["h"], esc["url"]
    p0, p1, p2 = esc["p"]
    _publica_semana_do_feriado(client, esc)
    seguinte = client.post(f"{url}/schedules", headers=h, json={
        "client_request_id": "req-escala-banco", "starts_on": "2026-12-23", "ends_on": "2026-12-29"}).json()
    # Rascunho: p0 tira a folga do feriado; p1 tira uma sem ter trabalhado feriado (fica devendo).
    r = client.put(f"/api/v1/workforce/schedules/{seguinte['id']}/cells", headers=h, json={
        "version": seguinte["version"], "changes": [
            {"employee_id": p0, "day": "2026-12-23", "kind": "compensa"},
            {"employee_id": p1, "day": "2026-12-24", "kind": "compensa"}]})
    assert r.status_code == 200, r.text
    banco = client.get(f"{url}/holiday-bank", headers=h)
    assert banco.status_code == 200, banco.text
    pessoas = {p["employee_id"]: p for p in banco.json()["people"]}
    trabalhado = 948 - 360 - 60  # turno A menos o intervalo
    dia = 2640 // 5
    assert pessoas[p0]["balance_minutes"] == trabalhado and pessoas[p0]["balance_days"] == 1  # só o publicado
    assert pessoas[p0]["planned_balance_minutes"] == trabalhado - dia and pessoas[p0]["planned_balance_days"] == 0
    assert pessoas[p1]["balance_minutes"] == 0 and pessoas[p1]["planned_balance_minutes"] == -dia  # deve horas
    assert [e["kind"] for e in pessoas[p0]["entries"]] == ["feriado", "folga"]
    assert pessoas[p0]["entries"][0]["holiday_name"] == "Feriado da cidade"
    assert pessoas[p0]["entries"][1]["published"] is False
    assert p2 not in pessoas
    # Isolamento: outra organização não vê; auditor vê.
    assert client.get(f"{url}/holiday-bank", headers=auth(client, "admin@b.com")).status_code == 404
    assert client.get(f"{url}/holiday-bank", headers=auth(client, "auditor@a.com")).status_code == 200


def test_gerar_de_novo_mantem_a_aprovacao(client, esc):  # noqa: F811
    from tests.test_workforce_publish import _post, _pronta
    g = _pronta(client, esc)
    p0 = esc["p"][0]
    g = _put(client, esc, [{"employee_id": p0, "day": "2026-12-17", "kind": "compensa"}],
             version=g["schedule"]["version"]).json()  # o administrador marca: já sai aprovada
    assert _celula(g, p0, "2026-12-17")["approved"] is True
    r = _post(client, esc, "generate", {"version": g["schedule"]["version"], "keep_filled": True, "time_limit_s": 5})
    assert r.status_code == 200, r.text
    g = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).json()
    assert _celula(g, p0, "2026-12-17") == {**_celula(g, p0, "2026-12-17"), "kind": "compensa", "approved": True}


def test_publica_com_folga_pendente_e_o_gerente_aprova_depois(client, esc, world, db):  # noqa: F811
    # Pedido do dono: a aprovação não depende da publicação.
    make_user(db, world["org_a"], "rh@a.com", Role.HR)
    rh, gerente = auth(client, "rh@a.com"), auth(client, "gerente.a1@a.com")
    _regra(client, esc, "folga_feriado_exige_aprovacao", True)
    rev = _publica_semana_do_feriado(client, esc, ff_p0=True, h=rh)  # o RH marca a FF: publica pendente
    sid, p0 = esc["esc"]["id"], esc["p"][0]
    g = client.get(f"/api/v1/workforce/schedules/{sid}", headers=esc["h"]).json()
    assert g["schedule"]["status"] == "publicada"
    assert _celula(g, p0, "2026-12-20") == {**_celula(g, p0, "2026-12-20"), "kind": "compensa", "approved": False}
    banco = {p["employee_id"]: p for p in client.get(f"{esc['url']}/holiday-bank", headers=esc["h"]).json()["people"]}
    assert banco[p0]["pending_approval"] == 1 and banco[p0]["balance_days"] == 0
    item = [{"employee_id": p0, "day": "2026-12-20"}]
    v = g["schedule"]["version"]
    assert _review(client, esc, {"version": v, "reject": item}, gerente).status_code == 409  # recusar: só por Corrigir
    assert _review(client, esc, {"version": v, "approve": item}, rh).status_code == 409
    r = _review(client, esc, {"version": v, "approve": item}, gerente)
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["schedule"]["status"] == "publicada" and g["revision"] == rev["number"]  # sem nova revisão
    assert _celula(g, p0, "2026-12-20")["approved"] is True
    banco = {p["employee_id"]: p for p in client.get(f"{esc['url']}/holiday-bank", headers=esc["h"]).json()["people"]}
    assert banco[p0]["pending_approval"] == 0
    assert [e["approved"] for e in banco[p0]["entries"] if e["kind"] == "folga"] == [True]
