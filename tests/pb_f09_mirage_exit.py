"""peatbriq-09 · 乙路钉桩：出砖页不得把「缺快测」刷成「可放」。

三类幻象夹具（mirage）专打只读看板/页面的可信度：
1. 假联检过：直接插入一条 verdict=联检通过 的联检记录，但回执不齐；
2. 假出砖可走：直接把出砖单 status 刷成已放行并写了假章号，却没有正式放行章行；
3. 假库存已出分测：直接插入砖垛库存与台账，声称已出砖入垛，但快测只是分项/缺失。

断言：页面所依赖的 /api/exit-board、/api/exit-moisture/board 永远以
``exit_moisture_receipts`` 回执事实与 ``exit_release_stamps`` 章行为准；
幻象行不能把缺测单翻成 releasable，不能产生放行章；页面静态资源与渲染逻辑
必须使用服务端 ``releasable`` / ``stamp`` 字段决定放行栏与按钮。

页序按事故指定顺序走查：快测页 → 出砖页 → 压砖页 → 总览页 → 登录页。
"""
from __future__ import annotations

import uuid

import app as app_mod

PAGE_ORDER = [
    ("/moisture.html", "moisture", "含水快测"),
    ("/exit.html", "exit", "出砖放行"),
    ("/press.html", "press", "机次结批"),
    ("/index.html", "home", "总览"),
    ("/login.html", "login", "登录"),
]


def _uid() -> str:
    return uuid.uuid4().hex[:8]


def _prepare_batched_shift(client, auth, tag: str):
    u = _uid()
    reg = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": f"CL-F09MIR-{tag}-{u}",
            "pit_id": 2,
            "wet_tons": 10.0,
            "fibre_grade": "草本",
        },
    )
    assert reg.status_code == 200, reg.text
    ledger_id = reg.json()["id"]

    rack = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": f"DR-F09MIR-{tag}-{u}",
            "drying_mode": "露天条架",
            "ledger_ids": [ledger_id],
            "note": "mirage",
        },
    )
    assert rack.status_code == 200, rack.text
    rack_id = rack.json()["id"]

    assert (
        client.post(
            "/api/dry-readings",
            headers=auth,
            json={"rack_id": rack_id, "moisture_pct": 23.0, "use_stub": False},
        ).status_code
        == 200
    )
    assert client.post(f"/api/racks/{rack_id}/close", headers=auth).status_code == 200

    shift = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": f"SH-F09MIR-{tag}-{u}",
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": 200,
            "note": "",
        },
    )
    assert shift.status_code == 200, shift.text
    shift_id = shift.json()["id"]
    assert (
        client.patch(
            f"/api/shifts/{shift_id}/bricks", headers=auth, json={"brick_count": 240}
        ).status_code
        == 200
    )
    assert client.post(f"/api/shifts/{shift_id}/batch", headers=auth).status_code == 200
    return shift_id


def _create_exit(client, auth, shift_id: int, tag: str, *, required: int = 3):
    r = client.post(
        "/api/exit-orders",
        headers=auth,
        json={
            "exit_code": f"EX-F09MIR-{tag}-{_uid()}",
            "shift_id": shift_id,
            "brick_count": 240,
            "required_checks": required,
            "note": "缺快测却出砖",
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def _plant_mirage(conn, real_exit_id: int, shift_id: int, real_code: str):
    """直接写入三类幻象数据（模拟旧链路/脏数据的假成功信号）。"""
    now = "2026-12-05T08:00:00+00:00"
    # 1) 假联检过：一条凭空的“联检通过”记录，背后无齐套回执
    conn.execute(
        """INSERT INTO exit_joint_checks(
             check_code, exit_id, required_checks, received_count, moisture_avg,
             verdict, operator, created_at)
           VALUES (?,?,?,3,22.0,'联检通过','ghost-inspector',?)""",
        (f"JC-MIRAGE-FAKE-{_uid()}", real_exit_id, 3, now),
    )
    # 2) 假出砖可走：订单状态/章号被直接刷成已放行，但放行章表无行
    phantom_code = f"EX-F09MIR-PHANTOM-{_uid()}"
    cur = conn.execute(
        """INSERT INTO brick_exit_orders(
             exit_code, shift_id, brick_count, pile_code, required_checks, status,
             note, applicant, stamp_code, released_at, release_actor, created_at)
           VALUES (?,?,?, 'BRK-MIRAGE-STOCK', 3, '已放行',
                   '幻象：页面曾把缺测刷成可放', 'ghost', 'FAKE-STAMP-NO-ROW',
                   ?, 'ghost', ?)""",
        (phantom_code, shift_id, 240, now, now),
    )
    phantom_id = cur.lastrowid
    # 3) 假库存已出分测：砖垛账面 888 砖 + 台账，挂在幻象单上
    conn.execute(
        """INSERT INTO brick_piles(
             pile_code, yard_slot, cap_bricks, brick_count, status, updated_at)
           VALUES ('BRK-MIRAGE-STOCK', '幻象砖垛', 100000, 888, '在垛', ?)""",
        (now,),
    )
    pile_id = conn.execute(
        "SELECT id FROM brick_piles WHERE pile_code='BRK-MIRAGE-STOCK'"
    ).fetchone()["id"]
    conn.execute(
        """INSERT INTO brick_pile_ledgers(
             pile_id, exit_id, stamp_id, change_bricks, direction, operator, note, created_at)
           VALUES (?,?,NULL,888,'入垛','ghost','假库存已出分测',?)""",
        (pile_id, phantom_id, now),
    )
    conn.commit()
    return phantom_id, phantom_code


# ---------- 页序与页面壳 ----------

def test_page_order_walk_shells_and_assets(client):
    for path, page, title_kw in PAGE_ORDER:
        r = client.get(path)
        assert r.status_code == 200, f"{path} 应可访问"
        assert f'data-page="{page}"' in r.text, f"{path} 缺少 data-page={page}"
        assert title_kw in r.text, f"{path} 页面应含标题关键词 {title_kw}"
        assert "/assets/app.js" in r.text
        assert "/assets/api.js" in r.text

    app_js = client.get("/assets/app.js")
    assert app_js.status_code == 200
    js = app_js.text
    assert "renderMoisture" in js and "renderExit" in js
    # 出砖页放行判定必须读服务端齐套/章字段，而不是本地假信号
    assert "releasable" in js
    assert "formal_released" in js or "r.stamp" in js
    assert "/api/exit-board" in js
    assert "/api/exit-moisture/board" in js

    shell = client.get("/assets/vue-shell.js").text
    assert "/moisture.html" in shell and "含水快测" in shell
    assert "/exit.html" in shell and "出砖放行" in shell


def test_pages_are_protected_by_token_boot(client):
    # 页面本身是静态壳可打开；数据接口无令牌一律 401（令牌沿用）
    assert client.get("/moisture.html").status_code == 200
    assert client.get("/exit.html").status_code == 200
    assert client.get("/api/exit-board").status_code == 401
    assert client.get("/api/exit-moisture/board").status_code == 401
    assert client.get("/api/exit-orders").status_code == 401


# ---------- 幻象不能把缺测刷成可放 ----------

def test_mirage_signals_cannot_mark_missing_moisture_releasable(client, auth):
    shift_id = _prepare_batched_shift(client, auth, "MIR")
    real = _create_exit(client, auth, shift_id, "REAL", required=3)
    real_id = real["id"]
    real_code = real["exit_code"]

    # 真实单只有 1 条回执（分项未齐）
    r = client.post(
        "/api/exit-moisture/receipts",
        headers=auth,
        json={"exit_id": real_id, "moisture_pct": 22.2, "sample_slot": "样位-1"},
    )
    assert r.status_code == 200, r.text

    conn = app_mod.db()
    phantom_id, phantom_code = _plant_mirage(conn, real_id, shift_id, real_code)

    board = client.get("/api/exit-board", headers=auth).json()
    by_id = {o["id"]: o for o in board["orders"]}

    # 真实缺测单：尽管存在假联检通过记录，看板仍判缺测、不可放、无章
    real_row = by_id[real_id]
    assert real_row["joint"]["received"] == 1
    assert real_row["joint"]["required"] == 3
    assert real_row["joint"]["complete"] is False
    assert real_row["joint"]["verdict"] == "缺测"
    assert real_row["joint"]["releasable"] is False
    assert real_row["releasable"] is False
    assert real_row["formal_released"] is False
    assert real_row["stamp"] is None

    # 幻象单：status 被刷成已放行、有假章号，但章表无行 → 不算正式放行
    phantom_row = by_id[phantom_id]
    assert phantom_row["status"] == "已放行"  # 脏数据原样可见
    assert phantom_row["stamp_code"] == "FAKE-STAMP-NO-ROW"
    assert phantom_row["formal_released"] is False
    assert phantom_row["stamp"] is None
    assert phantom_row["releasable"] is False  # 无回执，绝不可再放

    # 快测页看板同样以回执为准
    mboard = client.get("/api/exit-moisture/board", headers=auth).json()
    m_real = next(o for o in mboard["orders"] if o["id"] == real_id)
    assert m_real["joint"]["releasable"] is False
    assert mboard["summary"]["missing"] >= 1

    # 对真实缺测单与幻象单发起放行：均被齐套闸拒绝，且零章写入
    for eid in (real_id, phantom_id):
        rel = client.post(f"/api/exit-orders/{eid}/release", headers=auth, json={})
        assert rel.status_code == 400, (eid, rel.text)
        stamps = conn.execute(
            "SELECT COUNT(*) AS n FROM exit_release_stamps WHERE exit_id=?", (eid,)
        ).fetchone()["n"]
        assert int(stamps) == 0

    # 全局仍无任何正式放行章（三类幻象都没有物化章）
    total_stamps = conn.execute("SELECT COUNT(*) AS n FROM exit_release_stamps").fetchone()["n"]
    assert int(total_stamps) == 0

    # 假库存行原样可查（账面是脏数据事实），但不进入放行汇总的章/砖增量口径
    piles = client.get("/api/brick-piles", headers=auth).json()
    mirage_pile = next(p for p in piles["piles"] if p["pile_code"] == "BRK-MIRAGE-STOCK")
    assert int(mirage_pile["brick_count"]) == 888
    assert board["summary"]["stamp_count"] == 0
    assert board["summary"]["released"] == 0


def test_exit_page_board_marks_complete_set_releasable_after_receipts(client, auth):
    """页面刷新语义：补齐齐套回执后同一看板字段翻为可放（服务端计算，非页面刷假）。"""
    shift_id = _prepare_batched_shift(client, auth, "FLIP")
    order = _create_exit(client, auth, shift_id, "FLIP", required=2)
    exit_id = order["id"]

    def board_row():
        board = client.get("/api/exit-board", headers=auth).json()
        return next(o for o in board["orders"] if o["id"] == exit_id)

    assert board_row()["releasable"] is False

    for pct in (21.9, 22.6):
        r = client.post(
            "/api/exit-moisture/receipts",
            headers=auth,
            json={"exit_id": exit_id, "moisture_pct": pct},
        )
        assert r.status_code == 200, r.text

    row = board_row()
    assert row["joint"]["complete"] is True
    assert row["joint"]["verdict"] == "齐套合格"
    assert row["joint"]["releasable"] is True
    assert row["releasable"] is True
    assert row["formal_released"] is False
