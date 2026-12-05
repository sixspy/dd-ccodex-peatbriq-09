# peatbriq · 泥炭压砖燃料台

**所属领域**：其它垂类  
**子方向**：泥炭·压砖结批与热值检定发运

贯通湿基采掘登记 → 晾晒含水采集 → 压砖机次结批 → 热值检定出证 → 垛码入库 → 发运扣垛吨。

## 技术栈

- FastAPI + SQLite（环境变量 `PEATBRIQ_DB`，默认 `data/peatbriq.db`）
- Vue 3 CDN（顶栏导航）+ 静态多页 + 原生 JS 表单，泥炭褐/苔藓绿英雄区
- Docker 单服务，宿主机端口 **13440**

## 演示账号

| 工号 | 口令 | 角色 |
| --- | --- | --- |
| `briquer` | `peat-demo` | 压砖工（可写） |
| `viewer` | `peat-demo` | 只读巡察 |

## 一键起（交付）

```bash
cd projects/30-peatbriq
docker compose up -d --build
```

浏览器打开 http://localhost:13440/login.html

## 本机开发 / 测试

```bash
cd projects/30-peatbriq
pip install -r requirements.txt
uvicorn app:app --reload --port 13440
pytest -q
python scripts/loc_count.py
python scripts/race_pb_f09_exit.py
```

## 业务不变量

1. 采掘塘未核清湿吨 → 禁止挂晾晒架次  
2. 晾晒架未收杆 → 禁止接入压砖机次  
3. 机次未结批 → 禁止出具**正式**热值证（影子证可试算）  
4. 无合格正式热值证 → 禁止垛入库与发运扣吨  
5. 外置氧弹热量计 / 含水快测仪默认为空桩，须联机或手工录入并留痕
6. **（peatbriq-09）出砖放行须含水快测回执齐套**：出砖申请先入待检匣，
   每单回执数达到 `required_checks` 且全部 ≤ 放行上限 26.0% 才判「齐套合格」；
   正式放行只走唯一写口——齐套核验、`exit_release_stamps` 放行章、出砖单转已放行、
   砖垛入账同事务提交，**缺快测则放行章零写入**；争用键「出砖快测锁」+
   `exit_release_stamps.exit_id` 唯一约束保证一单一章、双放不成。
   看板/页面只认回执事实与章行，假联检记录、脏刷的已放行状态、假库存均不能翻成可放。

## peatbriq-09 事故钉桩

事故：质检拒签现场发现「出砖缺含水快测仍被放行联检」。主链路定为
**压砖 → 出砖 → 含水快测联检**，鉴权令牌沿用登录 Bearer 令牌。

- 物化选定**甲**：快测齐套核验与出砖放行章同事务，缺快测则放行章零写入
  （待检匣为 `brick_exit_orders.status='待检'` 读模型；正式放行栏只认章表行）。
- 新增后端：`backend/exit_moist_flow.py`（快测联检服务）、
  `backend/exit_flow.py`（出砖放行服务，锁键 `出砖快测锁`）；
  `backend/store.py` 增 f09 六表；`backend/stack_flow.py` 增砖垛库存（砖数账）。
- 新增页面：`frontend/moisture.html`（含水快测页）、`frontend/exit.html`（出砖页），
  导航页序：快测页 → 出砖页 → 压砖页 → 总览页 → 登录页。
- 回归测试（`pytest` 自动收集 `pb_f09_*.py`）：
  - `tests/pb_f09_exit_moist.py`：甲红钉桩——缺测/分项不足/超标零章，齐套原子放行；
  - `tests/pb_f09_mirage_exit.py`：幻象钉桩——假联检过、假出砖可走、假库存已出分测
    不能把缺测刷成可放；页序走查与页面资源契约；
  - `tests/pb_f09_race_exit.py`：争用钉桩——屏障并发双放/三放恰好一成余 409、一单一章。
- 争用复现脚本：`python scripts/race_pb_f09_exit.py [--workers 3]`
  （独立临时库 + TestClient 屏障竞放，输出 `RACE_RESULT: PASS/FAIL`，退出码即结论）。

## 后端模块（≥5）

`cut_flow` `dry_flow` `press_batch_flow` `calorific_flow` `stack_flow` `ship_flow`
`exit_flow` `exit_moist_flow`
`calorimeter_stub` `moisture_stub` · `store` `identity` `mutex` `policy` · `peat_rules` `domain_ref`

## 前端视图（≥3）

总览、湿基采掘、晾晒含水、机次结批、**出砖放行**、**含水快测**、热值检定、垛码入库、发运扣垛、外置空桩（10 页）