"""出砖含水快测联检服务（peatbriq-09）。

职责：
- 采集每个出砖单的含水快测回执（支持手工录入或外置快测仪空桩读数，留痕）；
- 按 ``required_checks`` 计算齐套状态与联检判定；
- 齐套合格时写入联检记录。

铁律：齐套判定**只认 ``exit_moisture_receipts`` 回执事实**。任何直接写入的
``exit_joint_checks``（假联检过）、桩状态或页面本地信号都不能替代回执，
因此幻象数据无法把缺测单刷成可放。
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from backend import moisture_stub, store
from backend.policy import EXIT_MOIST_MAX_PCT, EXIT_REQUIRED_CHECKS, PolicyError


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_exit(conn, exit_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM brick_exit_orders WHERE id=?", (exit_id,))


def list_receipts(conn, exit_id: int) -> list[dict]:
    return store.fetchall(
        conn,
        "SELECT * FROM exit_moisture_receipts WHERE exit_id=? ORDER BY seq",
        (exit_id,),
    )


def receipt_verdict(moisture_pct: float) -> str:
    """单条快测回执判定：(0, 放行上限] 为合格。"""
    return "合格" if 0 < float(moisture_pct) <= EXIT_MOIST_MAX_PCT else "超标"


def joint_status(conn, exit_id: int) -> dict:
    """由回执事实现算联检状态（不落缓存结论，防幻象）。"""
    order = get_exit(conn, exit_id)
    if not order:
        raise LookupError("出砖单不存在")
    receipts = list_receipts(conn, exit_id)
    required = int(order.get("required_checks") or EXIT_REQUIRED_CHECKS)
    received = len(receipts)
    pcts = [float(r["moisture_pct"]) for r in receipts]
    avg = round(sum(pcts) / received, 2) if received else None
    over = [r for r in receipts if receipt_verdict(float(r["moisture_pct"])) == "超标"]

    complete = received >= required
    all_pass = received > 0 and not over
    if not complete:
        verdict = "缺测"
    elif over:
        verdict = "超标拒签"
    else:
        verdict = "齐套合格"

    return {
        "exit_id": exit_id,
        "required": required,
        "received": received,
        "missing": max(0, required - received),
        "avg_pct": avg,
        "max_pct": EXIT_MOIST_MAX_PCT,
        "over_count": len(over),
        "complete": complete,
        "all_pass": all_pass,
        "verdict": verdict,
        "releasable": bool(complete and all_pass),
        "receipts": receipts,
    }


def capture_receipt(
    conn,
    *,
    exit_id: int,
    moisture_pct: float | None,
    use_stub: bool,
    sample_slot: str,
    actor: str,
) -> dict:
    order = get_exit(conn, exit_id)
    if not order:
        raise LookupError("出砖单不存在")
    if order.get("status") == "已放行":
        raise PolicyError("出砖单已盖放行章，禁止补录快测回执")

    if use_stub:
        pct = moisture_stub.require_reading(conn)
        source = "快测仪"
    else:
        if moisture_pct is None:
            raise PolicyError("未联机时须手工录入含水快测值")
        pct = float(moisture_pct)
        source = "手工"
    if not (0 < pct <= 80):
        raise PolicyError("含水快测值超出合理区间 (0, 80]")

    rows = list_receipts(conn, exit_id)
    seq = len(rows) + 1
    now = now_iso()
    receipt_code = f"RC-{order['exit_code']}-{seq:02d}-{secrets.token_hex(2).upper()}"
    verdict = receipt_verdict(pct)

    cur = conn.execute(
        """INSERT INTO exit_moisture_receipts(
             receipt_code, exit_id, seq, sample_slot, moisture_pct, verdict,
             source, operator, captured_at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            receipt_code,
            exit_id,
            seq,
            sample_slot or f"样位-{seq}",
            round(pct, 2),
            verdict,
            source,
            actor,
            now,
        ),
    )
    rid = cur.lastrowid
    store.write_journal(
        conn,
        actor,
        "exit.moisture",
        f"exit:{exit_id}",
        {"seq": seq, "pct": round(pct, 2), "verdict": verdict, "source": source},
    )
    conn.commit()
    return {
        "receipt": store.fetchone(
            conn, "SELECT * FROM exit_moisture_receipts WHERE id=?", (rid,)
        ),
        "joint": {k: v for k, v in joint_status(conn, exit_id).items() if k != "receipts"},
    }


def run_joint_check(conn, *, exit_id: int, actor: str) -> dict:
    """发起联检：仅当回执齐套且全部合格时写入正式联检记录。"""
    joint = joint_status(conn, exit_id)
    if not joint["releasable"]:
        raise PolicyError(
            f"联检不能判定通过：{joint['verdict']}"
            f"（应 {joint['required']} 项，实到 {joint['received']} 项）"
        )
    order = get_exit(conn, exit_id)
    now = now_iso()
    check_code = f"JC-{order['exit_code']}-{secrets.token_hex(3).upper()}"
    cur = conn.execute(
        """INSERT INTO exit_joint_checks(
             check_code, exit_id, required_checks, received_count, moisture_avg,
             verdict, operator, created_at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            check_code,
            exit_id,
            joint["required"],
            joint["received"],
            joint["avg_pct"],
            joint["verdict"],
            actor,
            now,
        ),
    )
    cid = cur.lastrowid
    store.write_journal(
        conn,
        actor,
        "exit.joint",
        f"exit:{exit_id}",
        {"check_code": check_code, "verdict": joint["verdict"]},
    )
    conn.commit()
    return {
        "check": store.fetchone(conn, "SELECT * FROM exit_joint_checks WHERE id=?", (cid,)),
        "joint": {k: v for k, v in joint.items() if k != "receipts"},
    }


def list_joint_checks(conn, exit_id: int | None = None) -> list[dict]:
    if exit_id is None:
        return store.fetchall(
            conn,
            """
            SELECT jc.*, o.exit_code
            FROM exit_joint_checks jc
            JOIN brick_exit_orders o ON o.id=jc.exit_id
            ORDER BY jc.id DESC
            """,
        )
    return store.fetchall(
        conn,
        "SELECT * FROM exit_joint_checks WHERE exit_id=? ORDER BY id DESC",
        (exit_id,),
    )


def moisture_board(conn) -> dict:
    """快测页看板：仪器桩态 + 各出砖单齐套状态 + 最近回执。"""
    meter = moisture_stub.get_state(conn)
    order_rows = store.fetchall(
        conn,
        """
        SELECT o.*, s.shift_code
        FROM brick_exit_orders o
        JOIN press_shifts s ON s.id=o.shift_id
        ORDER BY o.id DESC
        LIMIT 50
        """,
    )
    orders = []
    for o in order_rows:
        joint = joint_status(conn, o["id"])
        orders.append(
            {
                "id": o["id"],
                "exit_code": o["exit_code"],
                "shift_id": o["shift_id"],
                "shift_code": o["shift_code"],
                "brick_count": o["brick_count"],
                "status": o["status"],
                "pile_code": o["pile_code"],
                "created_at": o["created_at"],
                "joint": {k: v for k, v in joint.items() if k != "receipts"},
            }
        )
    recent = store.fetchall(
        conn,
        """
        SELECT r.*, o.exit_code
        FROM exit_moisture_receipts r
        JOIN brick_exit_orders o ON o.id=r.exit_id
        ORDER BY r.id DESC
        LIMIT 30
        """
    )
    return {
        "meter": meter,
        "orders": orders,
        "recent_receipts": recent,
        "max_pct": EXIT_MOIST_MAX_PCT,
        "summary": {
            "exit_total": len(orders),
            "complete": sum(1 for o in orders if o["joint"]["complete"]),
            "releasable": sum(1 for o in orders if o["joint"]["releasable"]),
            "missing": sum(1 for o in orders if not o["joint"]["complete"]),
            "over": sum(1 for o in orders if o["joint"]["verdict"] == "超标拒签"),
        },
    }
