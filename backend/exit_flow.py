"""出砖放行服务（peatbriq-09）。

事故：质检拒签现场发现「出砖缺含水快测仍被放行联检」。本服务把出砖放行的
正式写入**只选定一种物化 —— 甲**：

    齐套核验（现算回执） + 放行章插入 + 出砖单转已放行 + 砖垛入账 + 日志
    在同一个事务内提交；缺快测/不齐套/超标时抛错，放行章零写入。

配套硬闸：
- 争用键 ``出砖快测锁`` 经 ``backend.mutex`` 串行化放行临界区并留痕；
- ``exit_release_stamps.exit_id`` UNIQUE + 出砖单条件状态更新，保证一单一章，
  并发双放至多一个成功（第二个 409 ConflictError）；
- 进程内 ``threading.Lock`` 串行化本进程共享 SQLite 连接上的放行写口，
  与数据库唯一约束互为纵深（跨进程/独立连接仍由 UNIQUE 兜底）。

待检匣是 ``brick_exit_orders.status='待检'`` 的读模型；正式放行栏只认
``exit_release_stamps`` 章行，不读订单上可能被脏刷的 status/stamp_code。
"""
from __future__ import annotations

import secrets
import sqlite3
import threading
from datetime import datetime, timezone

from backend import exit_moist_flow, mutex, press_batch_flow, stack_flow, store
from backend.policy import ConflictError, PolicyError, assert_exit_joint_ready

EXIT_LOCK = "出砖快测锁"

# 进程内放行临界区串行锁（FastAPI 同步端点跑在线程池、共享同一 sqlite 连接）
_RELEASE_GUARD = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure(conn) -> None:
    """启动幂等：确保砖垛库存主数据存在（f09 新表由 store DDL 建立）。"""
    stack_flow.ensure_brick_piles(conn)


# ---------- 出砖申请（入待检匣） ----------

def create_exit_order(
    conn,
    *,
    exit_code: str,
    shift_id: int,
    brick_count: int,
    pile_code: str,
    required_checks: int,
    note: str,
    actor: str,
) -> dict:
    if not exit_code or not exit_code.strip():
        raise PolicyError("出砖单号不能为空")
    shift = press_batch_flow.get_shift(conn, shift_id)
    if not shift:
        raise LookupError("压砖机次不存在")
    if not shift.get("batched"):
        raise PolicyError("压砖机次未结批，禁止登记出砖申请")

    count = int(brick_count or shift.get("brick_count") or 0)
    if count <= 0:
        raise PolicyError("出砖砖数须为正（先在压砖页录入实际砖数并结批）")
    required = int(required_checks or exit_moist_flow.EXIT_REQUIRED_CHECKS)
    if not (1 <= required <= 20):
        raise PolicyError("快测齐套项数须在 1..20 之间")
    pile = (pile_code or "").strip() or stack_flow.DEMO_BRICK_PILE["pile_code"]

    if store.fetchone(conn, "SELECT id FROM brick_exit_orders WHERE exit_code=?", (exit_code,)):
        raise PolicyError(f"出砖单号已存在: {exit_code}")

    now = now_iso()
    cur = conn.execute(
        """INSERT INTO brick_exit_orders(
             exit_code, shift_id, brick_count, pile_code, required_checks, status,
             note, applicant, stamp_code, released_at, release_actor, created_at)
           VALUES (?,?,?,?,?,'待检',?,?, '','','',?)""",
        (exit_code.strip(), shift_id, count, pile, required, note or "", actor, now),
    )
    eid = cur.lastrowid
    store.write_journal(
        conn,
        actor,
        "exit.apply",
        f"exit:{eid}",
        {"exit_code": exit_code, "shift_id": shift_id, "brick_count": count,
         "required_checks": required, "pile_code": pile},
    )
    conn.commit()
    return get_exit_detail(conn, eid)


# ---------- 读模型 ----------

def _order_base(conn, where: str, args: tuple) -> dict | None:
    return store.fetchone(
        conn,
        f"""
        SELECT o.*, s.shift_code, s.batched AS shift_batched,
               m.machine_code,
               st.id AS stamp_pk, st.stamp_code AS stamp_ref,
               st.received_count AS stamp_received, st.required_checks AS stamp_required,
               st.moisture_avg AS stamp_avg, st.actor AS stamp_actor,
               st.created_at AS stamp_at
        FROM brick_exit_orders o
        JOIN press_shifts s ON s.id = o.shift_id
        JOIN press_machines m ON m.id = s.machine_id
        LEFT JOIN exit_release_stamps st ON st.exit_id = o.id
        WHERE {where}
        """,
        args,
    )


def _shape_order(conn, row: dict) -> dict:
    joint = exit_moist_flow.joint_status(conn, row["id"])
    stamp = None
    if row.get("stamp_pk"):
        stamp = {
            "id": row["stamp_pk"],
            "stamp_code": row["stamp_ref"],
            "received_count": row["stamp_received"],
            "required_checks": row["stamp_required"],
            "moisture_avg": row["stamp_avg"],
            "actor": row["stamp_actor"],
            "created_at": row["stamp_at"],
        }
    d = {k: v for k, v in row.items() if not k.startswith("stamp_") or k == "stamp_code"}
    d["joint"] = {k: v for k, v in joint.items() if k != "receipts"}
    d["stamp"] = stamp
    # 正式放行以章行为准（订单上的 status/stamp_code 可能被脏刷成幻象）
    d["formal_released"] = stamp is not None
    d["releasable"] = bool(joint["releasable"] and stamp is None)
    return d


def list_exit_orders(conn) -> list[dict]:
    rows = store.fetchall(
        conn,
        """
        SELECT o.*, s.shift_code, s.batched AS shift_batched,
               m.machine_code,
               st.id AS stamp_pk, st.stamp_code AS stamp_ref,
               st.received_count AS stamp_received, st.required_checks AS stamp_required,
               st.moisture_avg AS stamp_avg, st.actor AS stamp_actor,
               st.created_at AS stamp_at
        FROM brick_exit_orders o
        JOIN press_shifts s ON s.id = o.shift_id
        JOIN press_machines m ON m.id = s.machine_id
        LEFT JOIN exit_release_stamps st ON st.exit_id = o.id
        ORDER BY o.id DESC
        """,
    )
    return [_shape_order(conn, r) for r in rows]


def get_exit_detail(conn, exit_id: int) -> dict | None:
    row = _order_base(conn, "o.id=?", (exit_id,))
    if not row:
        return None
    shaped = _shape_order(conn, row)
    shaped["joint"]["receipts"] = exit_moist_flow.list_receipts(conn, exit_id)
    shaped["joint_checks"] = exit_moist_flow.list_joint_checks(conn, exit_id)
    return shaped


# ---------- 唯一正式放行写口（甲物化） ----------

def release_exit(
    conn,
    *,
    exit_id: int,
    stamp_code: str | None = None,
    actor: str,
) -> dict:
    with _RELEASE_GUARD:
        order = store.fetchone(
            conn, "SELECT * FROM brick_exit_orders WHERE id=?", (exit_id,)
        )
        if not order:
            raise LookupError("出砖单不存在")

        # 争用键「出砖快测锁」：与锁争用服务对接，留 won/lost 痕迹
        mutex.acquire(conn, EXIT_LOCK, actor)
        try:
            # 锁内重读，防止持锁等待期间状态已被另一工班物化
            order = store.fetchone(
                conn, "SELECT * FROM brick_exit_orders WHERE id=?", (exit_id,)
            )
            if not order:
                raise LookupError("出砖单不存在")
            existing = store.fetchone(
                conn, "SELECT * FROM exit_release_stamps WHERE exit_id=?", (exit_id,)
            )
            if existing:
                raise ConflictError(
                    f"出砖单 {order['exit_code']} 已盖放行章 "
                    f"{existing['stamp_code']}，禁止重复双放"
                )

            # 齐套闸：现算回执；不通过则在任何放行写入之前拒绝（章零写入）
            joint = exit_moist_flow.joint_status(conn, exit_id)
            assert_exit_joint_ready(joint)

            code = (stamp_code or "").strip() or (
                f"FX-{order['exit_code']}-{secrets.token_hex(3).upper()}"
            )
            if store.fetchone(conn, "SELECT id FROM exit_release_stamps WHERE stamp_code=?", (code,)):
                raise ConflictError(f"放行章号已存在: {code}")
            now = now_iso()

            # —— 甲物化：章 / 状态 / 砖垛账 / 日志 同一事务 ——
            try:
                cur = conn.execute(
                    """INSERT INTO exit_release_stamps(
                         stamp_code, exit_id, received_count, required_checks,
                         moisture_avg, actor, created_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        code,
                        exit_id,
                        joint["received"],
                        joint["required"],
                        joint["avg_pct"],
                        actor,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                conn.rollback()
                raise ConflictError("出砖单放行章唯一约束冲突，禁止双放") from exc
            stamp_id = cur.lastrowid

            upd = conn.execute(
                """UPDATE brick_exit_orders
                      SET status='已放行', stamp_code=?, released_at=?, release_actor=?
                    WHERE id=? AND status='待检'""",
                (code, now, actor, exit_id),
            )
            if upd.rowcount != 1:
                conn.rollback()
                raise ConflictError("出砖单状态已变更，正式放行未生效（禁止覆盖）")

            stack_flow.apply_brick_exit(
                conn,
                pile_code=order["pile_code"],
                brick_count=int(order["brick_count"]),
                exit_id=exit_id,
                stamp_id=stamp_id,
                actor=actor,
                note=f"出砖放行章 {code}",
            )
            store.write_journal(
                conn,
                actor,
                "exit.release",
                f"exit:{exit_id}",
                {
                    "stamp_code": code,
                    "exit_code": order["exit_code"],
                    "received": joint["received"],
                    "required": joint["required"],
                    "avg_pct": joint["avg_pct"],
                    "brick_count": int(order["brick_count"]),
                    "pile_code": order["pile_code"],
                    "lock": EXIT_LOCK,
                },
            )
            conn.commit()
            return get_exit_detail(conn, exit_id)
        finally:
            mutex.release(conn, EXIT_LOCK, actor)


# ---------- 出砖页看板 ----------

def exit_board(conn) -> dict:
    orders = list_exit_orders(conn)
    piles = stack_flow.list_brick_piles(conn)
    stamp_total = int(
        store.fetchone(conn, "SELECT COUNT(*) AS n FROM exit_release_stamps")["n"]
    )
    return {
        "lock_name": EXIT_LOCK,
        "orders": orders,
        "piles": piles,
        "ledger": stack_flow.list_brick_pile_ledger(conn)[:30],
        "summary": {
            "exit_total": len(orders),
            "pending": sum(1 for o in orders if not o["formal_released"]),
            "releasable": sum(1 for o in orders if o["releasable"]),
            "released": sum(1 for o in orders if o["formal_released"]),
            "stamp_count": stamp_total,
            "brick_in_piles": sum(int(p["brick_count"]) for p in piles),
        },
    }
