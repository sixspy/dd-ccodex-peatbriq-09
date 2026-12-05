"""SQLite 存储：建表、连接、种子。泥炭压砖原创表结构。"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "peatbriq.db"
SEED = ROOT / "fixtures" / "seed.json"


def resolve_db() -> Path:
    env = os.environ.get("PEATBRIQ_DB")
    return Path(env) if env else DEFAULT_DB


def open_db(path: Path | None = None) -> sqlite3.Connection:
    p = path or resolve_db()
    p.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(p), check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    return c


DDL = """
CREATE TABLE IF NOT EXISTS staff_accounts (
  id INTEGER PRIMARY KEY,
  login_name TEXT NOT NULL UNIQUE,
  pass_hash TEXT NOT NULL,
  display TEXT NOT NULL,
  role_code TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cut_pits (
  id INTEGER PRIMARY KEY,
  pit_code TEXT NOT NULL UNIQUE,
  zone_name TEXT NOT NULL,
  wet_reserve_t REAL NOT NULL DEFAULT 0,
  cleared INTEGER NOT NULL DEFAULT 0,
  cleared_at TEXT DEFAULT '',
  operator TEXT DEFAULT '',
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cut_ledgers (
  id INTEGER PRIMARY KEY,
  ledger_code TEXT NOT NULL UNIQUE,
  pit_id INTEGER NOT NULL REFERENCES cut_pits(id),
  wet_tons REAL NOT NULL,
  fibre_grade TEXT NOT NULL DEFAULT '混合',
  status TEXT NOT NULL DEFAULT '在塘',
  operator TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dry_racks (
  id INTEGER PRIMARY KEY,
  rack_code TEXT NOT NULL UNIQUE,
  drying_mode TEXT NOT NULL DEFAULT '露天条架',
  target_moisture REAL NOT NULL DEFAULT 35,
  closed INTEGER NOT NULL DEFAULT 0,
  closed_at TEXT DEFAULT '',
  avg_moisture REAL,
  operator TEXT DEFAULT '',
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rack_ledger_links (
  id INTEGER PRIMARY KEY,
  rack_id INTEGER NOT NULL REFERENCES dry_racks(id),
  ledger_id INTEGER NOT NULL REFERENCES cut_ledgers(id),
  wet_tons REAL NOT NULL,
  UNIQUE(rack_id, ledger_id)
);

CREATE TABLE IF NOT EXISTS dry_readings (
  id INTEGER PRIMARY KEY,
  rack_id INTEGER NOT NULL REFERENCES dry_racks(id),
  seq INTEGER NOT NULL,
  moisture_pct REAL NOT NULL,
  source TEXT NOT NULL DEFAULT '手工',
  captured_at TEXT NOT NULL,
  UNIQUE(rack_id, seq)
);

CREATE TABLE IF NOT EXISTS press_machines (
  id INTEGER PRIMARY KEY,
  machine_code TEXT NOT NULL UNIQUE,
  profile_name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT '空闲',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS press_shifts (
  id INTEGER PRIMARY KEY,
  shift_code TEXT NOT NULL UNIQUE,
  machine_id INTEGER NOT NULL REFERENCES press_machines(id),
  batched INTEGER NOT NULL DEFAULT 0,
  batch_token TEXT DEFAULT '',
  batched_at TEXT DEFAULT '',
  brick_count INTEGER NOT NULL DEFAULT 0,
  feed_tons REAL NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT '进行中',
  operator TEXT DEFAULT '',
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shift_rack_links (
  id INTEGER PRIMARY KEY,
  shift_id INTEGER NOT NULL REFERENCES press_shifts(id),
  rack_id INTEGER NOT NULL REFERENCES dry_racks(id),
  dry_tons REAL NOT NULL,
  UNIQUE(shift_id, rack_id)
);

CREATE TABLE IF NOT EXISTS calorific_samples (
  id INTEGER PRIMARY KEY,
  shift_id INTEGER NOT NULL REFERENCES press_shifts(id),
  seq INTEGER NOT NULL,
  mj_per_kg REAL NOT NULL,
  moisture_pct REAL NOT NULL,
  source TEXT NOT NULL DEFAULT '手工',
  captured_at TEXT NOT NULL,
  UNIQUE(shift_id, seq)
);

CREATE TABLE IF NOT EXISTS calorific_certs (
  id INTEGER PRIMARY KEY,
  cert_code TEXT NOT NULL UNIQUE,
  shift_id INTEGER NOT NULL REFERENCES press_shifts(id),
  grade TEXT NOT NULL,
  mj_per_kg REAL NOT NULL,
  moisture_pct REAL NOT NULL,
  is_shadow INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT '正式',
  operator TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stack_pallets (
  id INTEGER PRIMARY KEY,
  stack_code TEXT NOT NULL UNIQUE,
  yard_slot TEXT NOT NULL,
  cap_tons REAL NOT NULL,
  remain_tons REAL NOT NULL,
  status TEXT NOT NULL DEFAULT '空垛',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stack_intakes (
  id INTEGER PRIMARY KEY,
  intake_code TEXT NOT NULL UNIQUE,
  stack_id INTEGER NOT NULL REFERENCES stack_pallets(id),
  cert_id INTEGER NOT NULL REFERENCES calorific_certs(id),
  tons_in REAL NOT NULL,
  is_shadow INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT '正式',
  operator TEXT DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ship_dispatches (
  id INTEGER PRIMARY KEY,
  dispatch_code TEXT NOT NULL UNIQUE,
  stack_id INTEGER NOT NULL REFERENCES stack_pallets(id),
  cert_id INTEGER NOT NULL REFERENCES calorific_certs(id),
  tons_out REAL NOT NULL,
  berth TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  operator TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS mutex_holders (
  lock_name TEXT PRIMARY KEY,
  holder TEXT NOT NULL,
  generation INTEGER NOT NULL,
  expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mutex_traces (
  id INTEGER PRIMARY KEY,
  lock_name TEXT NOT NULL,
  actor TEXT NOT NULL,
  outcome TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_journal (
  id INTEGER PRIMARY KEY,
  actor TEXT NOT NULL,
  verb TEXT NOT NULL,
  subject TEXT NOT NULL,
  payload TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stub_calorimeter (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  linked INTEGER NOT NULL DEFAULT 0,
  last_mj_kg REAL,
  updated_at TEXT
);

CREATE TABLE IF NOT EXISTS stub_moisture_meter (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  linked INTEGER NOT NULL DEFAULT 0,
  last_pct REAL,
  updated_at TEXT
);

-- ===== peatbriq-09 · 压砖出砖缺含水快测联检 =====
-- 出砖单（压砖机次结批后的出砖申请；未齐套前停在「待检」待检匣）
CREATE TABLE IF NOT EXISTS brick_exit_orders (
  id INTEGER PRIMARY KEY,
  exit_code TEXT NOT NULL UNIQUE,
  shift_id INTEGER NOT NULL REFERENCES press_shifts(id),
  brick_count INTEGER NOT NULL DEFAULT 0,
  pile_code TEXT NOT NULL DEFAULT 'BRK-砖垛甲',
  required_checks INTEGER NOT NULL DEFAULT 3,
  status TEXT NOT NULL DEFAULT '待检',
  note TEXT NOT NULL DEFAULT '',
  applicant TEXT NOT NULL DEFAULT '',
  stamp_code TEXT NOT NULL DEFAULT '',
  released_at TEXT NOT NULL DEFAULT '',
  release_actor TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

-- 出砖含水快测回执（联检分项；同一出砖单按 seq 齐套）
CREATE TABLE IF NOT EXISTS exit_moisture_receipts (
  id INTEGER PRIMARY KEY,
  receipt_code TEXT NOT NULL UNIQUE,
  exit_id INTEGER NOT NULL REFERENCES brick_exit_orders(id),
  seq INTEGER NOT NULL,
  sample_slot TEXT NOT NULL DEFAULT '',
  moisture_pct REAL NOT NULL,
  verdict TEXT NOT NULL DEFAULT '合格',
  source TEXT NOT NULL DEFAULT '手工',
  operator TEXT NOT NULL DEFAULT '',
  captured_at TEXT NOT NULL,
  UNIQUE(exit_id, seq)
);

-- 快测联检记录（仅齐套合格时由联检服务写入；不能替代回执事实作放行依据）
CREATE TABLE IF NOT EXISTS exit_joint_checks (
  id INTEGER PRIMARY KEY,
  check_code TEXT NOT NULL UNIQUE,
  exit_id INTEGER NOT NULL REFERENCES brick_exit_orders(id),
  required_checks INTEGER NOT NULL,
  received_count INTEGER NOT NULL,
  moisture_avg REAL NOT NULL,
  verdict TEXT NOT NULL,
  operator TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

-- 出砖放行章（正式放行物化；一出砖单至多一枚，UNIQUE(exit_id) 是双放硬闸）
CREATE TABLE IF NOT EXISTS exit_release_stamps (
  id INTEGER PRIMARY KEY,
  stamp_code TEXT NOT NULL UNIQUE,
  exit_id INTEGER NOT NULL UNIQUE REFERENCES brick_exit_orders(id),
  received_count INTEGER NOT NULL,
  required_checks INTEGER NOT NULL,
  moisture_avg REAL NOT NULL,
  actor TEXT NOT NULL,
  created_at TEXT NOT NULL
);

-- 砖垛库存（按砖数计；仅正式放行同事务入账）
CREATE TABLE IF NOT EXISTS brick_piles (
  id INTEGER PRIMARY KEY,
  pile_code TEXT NOT NULL UNIQUE,
  yard_slot TEXT NOT NULL DEFAULT '',
  cap_bricks INTEGER NOT NULL DEFAULT 100000,
  brick_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT '空垛',
  updated_at TEXT NOT NULL
);

-- 砖垛出入台账（放行入垛 / 后续出垛）
CREATE TABLE IF NOT EXISTS brick_pile_ledgers (
  id INTEGER PRIMARY KEY,
  pile_id INTEGER NOT NULL REFERENCES brick_piles(id),
  exit_id INTEGER REFERENCES brick_exit_orders(id),
  stamp_id INTEGER REFERENCES exit_release_stamps(id),
  change_bricks INTEGER NOT NULL,
  direction TEXT NOT NULL DEFAULT '入垛',
  operator TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
"""


def as_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def fetchall(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def fetchone(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> dict[str, Any] | None:
    return as_dict(conn.execute(sql, args).fetchone())


def write_journal(
    conn: sqlite3.Connection,
    actor: str,
    verb: str,
    subject: str,
    payload: dict[str, Any] | None = None,
) -> None:
    from datetime import datetime, timezone

    conn.execute(
        "INSERT INTO event_journal(actor, verb, subject, payload, created_at) VALUES (?,?,?,?,?)",
        (
            actor,
            verb,
            subject,
            json.dumps(payload or {}, ensure_ascii=False),
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(DDL)
    conn.commit()


def load_seed(conn: sqlite3.Connection) -> None:
    if fetchone(conn, "SELECT id FROM cut_pits LIMIT 1"):
        return
    if not SEED.is_file():
        return
    data = json.loads(SEED.read_text(encoding="utf-8"))
    for u in data.get("staff", []):
        conn.execute(
            "INSERT INTO staff_accounts(login_name, pass_hash, display, role_code) VALUES (?,?,?,?)",
            (u["login_name"], u["pass_hash"], u["display"], u["role_code"]),
        )
    for p in data.get("pits", []):
        conn.execute(
            """INSERT INTO cut_pits(pit_code, zone_name, wet_reserve_t, cleared, cleared_at, operator, note, created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                p["pit_code"],
                p["zone_name"],
                p.get("wet_reserve_t", 0),
                p.get("cleared", 0),
                p.get("cleared_at", ""),
                p.get("operator", ""),
                p.get("note", ""),
                p["created_at"],
            ),
        )
    for led in data.get("ledgers", []):
        conn.execute(
            """INSERT INTO cut_ledgers(ledger_code, pit_id, wet_tons, fibre_grade, status, operator, created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                led["ledger_code"],
                led["pit_id"],
                led["wet_tons"],
                led.get("fibre_grade", "混合"),
                led.get("status", "在塘"),
                led.get("operator", ""),
                led["created_at"],
            ),
        )
    for m in data.get("machines", []):
        conn.execute(
            """INSERT INTO press_machines(machine_code, profile_name, status, updated_at)
               VALUES (?,?,?,?)""",
            (
                m["machine_code"],
                m["profile_name"],
                m.get("status", "空闲"),
                m["updated_at"],
            ),
        )
    for s in data.get("stacks", []):
        conn.execute(
            """INSERT INTO stack_pallets(stack_code, yard_slot, cap_tons, remain_tons, status, updated_at)
               VALUES (?,?,?,?,?,?)""",
            (
                s["stack_code"],
                s["yard_slot"],
                s["cap_tons"],
                s.get("remain_tons", 0),
                s.get("status", "空垛"),
                s["updated_at"],
            ),
        )
    for r in data.get("racks", []):
        conn.execute(
            """INSERT INTO dry_racks(rack_code, drying_mode, target_moisture, closed, closed_at, avg_moisture,
                 operator, note, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                r["rack_code"],
                r.get("drying_mode", "露天条架"),
                r.get("target_moisture", 35),
                r.get("closed", 0),
                r.get("closed_at", ""),
                r.get("avg_moisture"),
                r.get("operator", ""),
                r.get("note", ""),
                r["created_at"],
            ),
        )
    for bp in data.get("brick_piles", []):
        conn.execute(
            """INSERT INTO brick_piles(pile_code, yard_slot, cap_bricks, brick_count, status, updated_at)
               VALUES (?,?,?,?,?,?)""",
            (
                bp["pile_code"],
                bp.get("yard_slot", ""),
                bp.get("cap_bricks", 100000),
                bp.get("brick_count", 0),
                bp.get("status", "空垛"),
                bp["updated_at"],
            ),
        )
    conn.execute(
        "INSERT OR IGNORE INTO stub_calorimeter(id, linked, last_mj_kg, updated_at) VALUES (1,0,NULL,NULL)"
    )
    conn.execute(
        "INSERT OR IGNORE INTO stub_moisture_meter(id, linked, last_pct, updated_at) VALUES (1,0,NULL,NULL)"
    )
    conn.commit()


def bootstrap(path: Path | None = None) -> sqlite3.Connection:
    conn = open_db(path)
    init_schema(conn)
    load_seed(conn)
    return conn