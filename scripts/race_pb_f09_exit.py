#!/usr/bin/env python3
"""race_pb_f09_exit · peatbriq-09「出砖快测锁」争用复现脚本。

场景：夹具「缺快测却出砖」的齐套变体——同一出砖单已收齐 3 条含水快测回执，
两个工班在屏障后同时调用正式放行，验证争用键「出砖快测锁」下**双放不得双成**：

  * 恰好 1 个请求 200，其余 409；
  * exit_release_stamps 对该单仅 1 枚章；
  * brick_pile_ledgers 仅 1 行入垛、砖垛砖数只增量一次；
  * /api/mutex 留有 lock_name='出砖快测锁' 痕迹且无残留持有者。

脚本使用独立临时库与 FastAPI TestClient（不起常驻端口），可直接运行：

    .venv/bin/python scripts/race_pb_f09_exit.py
    .venv/bin/python scripts/race_pb_f09_exit.py --workers 3

退出码 0 = 收束正确（单放单章）；1 = 事故复现（双放双成或零章等异常）。
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

LOCK_NAME = "出砖快测锁"


def _uid() -> str:
    return uuid.uuid4().hex[:8]


def build_fixture(client, auth: dict[str, str], tag: str) -> tuple[int, int]:
    """走通压砖主链路并创建齐套出砖单，返回 (shift_id, exit_id)。"""
    u = _uid()
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": f"CL-RACE-{tag}-{u}",
            "pit_id": 2,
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
            "rack_code": f"DR-RACE-{tag}-{u}",
            "drying_mode": "棚内翻晒",
            "ledger_ids": [ledger_id],
            "note": "race_pb_f09_exit",
        },
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]

    assert client.post(
        "/api/dry-readings",
        headers=auth,
        json={"rack_id": rack_id, "moisture_pct": 22.0, "use_stub": False},
    ).status_code == 200
    assert client.post(f"/api/racks/{rack_id}/close", headers=auth).status_code == 200

    shift = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": f"SH-RACE-{tag}-{u}",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 400,
            "note": "",
        },
    )
    assert shift.status_code == 200, shift.text
    shift_id = shift.json()["id"]
    assert client.patch(
        f"/api/shifts/{shift_id}/bricks", headers=auth, json={"brick_count": 400}
    ).status_code == 200
    assert client.post(f"/api/shifts/{shift_id}/batch", headers=auth).status_code == 200

    exit_order = client.post(
        "/api/exit-orders",
        headers=auth,
        json={
            "exit_code": f"EX-RACE-{tag}-{u}",
            "shift_id": shift_id,
            "brick_count": 400,
            "required_checks": 3,
            "pile_code": "BRK-RACE-垛",
            "note": "race_pb_f09_exit 争用夹具",
        },
    )
    assert exit_order.status_code == 200, exit_order.text
    exit_id = exit_order.json()["id"]

    for i, pct in enumerate((21.6, 22.1, 22.8)):
        r = client.post(
            "/api/exit-moisture/receipts",
            headers=auth,
            json={"exit_id": exit_id, "moisture_pct": pct, "sample_slot": f"快测位-{i + 1}"},
        )
        assert r.status_code == 200, r.text
    return shift_id, exit_id


def run_race(client, auth: dict[str, str], exit_id: int, workers: int) -> list[int]:
    barrier = threading.Barrier(workers)
    statuses: list[int] = []
    errors: list[str] = []
    guard = threading.Lock()

    def worker(idx: int) -> None:
        try:
            barrier.wait(timeout=15)
            resp = client.post(
                f"/api/exit-orders/{exit_id}/release", headers=auth, json={}
            )
            with guard:
                statuses.append(resp.status_code)
                if resp.status_code not in (200, 400, 409):
                    errors.append(f"worker-{idx}: 意外 HTTP {resp.status_code} {resp.text[:200]}")
        except Exception as exc:  # noqa: BLE001 - 脚本需收集所有线程异常
            with guard:
                errors.append(f"worker-{idx}: {type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=worker, args=(i,), name=f"race-{i}") for i in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    if errors:
        print("线程异常/意外响应：")
        for e in errors:
            print("  -", e)
    return statuses


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="peatbriq-09 出砖快测锁争用复现")
    parser.add_argument("--workers", type=int, default=2, help="并发放行工班数（默认 2）")
    parser.add_argument("--keep-db", action="store_true", help="保留临时库目录")
    args = parser.parse_args(argv)
    if args.workers < 2:
        parser.error("--workers 至少为 2")

    db_dir = Path(tempfile.mkdtemp(prefix="pb_f09_race_"))
    os.environ["PEATBRIQ_DB"] = str(db_dir / "race_pb_f09.db")

    import app as app_mod  # noqa: E402
    import backend.identity as identity  # noqa: E402
    from fastapi.testclient import TestClient  # noqa: E402

    app_mod._CONN = None
    identity._TOKENS.clear()

    print(f"[race_pb_f09_exit] 临时库: {os.environ['PEATBRIQ_DB']}")
    print(f"[race_pb_f09_exit] 争用键: {LOCK_NAME} · workers={args.workers}")

    with TestClient(app_mod.app) as client:
        login = client.post(
            "/api/login", json={"login_name": "briquer", "password": "peat-demo"}
        )
        if login.status_code != 200:
            print("RACE_RESULT: FAIL 登录失败", login.text)
            return 1
        auth = {"Authorization": f"Bearer {login.json()['token']}"}

        _, exit_id = build_fixture(client, auth, tag=_uid()[:6])
        print(f"[race_pb_f09_exit] 齐套出砖单已就绪 exit_id={exit_id}（3/3 回执）")

        statuses = run_race(client, auth, exit_id, args.workers)
        print(f"[race_pb_f09_exit] 并发放行状态码: {sorted(statuses)}")

        conn = app_mod.db()
        stamp_n = conn.execute(
            "SELECT COUNT(*) AS n FROM exit_release_stamps WHERE exit_id=?", (exit_id,)
        ).fetchone()["n"]
        ledger_n = conn.execute(
            "SELECT COUNT(*) AS n FROM brick_pile_ledgers WHERE exit_id=?", (exit_id,)
        ).fetchone()["n"]
        order = conn.execute(
            "SELECT status, stamp_code FROM brick_exit_orders WHERE id=?", (exit_id,)
        ).fetchone()
        pile = conn.execute(
            "SELECT brick_count FROM brick_piles WHERE pile_code='BRK-RACE-垛'"
        ).fetchone()
        mutex_state = client.get("/api/mutex", headers=auth).json()
        traces = [t for t in mutex_state.get("traces", []) if t["lock_name"] == LOCK_NAME]
        holders = [h for h in mutex_state.get("holders", []) if h["lock_name"] == LOCK_NAME]

        print(f"[race_pb_f09_exit] 放行章数={stamp_n}（期望 1）")
        print(f"[race_pb_f09_exit] 砖垛台账行数={ledger_n}（期望 1）")
        print(f"[race_pb_f09_exit] 砖垛砖数={pile['brick_count'] if pile else 0}（期望 400）")
        print(f"[race_pb_f09_exit] 出砖单状态={order['status']} 章号={order['stamp_code']}")
        print(f"[race_pb_f09_exit] 锁痕迹 {len(traces)} 条，残留持有者 {len(holders)} 个")
        for t in traces[:10]:
            print(f"    trace: {t['actor']} {t['outcome']} @ {t['created_at']}")

        ok = (
            statuses.count(200) == 1
            and all(s in (200, 409) for s in statuses)
            and stamp_n == 1
            and ledger_n == 1
            and pile is not None and int(pile["brick_count"]) == 400
            and order["status"] == "已放行"
            and not holders
            and bool(traces)
        )
        print("RACE_RESULT:", "PASS — 双放未成，一单一章，事故已收束" if ok
              else "FAIL — 争用双放双成或物化不一致")
        if args.keep_db:
            print(f"[race_pb_f09_exit] 保留临时库: {db_dir}")
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
