"""BT-D8: "%" and "_" in the audit search are taken as typed."""

from __future__ import annotations

from httpx import AsyncClient

from app.models.audit import AuditLog
from tests.test_l2_security import API, register


async def test_audit_search_takes_percent_and_underscore_as_typed(client: AsyncClient, db_session):
    clinic_id, admin, _ = await register(client)
    for action, note in (("rebate", "gave 50% off"), ("set_colour", "plain"), ("setxcolour", "plain"), ("other", "a/b")):
        db_session.add(AuditLog(clinic_id=clinic_id, action=action, entity_type="thing", details={"note": note}))
    await db_session.commit()

    async def found(term):
        res = await client.get(f"{API}/audit", headers=admin, params={"search": term})
        assert res.status_code == 200, res.text
        rows = [r["action"] for r in res.json()["data"] if r["entity_type"] == "thing"]
        assert res.json()["meta"]["total"] >= len(rows)
        return sorted(rows)

    assert await found("%") == ["rebate"]
    assert await found("t_c") == ["set_colour"]
    assert await found("a/b") == ["other"]
    assert await found(" REBATE ") == ["rebate"]
    assert len(await found("   ")) == 4  # only spaces = no search, as before
