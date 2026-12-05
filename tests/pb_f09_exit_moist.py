"""peatbriq-09 · 甲路钉桩：缺含水快测回执，出砖放行章必须零写入。

主链路：压砖机次结批 → 出砖申请（待检匣）→ 含水快测联检回执齐套 → 同事务盖放行章。

钉住事故「出砖缺含水快测仍被放行联检」：
- 缺测 / 分项不足 / 含水超标时，放行写口一律拒绝；
- ``exit_release_stamps`` 不得新增任何放行章（甲物化：章与齐套核验同事务）；
- 出砖单停留 ``待检``，砖垛库存不得入账，事件日志不得出现 exit.release；
- 齐套合格时才允许原子放行，且章、回执均值、砖垛入账一次落库。

鉴权令牌沿用 tests/conftest.py 的 briquer 登录令牌。
"""
from __future__ import annotations

import sqlite3
import uuid

import app as app_mod


def _uid() -> str:
    return uuid.uuid4().hex[:8]


def _prepare_batched_shift(client, auth, tag: str, *, rack_moist: float = 22.0):
    """走通 清塘采掘单 → 晾晒 → 收杆 → 机次 → 记砖数 → 结批。"""
    u = _uid()
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": f"CL-F09M-{tag}-{u}",
            "pit_id": 2,  # 种子中已核清的 PT-藓丘-02
            "wet_tons": 12.0,
            "fibre_grade": "藓丘",
        },
    )
    assert reg.status_code == 200, reg.text
    ledger_id = reg.json()["id"]

    rack = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": f"DR-F09M-{tag}-{u}",
            "drying_mode": "棚内翻晒",
            "ledger_ids": [ledger_id],
            "note": "f09-exit-moist",
        },
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]

    moist = client.post(
        "/api/dry-readings",
        headers=auth,
        json={"rack_id": rack_id, "moisture_pct": rack_moist, "use_stub": False},
    )
    assert moist.status_code == 200, moist.text

    closed = client.post(f"/api/racks/{rack_id}/close", headers=auth)
    assert closed.status_code == 200, closed.text

    shift = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": f"SH-F09M-{tag}-{u}",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 300,
            "note": "",
        },
    )
    assert shift.status_code == 200, shift.text
    shift_id = shift.json()["id"]

    assert (
        client.patch(
            f"/api/shifts/{shift_id}/bricks", headers=auth, json={"brick_count": 320}
        ).status_code
        == 200
    )
    batch = client.post(f"/api/shifts/{shift_id}/batch", headers=auth)
    assert batch.status_code == 200, batch.text
    assert batch.json()["batched"] == 1
    return shift_id


def _create_exit(client, auth, shift_id: int, tag: str, *, required: int = 3,
                 brick_count: int = 320, pile_code: str | None = None) -> dict:
    body = {
        "exit_code": f"EX-F09M-{tag}-{_uid()}",
        "shift_id": shift_id,
        "brick_count": brick_count,
        "required_checks": required,
        "note": "缺快测却出砖夹具",
    }
    if pile_code:
        body["pile_code"] = pile_code
    r = client.post("/api/exit-orders", headers=auth, json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _add_receipt(client, auth, exit_id: int, pct: float | None, *,
                 slot: str = "", use_stub: bool = False):
    r = client.post(
        "/api/exit-moisture/receipts",
        headers=auth,
        json={
            "exit_id": exit_id,
            "moisture_pct": pct,
            "use_stub": use_stub,
            "sample_slot": slot,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def _conn() -> sqlite3.Connection:
    return app_mod.db()


def _stamp_count(exit_id: int | None = None) -> int:
    conn = _conn()
    if exit_id is None:
        return int(conn.execute("SELECT COUNT(*) AS n FROM exit_release_stamps").fetchone()["n"])
    return int(
        conn.execute(
            "SELECT COUNT(*) AS n FROM exit_release_stamps WHERE exit_id=?", (exit_id,)
        ).fetchone()["n"]
    )


def _order_row(exit_id: int) -> dict:
    return dict(
        _conn().execute("SELECT * FROM brick_exit_orders WHERE id=?", (exit_id,)).fetchone()
    )


def _pile_ledger_count(exit_id: int) -> int:
    return int(
        _conn().execute(
            "SELECT COUNT(*) AS n FROM brick_pile_ledgers WHERE exit_id=?", (exit_id,)
        ).fetchone()["n"]
    )


def _release_journal_count(exit_id: int) -> int:
    return int(
        _conn().execute(
            "SELECT COUNT(*) AS n FROM event_journal WHERE verb='exit.release' AND subject=?",
            (f"exit:{exit_id}",),
        ).fetchone()["n"]
    )


# ---------- 甲红：缺测仍增放行章 —— 钉死为零写入 ----------

def test_missing_moisture_release_writes_zero_stamp(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "NONE")
    exit_order = _create_exit(client, auth, shift_id, "NONE", required=3)
    exit_id = exit_order["id"]

    # 夹具：缺快测（0/3 回执）却发起出砖放行
    r = client.post(f"/api/exit-orders/{exit_id}/release", headers=auth, json={})
    assert r.status_code == 400, r.text
    assert "齐套" in r.json()["detail"] or "缺" in r.json()["detail"]

    # 甲物化核心断言：放行章零写入
    assert _stamp_count(exit_id) == 0
    order = _order_row(exit_id)
    assert order["status"] == "待检"
    assert order["stamp_code"] == ""
    assert order["released_at"] == ""
    # 砖垛库存不得随失败放行入账
    assert _pile_ledger_count(exit_id) == 0
    # 不得留下正式放行日志
    assert _release_journal_count(exit_id) == 0

    # 看板同样把该单判为不可放
    board = client.get("/api/exit-board", headers=auth).json()
    row = next(o for o in board["orders"] if o["id"] == exit_id)
    assert row["joint"]["complete"] is False
    assert row["joint"]["received"] == 0
    assert row["joint"]["missing"] == 3
    assert row["joint"]["verdict"] == "缺测"
    assert row["joint"]["releasable"] is False
    assert row["releasable"] is False
    assert row["formal_released"] is False
    assert row["stamp"] is None


def test_partial_moisture_blocks_release_and_keeps_zero_stamp(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "PART")
    exit_order = _create_exit(client, auth, shift_id, "PART", required=3)
    exit_id = exit_order["id"]

    _add_receipt(client, auth, exit_id, 21.8, slot="砖排-A")
    _add_receipt(client, auth, exit_id, 22.4, slot="砖排-B")

    r = client.post(f"/api/exit-orders/{exit_id}/release", headers=auth, json={})
    assert r.status_code == 400, r.text
    assert "缺 1 项" in r.json()["detail"] or "未齐套" in r.json()["detail"]

    assert _stamp_count(exit_id) == 0
    assert _order_row(exit_id)["status"] == "待检"
    assert _pile_ledger_count(exit_id) == 0

    detail = client.get(f"/api/exit-orders/{exit_id}", headers=auth).json()
    assert detail["joint"]["received"] == 2
    assert detail["joint"]["missing"] == 1
    assert detail["joint"]["releasable"] is False
    assert len(detail["joint"]["receipts"]) == 2


def test_over_limit_moisture_blocks_release_zero_stamp(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "OVER")
    exit_order = _create_exit(client, auth, shift_id, "OVER", required=3)
    exit_id = exit_order["id"]

    _add_receipt(client, auth, exit_id, 21.0)
    _add_receipt(client, auth, exit_id, 22.0)
    _add_receipt(client, auth, exit_id, 28.6)  # 超放行上限 26.0

    board = client.get("/api/exit-moisture/board", headers=auth).json()
    row = next(o for o in board["orders"] if o["id"] == exit_id)
    assert row["joint"]["complete"] is True
    assert row["joint"]["releasable"] is False
    assert row["joint"]["verdict"] == "超标拒签"

    r = client.post(f"/api/exit-orders/{exit_id}/release", headers=auth, json={})
    assert r.status_code == 400, r.text
    assert "超标" in r.json()["detail"]

    assert _stamp_count(exit_id) == 0
    assert _order_row(exit_id)["status"] == "待检"


# ---------- 齐套合格：甲路同事务原子放行 ----------

def test_complete_moisture_releases_atomically_with_stamp_and_inventory(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "OK")
    exit_order = _create_exit(
        client, auth, shift_id, "OK", required=3, brick_count=320,
        pile_code="BRK-F09-甲垛",
    )
    exit_id = exit_order["id"]

    pcts = [21.5, 22.0, 23.0]
    for i, p in enumerate(pcts):
        _add_receipt(client, auth, exit_id, p, slot=f"样位-{i + 1}")

    # 齐套后发起联检记录
    jc = client.post("/api/exit-moisture/joint-check", headers=auth, json={"exit_id": exit_id})
    assert jc.status_code == 200, jc.text
    assert jc.json()["check"]["verdict"] == "齐套合格"

    stamp_code = f"FX-F09-OK-{_uid()}"
    r = client.post(
        f"/api/exit-orders/{exit_id}/release",
        headers=auth,
        json={"stamp_code": stamp_code},
    )
    assert r.status_code == 200, r.text
    released = r.json()
    assert released["stamp"]["stamp_code"] == stamp_code
    assert released["stamp"]["received_count"] == 3
    assert abs(float(released["stamp"]["moisture_avg"]) - sum(pcts) / 3) < 0.01
    assert released["status"] == "已放行"
    assert released["stamp"] is not None

    # 物理落库：一枚章、一单状态、一条砖垛入账
    assert _stamp_count(exit_id) == 1
    order = _order_row(exit_id)
    assert order["status"] == "已放行"
    assert order["stamp_code"] == stamp_code
    assert order["release_actor"] == "briquer"
    assert _pile_ledger_count(exit_id) == 1

    conn = _conn()
    ledger = conn.execute(
        "SELECT * FROM brick_pile_ledgers WHERE exit_id=?", (exit_id,)
    ).fetchone()
    assert int(ledger["change_bricks"]) == 320
    pile = conn.execute(
        "SELECT * FROM brick_piles WHERE pile_code=?", ("BRK-F09-甲垛",)
    ).fetchone()
    assert int(pile["brick_count"]) == 320
    assert _release_journal_count(exit_id) == 1

    # 看板转正式：releasable 关闭、formal_released 打开
    board = client.get("/api/exit-board", headers=auth).json()
    row = next(o for o in board["orders"] if o["id"] == exit_id)
    assert row["formal_released"] is True
    assert row["releasable"] is False
    assert row["stamp"]["stamp_code"] == stamp_code
    assert board["summary"]["released"] >= 1
    assert board["summary"]["stamp_count"] >= 1


def test_joint_check_with_incomplete_set_cannot_pass(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "JC")
    exit_order = _create_exit(client, auth, shift_id, "JC", required=3)
    exit_id = exit_order["id"]
    _add_receipt(client, auth, exit_id, 22.0)

    r = client.post("/api/exit-moisture/joint-check", headers=auth, json={"exit_id": exit_id})
    assert r.status_code == 400
    assert "缺测" in r.json()["detail"]

    n = _conn().execute("SELECT COUNT(*) AS n FROM exit_joint_checks").fetchone()["n"]
    assert int(n) == 0
    # 联检不过同样不能放行
    rel = client.post(f"/api/exit-orders/{exit_id}/release", headers=auth, json={})
    assert rel.status_code == 400
    assert _stamp_count(exit_id) == 0


def test_receipt_can_use_moisture_quick_meter_stub(client, auth):
    assert (
        client.patch(
            "/api/stubs/moisture",
            headers=auth,
            json={"linked": True, "last_pct": 23.2},
        ).status_code
        == 200
    )
    shift_id = _prepare_batched_shift(client, auth, "STUB")
    exit_order = _create_exit(client, auth, shift_id, "STUB", required=1)
    exit_id = exit_order["id"]

    r = _add_receipt(client, auth, exit_id, None, use_stub=True)
    assert r["receipt"]["source"] == "快测仪"
    assert abs(float(r["receipt"]["moisture_pct"]) - 23.2) < 0.01
    assert r["joint"]["releasable"] is True

    # 桩未联机时 use_stub 不得取数
    client.patch("/api/stubs/moisture", headers=auth, json={"linked": False, "last_pct": None})
    r2 = client.post(
        "/api/exit-moisture/receipts",
        headers=auth,
        json={"exit_id": exit_id, "moisture_pct": None, "use_stub": True},
    )
    assert r2.status_code == 400
    assert "空桩" in r2.json()["detail"]


# ---------- 鉴权令牌沿用 ----------

def test_release_requires_login_and_writer_token(client):
    # 无令牌
    r = client.post("/api/exit-orders/1/release", json={})
    assert r.status_code == 401

    # 只读巡察令牌禁止写放行（沿用 actor_from 约定：写权限不足映射 401，
    # 与 tests/test_main_flow.py::test_viewer_cannot_write 一致）
    login = client.post(
        "/api/login", json={"login_name": "viewer", "password": "peat-demo"}
    )
    assert login.status_code == 200
    viewer_auth = {"Authorization": f"Bearer {login.json()['token']}"}
    r = client.post("/api/exit-orders/1/release", headers=viewer_auth, json={})
    assert r.status_code == 401
