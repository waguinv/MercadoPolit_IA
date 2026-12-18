"""Excluir rascunho: só escala nunca publicada; publicada (ou em correção) nunca é apagada."""

from app.models.audit import AuditEvent as AuditLog
from app.models.workforce import WfAssignment, WfSchedule
from tests.conftest import auth
from tests.test_workforce_publish import _post, _pronta
from tests.test_workforce_schedule import _put, esc  # noqa: F401  (fixture reaproveitada)


def test_exclui_rascunho_com_celulas(client, esc, db):  # noqa: F811
    r = _put(client, esc, [{"employee_id": esc["p"][0], "day": "2026-12-16", "kind": "folga"}])
    assert r.status_code == 200, r.text
    v = r.json()["schedule"]["version"]
    sid = esc["esc"]["id"]
    # Versão velha não apaga (outra pessoa mexeu no meio do caminho).
    assert _post(client, esc, "delete-draft", {"version": v - 1}).status_code == 409
    assert _post(client, esc, "delete-draft", {"version": v}).status_code == 204
    assert client.get(f"/api/v1/workforce/schedules/{sid}", headers=esc["h"]).status_code == 404
    db.expire_all()
    assert db.query(WfAssignment).count() == 0
    assert db.query(WfSchedule).count() == 0
    assert db.query(AuditLog).filter(AuditLog.action == "wf.schedule.draft_deleted").count() == 1
    # Some da lista de escalas da loja.
    lista = client.get(f"{esc['url']}/schedules", headers=esc["h"]).json()
    assert all(s["id"] != sid for s in lista)


def test_nao_exclui_escala_publicada_nem_em_correcao(client, esc):  # noqa: F811
    g = _pronta(client, esc)
    r = _post(client, esc, "publish", {"version": g["schedule"]["version"], "alert_decision": "Aceito as lacunas"})
    assert r.status_code == 200, r.text
    v = client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).json()["schedule"]["version"]
    assert _post(client, esc, "delete-draft", {"version": v}).status_code == 409
    r = _post(client, esc, "reopen", {"version": v})
    assert r.status_code == 200, r.text
    v = r.json()["schedule"]["version"]
    # Em correção também não: a revisão publicada continua valendo.
    assert _post(client, esc, "delete-draft", {"version": v}).status_code == 409
    assert client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).status_code == 200


def test_permissoes_e_isolamento_da_exclusao(client, esc):  # noqa: F811
    v = esc["esc"]["version"]
    assert _post(client, esc, "delete-draft", {"version": v}, auth(client, "auditor@a.com")).status_code == 403
    assert _post(client, esc, "delete-draft", {"version": v}, auth(client, "admin@b.com")).status_code == 404
    assert client.get(f"/api/v1/workforce/schedules/{esc['esc']['id']}", headers=esc["h"]).status_code == 200
