"""垛码入库与垛余吨账。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import calorific_flow
from backend.policy import PolicyError, assert_formal_cert


def list_stacks(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM stack_pallets ORDER BY stack_code")


def get_stack(conn, stack_id: int) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM stack_pallets WHERE id=?", (stack_id,))


def create_stack(
    conn,
    *,
    stack_code: str,
    yard_slot: str,
    cap_tons: float,
    actor: str,
) -> dict:
    now = datetime.now(timezone.utc).isoformat()
    cur = conn.execute(
        """INSERT INTO stack_pallets(stack_code, yard_slot, cap_tons, remain_tons, status, updated_at)
           VALUES (?,?,?,0,'空垛',?)""",
        (stack_code, yard_slot, cap_tons, now),
    )
    sid = cur.lastrowid
    store.write_journal(conn, actor, "stack.create", f"stack:{sid}", {"stack_code": stack_code})
    conn.commit()
    return get_stack(conn, sid)


def list_intakes(conn, stack_id: int | None = None) -> list[dict]:
    if stack_id is None:
        return store.fetchall(
            conn,
            """
            SELECT i.*, st.stack_code, c.cert_code, c.grade
            FROM stack_intakes i
            JOIN stack_pallets st ON st.id=i.stack_id
            JOIN calorific_certs c ON c.id=i.cert_id
            ORDER BY i.id DESC
            """,
        )
    return store.fetchall(
        conn,
        """
        SELECT i.*, st.stack_code, c.cert_code, c.grade
        FROM stack_intakes i
        JOIN stack_pallets st ON st.id=i.stack_id
        JOIN calorific_certs c ON c.id=i.cert_id
        WHERE i.stack_id=?
        ORDER BY i.id DESC
        """,
        (stack_id,),
    )


def intake_to_stack(
    conn,
    *,
    intake_code: str,
    stack_id: int,
    cert_id: int,
    tons_in: float,
    as_shadow: bool,
    actor: str,
) -> dict:
    stack = get_stack(conn, stack_id)
    if not stack:
        raise LookupError("垛不存在")
    cert = calorific_flow.get_cert(conn, cert_id)
    if not cert:
        raise LookupError("热值证不存在")
    if float(tons_in) <= 0:
        raise PolicyError("入库吨须为正")
    if not as_shadow:
        assert_formal_cert(cert)
    if float(stack["remain_tons"]) + float(tons_in) > float(stack["cap_tons"]) + 1e-9:
        raise PolicyError("超过垛容量")

    now = datetime.now(timezone.utc).isoformat()
    status = "影子" if as_shadow else "正式"
    cur = conn.execute(
        """INSERT INTO stack_intakes(
             intake_code, stack_id, cert_id, tons_in, is_shadow, status, operator, created_at
           ) VALUES (?,?,?,?,?,?,?,?)""",
        (
            intake_code,
            stack_id,
            cert_id,
            tons_in,
            1 if as_shadow else 0,
            status,
            actor,
            now,
        ),
    )
    iid = cur.lastrowid
    if not as_shadow:
        new_rem = float(stack["remain_tons"]) + float(tons_in)
        st_label = "在储" if new_rem < float(stack["cap_tons"]) * 0.95 else "满垛"
        conn.execute(
            "UPDATE stack_pallets SET remain_tons=?, status=?, updated_at=? WHERE id=?",
            (new_rem, st_label, now, stack_id),
        )
    store.write_journal(
        conn,
        actor,
        "stack.intake",
        f"intake:{iid}",
        {"tons": tons_in, "shadow": as_shadow},
    )
    conn.commit()
    return store.fetchone(conn, "SELECT * FROM stack_intakes WHERE id=?", (iid,))


def stack_board(conn) -> dict:
    stacks = list_stacks(conn)
    tons = sum(float(s["remain_tons"]) for s in stacks)
    return {
        "stack_count": len(stacks),
        "remain_tons_total": round(tons, 2),
        "stacks": stacks[:12],
    }


# ---------- peatbriq-09 · 砖垛库存（按砖数账，出砖放行同事务入账） ----------

DEMO_BRICK_PILE = {
    "pile_code": "BRK-砖垛甲",
    "yard_slot": "压砖车间外·甲砖垛",
    "cap_bricks": 50000,
}


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def ensure_brick_piles(conn) -> None:
    """幂等补齐演示砖垛（老库启动时也能获得 f09 库存主数据）。"""
    now = _now_iso()
    conn.execute(
        """INSERT OR IGNORE INTO brick_piles(pile_code, yard_slot, cap_bricks, brick_count, status, updated_at)
           VALUES (?,?,?,0,'空垛',?)""",
        (
            DEMO_BRICK_PILE["pile_code"],
            DEMO_BRICK_PILE["yard_slot"],
            DEMO_BRICK_PILE["cap_bricks"],
            now,
        ),
    )
    conn.execute(
        """INSERT OR IGNORE INTO brick_piles(pile_code, yard_slot, cap_bricks, brick_count, status, updated_at)
           VALUES (?,?,?,0,'空垛',?)""",
        ("BRK-砖垛乙", "棚内·乙砖垛", 30000, now),
    )
    conn.commit()


def list_brick_piles(conn) -> list[dict]:
    return store.fetchall(conn, "SELECT * FROM brick_piles ORDER BY pile_code")


def get_brick_pile(conn, pile_code: str) -> dict | None:
    return store.fetchone(conn, "SELECT * FROM brick_piles WHERE pile_code=?", (pile_code,))


def create_brick_pile(
    conn,
    *,
    pile_code: str,
    yard_slot: str,
    cap_bricks: int,
    actor: str,
) -> dict:
    if not pile_code or not pile_code.strip():
        raise PolicyError("砖垛编码不能为空")
    if int(cap_bricks) <= 0:
        raise PolicyError("砖垛容量须为正整数")
    if get_brick_pile(conn, pile_code):
        raise PolicyError(f"砖垛编码已存在: {pile_code}")
    now = _now_iso()
    cur = conn.execute(
        """INSERT INTO brick_piles(pile_code, yard_slot, cap_bricks, brick_count, status, updated_at)
           VALUES (?,?,?,0,'空垛',?)""",
        (pile_code, yard_slot or "", int(cap_bricks), now),
    )
    pid = cur.lastrowid
    store.write_journal(conn, actor, "brick_pile.create", f"brick_pile:{pid}", {"pile_code": pile_code})
    conn.commit()
    return store.fetchone(conn, "SELECT * FROM brick_piles WHERE id=?", (pid,))


def list_brick_pile_ledger(conn, pile_id: int | None = None) -> list[dict]:
    if pile_id is None:
        return store.fetchall(
            conn,
            """
            SELECT bl.*, bp.pile_code, o.exit_code, st.stamp_code
            FROM brick_pile_ledgers bl
            JOIN brick_piles bp ON bp.id=bl.pile_id
            LEFT JOIN brick_exit_orders o ON o.id=bl.exit_id
            LEFT JOIN exit_release_stamps st ON st.id=bl.stamp_id
            ORDER BY bl.id DESC
            """,
        )
    return store.fetchall(
        conn,
        """
        SELECT bl.*, bp.pile_code, o.exit_code, st.stamp_code
        FROM brick_pile_ledgers bl
        JOIN brick_piles bp ON bp.id=bl.pile_id
        LEFT JOIN brick_exit_orders o ON o.id=bl.exit_id
        LEFT JOIN exit_release_stamps st ON st.id=bl.stamp_id
        WHERE bl.pile_id=?
        ORDER BY bl.id DESC
        """,
        (pile_id,),
    )


def apply_brick_exit(
    conn,
    *,
    pile_code: str,
    brick_count: int,
    exit_id: int,
    stamp_id: int,
    actor: str,
    note: str = "",
) -> dict:
    """出砖放行事务内调用：砖数入垛并写台账。

    刻意不 commit —— 必须与放行章、出砖单状态在同一事务提交（甲物化）。
    砖垛不存在时按出砖单指定编码自动建垛。
    """
    brick_count = int(brick_count)
    if brick_count <= 0:
        raise PolicyError("出砖砖数须为正")
    now = _now_iso()
    pile = get_brick_pile(conn, pile_code)
    if not pile:
        cur = conn.execute(
            """INSERT INTO brick_piles(pile_code, yard_slot, cap_bricks, brick_count, status, updated_at)
               VALUES (?, '出砖自动建垛', 100000, 0, '空垛', ?)""",
            (pile_code, now),
        )
        pile_id = cur.lastrowid
        pile = store.fetchone(conn, "SELECT * FROM brick_piles WHERE id=?", (pile_id,))
    else:
        pile_id = int(pile["id"])

    new_count = int(pile["brick_count"]) + brick_count
    cap = int(pile["cap_bricks"])
    if new_count > cap + 0:
        raise PolicyError(f"砖垛 {pile_code} 容量不足：现 {pile['brick_count']} + {brick_count} > {cap}")
    status = "在垛" if new_count < cap else "满垛"
    conn.execute(
        "UPDATE brick_piles SET brick_count=?, status=?, updated_at=? WHERE id=?",
        (new_count, status, now, pile_id),
    )
    cur = conn.execute(
        """INSERT INTO brick_pile_ledgers(
             pile_id, exit_id, stamp_id, change_bricks, direction, operator, note, created_at)
           VALUES (?,?,?,?, '入垛', ?, ?, ?)""",
        (pile_id, exit_id, stamp_id, brick_count, actor, note, now),
    )
    return {"pile_id": pile_id, "ledger_id": cur.lastrowid, "brick_count": new_count}


def brick_stack_board(conn) -> dict:
    piles = list_brick_piles(conn)
    return {
        "pile_count": len(piles),
        "brick_total": sum(int(p["brick_count"]) for p in piles),
        "piles": piles[:12],
    }