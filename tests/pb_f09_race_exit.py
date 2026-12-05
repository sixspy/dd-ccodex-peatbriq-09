"""peatbriq-09 · 争用钉桩：争用键「出砖快测锁」下双放不得双成。

两个工班请求在屏障后同时对同一出砖单发起正式放行：
- 齐套单：恰好一个 200、另一个 409；``exit_release_stamps`` 仅一枚；
  出砖单只转一次已放行；砖垛只入一次砖（台账一行、砖数一次增量）。
- 缺测单：并发双放都被齐套闸拒绝（400），放行章零写入。

锁痕迹经 /api/mutex 可查 lock_name='出砖快测锁'。
"""
from __future__ import annotations

import threading
import uuid

import app as app_mod

LOCK_NAME = "出砖快测锁"


def _uid() -> str:
    return uuid.uuid4().hex[:8]


def _prepare_batched_shift(client, auth, tag: str):
    u = _uid()
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": f"CL-F09R-{tag}-{u}",
            "pit_id": 2,
            "wet_tons": 10.0,
            "fibre_grade": "混合",
        },
    )
    assert reg.status_code == 200, reg.text
    ledger_id = reg.json()["id"]

    rack = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": f"DR-F09R-{tag}-{u}",
            "drying_mode": "热风辅助",
            "ledger_ids": [ledger_id],
            "note": "race",
        },
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]
    assert (
        client.post(
            "/api/dry-readings",
            headers=auth,
            json={"rack_id": rack_id, "moisture_pct": 22.5, "use_stub": False},
        ).status_code
        == 200
    )
    assert client.post(f"/api/racks/{rack_id}/close", headers=auth).status_code == 200

    shift = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": f"SH-F09R-{tag}-{u}",
            "machine_id": 2,
            "rack_ids": [rack_id],
            "brick_plan": 500,
            "note": "",
        },
    )
    assert shift.status_code == 200, shift.text
    shift_id = shift.json()["id"]
    assert (
        client.patch(
            f"/api/shifts/{shift_id}/bricks", headers=auth, json={"brick_count": 512}
        ).status_code
        == 200
    )
    assert client.post(f"/api/shifts/{shift_id}/batch", headers=auth).status_code == 200
    return shift_id


def _create_exit(client, auth, shift_id: int, tag: str, *, required: int = 3,
                 brick_count: int = 512, pile_code: str = "BRK-F09-RACE"):
    r = client.post(
        "/api/exit-orders",
        headers=auth,
        json={
            "exit_code": f"EX-F09R-{tag}-{_uid()}",
            "shift_id": shift_id,
            "brick_count": brick_count,
            "required_checks": required,
            "pile_code": pile_code,
            "note": "争用双放夹具",
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def _fill_receipts(client, auth, exit_id: int, required: int):
    for i in range(required):
        r = client.post(
            "/api/exit-moisture/receipts",
            headers=auth,
            json={"exit_id": exit_id, "moisture_pct": 21.0 + i * 0.7, "sample_slot": f"位{i + 1}"},
        )
        assert r.status_code == 200, r.text


def _concurrent_release(client, auth, exit_id: int, workers: int = 2) -> list[int]:
    """屏障齐发：返回各请求 HTTP 状态码（顺序不保证）。"""
    barrier = threading.Barrier(workers)
    statuses: list[int] = []
    status_lock = threading.Lock()

    def worker() -> None:
        barrier.wait(timeout=10)
        resp = client.post(
            f"/api/exit-orders/{exit_id}/release", headers=auth, json={}
        )
        with status_lock:
            statuses.append(resp.status_code)

    threads = [threading.Thread(target=worker, name=f"race-release-{i}") for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
        assert not t.is_alive(), "竞放线程超时未结束"
    return statuses


def _counts(exit_id: int) -> dict:
    conn = app_mod.db()
    stamps = conn.execute(
        "SELECT COUNT(*) AS n FROM exit_release_stamps WHERE exit_id=?", (exit_id,)
    ).fetchone()["n"]
    ledgers = conn.execute(
        "SELECT COUNT(*) AS n FROM brick_pile_ledgers WHERE exit_id=?", (exit_id,)
    ).fetchone()["n"]
    pile = conn.execute(
        "SELECT brick_count FROM brick_piles WHERE pile_code='BRK-F09-RACE'"
    ).fetchone()
    order = conn.execute(
        "SELECT status, stamp_code FROM brick_exit_orders WHERE id=?", (exit_id,)
    ).fetchone()
    return {
        "stamps": int(stamps),
        "ledgers": int(ledgers),
        "pile_bricks": int(pile["brick_count"]) if pile else 0,
        "order_status": order["status"],
        "order_stamp": order["stamp_code"],
    }


def test_race_double_release_complete_set_single_success(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "DUP")
    order = _create_exit(client, auth, shift_id, "DUP", required=3)
    exit_id = order["id"]
    _fill_receipts(client, auth, exit_id, 3)

    statuses = _concurrent_release(client, auth, exit_id, workers=2)
    assert sorted(statuses) == [200, 409], f"双放必须一成一争用冲突，实际 {statuses}"

    counts = _counts(exit_id)
    assert counts["stamps"] == 1, "同一出砖单只能有一枚正式放行章"
    assert counts["ledgers"] == 1, "砖垛入账只能发生一次"
    assert counts["pile_bricks"] == 512, "砖垛只能增量一次 512 砖"
    assert counts["order_status"] == "已放行"
    assert counts["order_stamp"] != ""

    # 锁痕迹：争用键确实落在 mutex 服务
    mutex = client.get("/api/mutex", headers=auth).json()
    lock_traces = [t for t in mutex["traces"] if t["lock_name"] == LOCK_NAME]
    assert lock_traces, "应记录「出砖快测锁」争用痕迹"
    # 临界区结束后锁不得残留持有者
    holders = [h for h in mutex["holders"] if h["lock_name"] == LOCK_NAME]
    assert holders == []

    # 放行后再发一次：仍然 409，幂等硬闸
    again = client.post(f"/api/exit-orders/{exit_id}/release", headers=auth, json={})
    assert again.status_code == 409
    assert _counts(exit_id)["stamps"] == 1


def test_race_three_workers_still_exactly_one_release(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "TRI")
    order = _create_exit(client, auth, shift_id, "TRI", required=2, brick_count=100)
    exit_id = order["id"]
    _fill_receipts(client, auth, exit_id, 2)

    statuses = _concurrent_release(client, auth, exit_id, workers=3)
    assert statuses.count(200) == 1, f"三放只能一成，实际 {statuses}"
    assert all(s in (200, 409) for s in statuses), statuses
    counts = _counts(exit_id)
    assert counts["stamps"] == 1
    assert counts["ledgers"] == 1
    assert counts["pile_bricks"] == 100


def test_race_missing_moisture_double_release_both_rejected_zero_stamp(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "MISS")
    order = _create_exit(client, auth, shift_id, "MISS", required=3)
    exit_id = order["id"]
    # 故意不录任何快测回执

    statuses = _concurrent_release(client, auth, exit_id, workers=2)
    assert statuses == [400, 400] or sorted(statuses) == [400, 400], statuses

    counts = _counts(exit_id)
    assert counts["stamps"] == 0, "缺快测并发双放也不得产生放行章"
    assert counts["ledgers"] == 0
    assert counts["order_status"] == "待检"
    assert counts["order_stamp"] == ""


def test_lock_key_is_literal_exit_moisture_lock(client, auth):
    """争用键名必须是事故指定的「出砖快测锁」。"""
    shift_id = _prepare_batched_shift(client, auth, "KEY")
    order = _create_exit(client, auth, shift_id, "KEY", required=1)
    exit_id = order["id"]
    _fill_receipts(client, auth, exit_id, 1)
    r = client.post(f"/api/exit-orders/{exit_id}/release", headers=auth, json={})
    assert r.status_code == 200, r.text

    conn = app_mod.db()
    row = conn.execute(
        "SELECT DISTINCT lock_name FROM mutex_traces WHERE lock_name=?", (LOCK_NAME,)
    ).fetchone()
    assert row is not None and row["lock_name"] == "出砖快测锁"
