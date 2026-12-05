/** 泥炭压砖燃料台 · 页内逻辑 */
(function () {
  const PAGE = document.body.dataset.page || "home";
  const main = document.getElementById("main");
  const flashEl = document.getElementById("flash");

  function flash(msg, kind) {
    if (!flashEl) return;
    flashEl.className = "flash " + (kind || "");
    flashEl.textContent = msg;
    flashEl.hidden = !msg;
  }

  function el(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function tableFrom(rows, cols) {
    if (!rows || !rows.length) return "<p class='muted'>暂无记录</p>";
    let h = "<table class='data'><thead><tr>";
    cols.forEach((c) => {
      h += `<th>${c.label}</th>`;
    });
    h += "</tr></thead><tbody>";
    rows.forEach((row) => {
      h += "<tr>";
      cols.forEach((c) => {
        const v = c.fmt ? c.fmt(row) : row[c.key];
        h += `<td>${v ?? ""}</td>`;
      });
      h += "</tr>";
    });
    h += "</tbody></table>";
    return h;
  }

  async function renderHome() {
    const [dash, meta] = await Promise.all([API.get("/api/dashboard"), API.get("/api/meta")]);
    const chain = (meta.trace_chain || [])
      .map((s) => `<span>${s}</span>`)
      .join("");
    main.innerHTML = `
      <div class="card"><h2>主链路追溯</h2><div class="chain">${chain}</div>
      <p class="muted">${meta.blurb || ""}</p></div>
      <div class="grid">
        <div class="card"><h2>湿基采掘</h2><div class="stat">${dash.cut.wet_tons_total}</div>
          <span class="muted">累计湿吨 · 已清塘 ${dash.cut.cleared_count}/${dash.cut.pit_count}</span></div>
        <div class="card"><h2>晾晒架次</h2><div class="stat">${dash.dry.open_racks}</div>
          <span class="muted">进行中 / 共 ${dash.dry.rack_total} 架</span></div>
        <div class="card"><h2>压砖机次</h2><div class="stat">${dash.press.batched_count}</div>
          <span class="muted">已结批</span></div>
        <div class="card"><h2>出砖待检</h2><div class="stat">${(dash.exit && dash.exit.summary.pending) ?? 0}</div>
          <span class="muted">待检匣 · 齐套可放 ${(dash.exit && dash.exit.summary.releasable) ?? 0}</span></div>
        <div class="card"><h2>出砖放行章</h2><div class="stat">${(dash.exit && dash.exit.summary.released) ?? 0}</div>
          <span class="muted">缺快测零章 · 锁「出砖快测锁」</span></div>
        <div class="card"><h2>砖垛砖数</h2><div class="stat">${(dash.exit && dash.exit.summary.brick_in_piles) ?? 0}</div>
          <span class="muted">正式放行入账</span></div>
        <div class="card"><h2>垛场余吨</h2><div class="stat">${dash.stack.remain_tons_total}</div>
          <span class="muted">垛位 ${dash.stack.stack_count}</span></div>
        <div class="card"><h2>累计发运</h2><div class="stat">${dash.ship.shipped_tons}</div>
          <span class="muted">扣垛吨</span></div>
        <div class="card"><h2>外置仪器</h2>
          <p>热量计：<span class="badge ${dash.calorimeter.linked ? "ok" : "warn"}">${dash.calorimeter.linked ? "已联" : "空桩"}</span></p>
          <p>含水仪：<span class="badge ${dash.moisture_meter.linked ? "ok" : "warn"}">${dash.moisture_meter.linked ? "已联" : "空桩"}</span></p>
        </div>
      </div>
      <div class="card handbook"><h2>作业手册</h2><ul>
        ${(meta.handbook || []).map((b) => `<li><strong>${b.title}</strong> — ${b.body}</li>`).join("")}
      </ul></div>`;
  }

  async function renderCut() {
    const pits = await API.get("/api/pits");
    const ledgers = await API.get("/api/ledgers");
    const zones = await API.get("/api/ref/zones");
    const zoneOpts = zones.map((z) => `<option value="${z.zone}">${z.zone}</option>`).join("");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>新建采掘塘</h2>
          <form class="inline" id="form-pit">
            <label>塘号<input name="pit_code" required /></label>
            <label>采区<select name="zone_name">${zoneOpts}</select></label>
            <label>预报湿吨<input name="wet_reserve_t" type="number" step="0.1" required /></label>
            <label>备注<input name="note" /></label>
            <button type="submit">登记塘</button>
          </form>
        </div>
        <div class="card">
          <h2>湿基采掘单</h2>
          <form class="inline" id="form-ledger">
            <label>单号<input name="ledger_code" required /></label>
            <label>塘<select name="pit_id">${pits.map((p) => `<option value="${p.id}">${p.pit_code}</option>`).join("")}</select></label>
            <label>湿吨<input name="wet_tons" type="number" step="0.1" required /></label>
            <label>品级<input name="fibre_grade" value="混合" /></label>
            <button type="submit">登记湿吨</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>采掘塘一览</h2>
        ${tableFrom(pits, [
          { key: "pit_code", label: "塘号" },
          { key: "zone_name", label: "采区" },
          { key: "wet_reserve_t", label: "余量预报" },
          {
            key: "cleared",
            label: "核清",
            fmt: (r) =>
              r.cleared
                ? "<span class='badge ok'>已清</span>"
                : "<span class='badge warn'>未清</span>",
          },
          { key: "operator", label: "工长" },
        ])}
        <p class="muted">未核清塘禁止挂晾晒架次。</p>
        <div id="pit-actions"></div>
      </div>
      <div class="card">
        <h2>采掘单</h2>
        ${tableFrom(ledgers, [
          { key: "ledger_code", label: "单号" },
          { key: "pit_code", label: "塘" },
          { key: "wet_tons", label: "湿吨" },
          { key: "fibre_grade", label: "纤维品级" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    const act = document.getElementById("pit-actions");
    pits
      .filter((p) => !p.cleared)
      .forEach((p) => {
        const b = el("button", "secondary", `核清 ${p.pit_code}`);
        b.type = "button";
        b.onclick = async () => {
          try {
            await API.post(`/api/pits/${p.id}/clear`, {});
            flash("已核清湿吨", "ok");
            renderCut();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        act.appendChild(b);
      });
    document.getElementById("form-pit").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/pits", Object.fromEntries(fd));
        flash("采掘塘已登记", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-ledger").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const body = Object.fromEntries(fd);
      body.pit_id = parseInt(body.pit_id, 10);
      body.wet_tons = parseFloat(body.wet_tons);
      try {
        await API.post("/api/ledgers", body);
        flash("采掘单已入账", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderDry() {
    const racks = await API.get("/api/racks");
    const ledgers = await API.get("/api/ledgers");
    const elig = ledgers.filter((l) => l.cleared && l.status !== "晾晒中");
    main.innerHTML = `
      <div class="card">
        <h2>开晾晒架次</h2>
        <form class="inline" id="form-rack">
          <label>架号<input name="rack_code" required /></label>
          <label>模式<select name="drying_mode">
            <option>露天条架</option><option>棚内翻晒</option><option>热风辅助</option>
          </select></label>
          <label>挂接采掘单<select name="ledger_id">${elig.map((l) => `<option value="${l.id}">${l.ledger_code}</option>`).join("")}</select></label>
          <label>备注<input name="note" /></label>
          <button type="submit">开架</button>
        </form>
      </div>
      <div class="card">
        <h2>含水采集</h2>
        <form class="inline" id="form-moist">
          <label>架次<select name="rack_id">${racks.filter((r) => !r.closed).map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>手工含水%<input name="moisture_pct" type="number" step="0.1" /></label>
          <label><input name="use_stub" type="checkbox" /> 用快测仪空桩</label>
          <button type="submit">记含水</button>
        </form>
      </div>
      <div class="card">
        <h2>晾晒架一览</h2>
        ${tableFrom(racks, [
          { key: "rack_code", label: "架号" },
          { key: "drying_mode", label: "模式" },
          { key: "target_moisture", label: "目标%" },
          {
            key: "closed",
            label: "收杆",
            fmt: (r) => (r.closed ? `已收 ${r.avg_moisture?.toFixed?.(1) ?? r.avg_moisture}%` : "进行中"),
          },
        ])}
        <div id="rack-close"></div>
      </div>`;
    const rc = document.getElementById("rack-close");
    racks
      .filter((r) => !r.closed)
      .forEach((r) => {
        const b = el("button", "", `收杆 ${r.rack_code}`);
        b.onclick = async () => {
          try {
            await API.post(`/api/racks/${r.id}/close`, {});
            flash("架次已收杆", "ok");
            renderDry();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        rc.appendChild(b);
      });
    document.getElementById("form-rack").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const lid = parseInt(fd.get("ledger_id"), 10);
      try {
        await API.post("/api/racks", {
          rack_code: fd.get("rack_code"),
          drying_mode: fd.get("drying_mode"),
          ledger_ids: [lid],
          note: fd.get("note") || "",
        });
        flash("晾晒架已开启", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-moist").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dry-readings", {
          rack_id: parseInt(fd.get("rack_id"), 10),
          moisture_pct: fd.get("moisture_pct") ? parseFloat(fd.get("moisture_pct")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("含水已采集", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderPress() {
    const machines = await API.get("/api/machines");
    const racks = (await API.get("/api/racks")).filter((r) => r.closed);
    const shifts = await API.get("/api/shifts");
    main.innerHTML = `
      <div class="card">
        <h2>开压砖机次</h2>
        <form class="inline" id="form-shift">
          <label>机次号<input name="shift_code" required /></label>
          <label>机台<select name="machine_id">${machines.map((m) => `<option value="${m.id}">${m.machine_code}</option>`).join("")}</select></label>
          <label>晾晒架<select name="rack_id">${racks.map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>计划砖数<input name="brick_plan" type="number" value="300" /></label>
          <button type="submit">开机次</button>
        </form>
      </div>
      <div class="card">
        <h2>结批</h2>
        <p class="muted">须先录入实际砖数，再点结批。未结批禁止正式热值证。
          结批后的砖走出砖链：<a href="/exit.html">出砖放行（待检匣/盖章）</a> →
          <a href="/moisture.html">含水快测联检（回执齐套）</a>；缺快测回执不得盖放行章。</p>
        <div id="shift-ops"></div>
      </div>
      <div class="card">
        <h2>机次列表</h2>
        ${tableFrom(shifts, [
          { key: "shift_code", label: "机次" },
          { key: "machine_code", label: "机台" },
          { key: "brick_count", label: "砖数" },
          { key: "feed_tons", label: "投料干吨" },
          {
            key: "batched",
            label: "结批",
            fmt: (r) => (r.batched ? `<span class="badge ok">${r.batch_token}</span>` : "进行中"),
          },
        ])}
      </div>`;
    const ops = document.getElementById("shift-ops");
    shifts
      .filter((s) => !s.batched)
      .forEach((s) => {
        const wrap = el("div", "inline");
        const inp = el("input");
        inp.type = "number";
        inp.value = s.brick_count || s.brick_plan || 100;
        const b1 = el("button", "", "记砖数");
        b1.onclick = async () => {
          try {
            await API.patch(`/api/shifts/${s.id}/bricks`, { brick_count: parseInt(inp.value, 10) });
            flash("砖数已更新", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        const b2 = el("button", "secondary", "结批");
        b2.onclick = async () => {
          try {
            await API.post(`/api/shifts/${s.id}/batch`, {});
            flash("机次已结批", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        wrap.append(`机次 ${s.shift_code} `, inp, b1, b2);
        ops.appendChild(wrap);
      });
    document.getElementById("form-shift").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/shifts", {
          shift_code: fd.get("shift_code"),
          machine_id: parseInt(fd.get("machine_id"), 10),
          rack_ids: [parseInt(fd.get("rack_id"), 10)],
          brick_plan: parseInt(fd.get("brick_plan"), 10) || 0,
          note: "",
        });
        flash("机次已开启", "ok");
        renderPress();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderCalorific() {
    const shifts = await API.get("/api/shifts");
    const certs = await API.get("/api/certs");
    const open = shifts.filter((s) => s.batched || true);
    main.innerHTML = `
      <div class="card">
        <h2>热值采样</h2>
        <form class="inline" id="form-sample">
          <label>机次<select name="shift_id">${open.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label>绑水%<input name="moisture_pct" type="number" step="0.1" value="22" required /></label>
          <label>手工 MJ/kg<input name="mj_per_kg" type="number" step="0.01" /></label>
          <label><input name="use_stub" type="checkbox" checked /> 热量计空桩</label>
          <button type="submit">记样</button>
        </form>
      </div>
      <div class="card">
        <h2>出热值证</h2>
        <form class="inline" id="form-cert">
          <label>证号<input name="cert_code" required /></label>
          <label>机次<select name="shift_id">${shifts.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label><input name="as_shadow" type="checkbox" /> 影子证</label>
          <button type="submit">出证</button>
        </form>
        <p class="muted">正式证须机次已结批。影子证不能垛入库或发运。</p>
      </div>
      <div class="card">
        <h2>热值证列表</h2>
        ${tableFrom(certs, [
          { key: "cert_code", label: "证号" },
          { key: "shift_code", label: "机次" },
          { key: "grade", label: "档位" },
          { key: "mj_per_kg", label: "MJ/kg" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-sample").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/cal-samples", {
          shift_id: parseInt(fd.get("shift_id"), 10),
          moisture_pct: parseFloat(fd.get("moisture_pct")),
          mj_per_kg: fd.get("mj_per_kg") ? parseFloat(fd.get("mj_per_kg")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("热值样已记", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-cert").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/certs", {
          cert_code: fd.get("cert_code"),
          shift_id: parseInt(fd.get("shift_id"), 10),
          as_shadow: fd.get("as_shadow") === "on",
        });
        flash("热值证已出", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStack() {
    const stacks = await API.get("/api/stacks");
    const certs = (await API.get("/api/certs")).filter((c) => !c.is_shadow && c.status === "正式");
    const intakes = await API.get("/api/intakes");
    main.innerHTML = `
      <div class="card">
        <h2>垛码入库</h2>
        <form class="inline" id="form-intake">
          <label>入库单<input name="intake_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code}</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_in" type="number" step="0.1" required /></label>
          <button type="submit">入库</button>
        </form>
      </div>
      <div class="card">
        <h2>垛位</h2>
        ${tableFrom(stacks, [
          { key: "stack_code", label: "垛码" },
          { key: "yard_slot", label: "场位" },
          { key: "remain_tons", label: "余吨" },
          { key: "cap_tons", label: "容量" },
          { key: "status", label: "状态" },
        ])}
      </div>
      <div class="card">
        <h2>入库记录</h2>
        ${tableFrom(intakes, [
          { key: "intake_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "cert_code", label: "热值证" },
          { key: "tons_in", label: "吨" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-intake").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/intakes", {
          intake_code: fd.get("intake_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_in: parseFloat(fd.get("tons_in")),
          as_shadow: false,
        });
        flash("已垛入库", "ok");
        renderStack();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderShip() {
    const stacks = (await API.get("/api/stacks")).filter((s) => s.remain_tons > 0);
    const certs = (await API.get("/api/certs")).filter(
      (c) => !c.is_shadow && c.status === "正式" && (c.grade === "优燃" || c.grade === "合格")
    );
    const rows = await API.get("/api/dispatches");
    const berths = await API.get("/api/ref/berths");
    main.innerHTML = `
      <div class="card">
        <h2>发运扣垛</h2>
        <form class="inline" id="form-ship">
          <label>发运单<input name="dispatch_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code} (${s.remain_tons}t)</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_out" type="number" step="0.1" required /></label>
          <label>泊位<select name="berth">${berths.map((b) => `<option>${b.berth}</option>`).join("")}</select></label>
          <button type="submit">扣垛发运</button>
        </form>
        <p class="muted">无合格正式热值证禁止扣吨。</p>
      </div>
      <div class="card">
        <h2>发运记录</h2>
        ${tableFrom(rows, [
          { key: "dispatch_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "tons_out", label: "吨" },
          { key: "berth", label: "泊位" },
          { key: "grade", label: "证档" },
        ])}
      </div>`;
    document.getElementById("form-ship").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dispatches", {
          dispatch_code: fd.get("dispatch_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_out: parseFloat(fd.get("tons_out")),
          berth: fd.get("berth"),
        });
        flash("发运已记账", "ok");
        renderShip();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStubs() {
    const cal = await API.get("/api/stubs/calorimeter");
    const moist = await API.get("/api/stubs/moisture");
    const mutex = await API.get("/api/mutex");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>氧弹热量计空桩</h2>
          <p>联机：${cal.linked ? "是" : "否"} · 最近 ${cal.last_mj_kg ?? "—"} MJ/kg</p>
          <form class="inline" id="form-cal">
            <label><input name="linked" type="checkbox" ${cal.linked ? "checked" : ""}/> 联机</label>
            <label>MJ/kg<input name="last_mj_kg" type="number" step="0.01" value="${cal.last_mj_kg ?? 19}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
        <div class="card">
          <h2>含水快测仪空桩</h2>
          <p>联机：${moist.linked ? "是" : "否"} · 最近 ${moist.last_pct ?? "—"} %</p>
          <form class="inline" id="form-mst">
            <label><input name="linked" type="checkbox" ${moist.linked ? "checked" : ""}/> 联机</label>
            <label>含水%<input name="last_pct" type="number" step="0.1" value="${moist.last_pct ?? 25}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>互斥痕迹</h2>
        ${tableFrom(mutex.traces || [], [
          { key: "lock_name", label: "锁" },
          { key: "actor", label: "工号" },
          { key: "outcome", label: "结果" },
          { key: "created_at", label: "时间" },
        ])}
      </div>`;
    document.getElementById("form-cal").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/calorimeter", {
        linked: fd.get("linked") === "on",
        last_mj_kg: parseFloat(fd.get("last_mj_kg")),
      });
      flash("热量计桩已更新", "ok");
      renderStubs();
    };
    document.getElementById("form-mst").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/moisture", {
        linked: fd.get("linked") === "on",
        last_pct: parseFloat(fd.get("last_pct")),
      });
      flash("含水仪桩已更新", "ok");
      renderStubs();
    };
  }

  function gateBadge(j) {
    j = j || {};
    if (j.releasable) return "<span class='badge ok'>齐套合格</span>";
    if (j.verdict === "超标拒签") return "<span class='badge err'>超标拒签</span>";
    return `<span class='badge warn'>缺测 ${j.received || 0}/${j.required || 0}</span>`;
  }

  async function renderMoisture() {
    const board = await API.get("/api/exit-moisture/board");
    const meter = board.meter || {};
    const s = board.summary || {};
    main.innerHTML = `
      <div class="card">
        <h2>含水快测联检 · 回执采集</h2>
        <p>快测仪：${meter.linked ? "<span class='badge ok'>已联机</span>" : "<span class='badge warn'>空桩未联机</span>"}
          最近读数 <strong>${meter.last_pct ?? "—"}%</strong> · 出砖放行上限 <strong>${board.max_pct}%</strong>
          · <a href="/stubs.html">去外置空桩页联机/设读数 →</a></p>
        <form class="inline" id="form-exit-moist">
          <label>出砖单<select name="exit_id">${(board.orders || [])
            .map((o) => `<option value="${o.id}">${o.exit_code}（${o.shift_code}）</option>`)
            .join("")}</select></label>
          <label>样位/砖排<input name="sample_slot" placeholder="如 A-01" /></label>
          <label>快测含水%<input name="moisture_pct" type="number" step="0.1" placeholder="手工值" /></label>
          <label><input name="use_stub" type="checkbox" /> 用快测仪读数</label>
          <button type="submit">记快测回执</button>
        </form>
        <p class="muted">每条回执留痕（手工/快测仪）。回执数达到齐套项数且全部不超上限，联检才判「齐套合格」；任何凭空的联检通过记录都不能替代回执。</p>
      </div>
      <div class="grid">
        <div class="card"><h2>出砖单</h2><div class="stat">${s.exit_total || 0}</div><span class="muted">已登记出砖申请</span></div>
        <div class="card"><h2>回执齐套</h2><div class="stat">${s.complete || 0}</div><span class="muted">分项数已够</span></div>
        <div class="card"><h2>齐套可放</h2><div class="stat">${s.releasable || 0}</div><span class="muted">齐套且全部合格</span></div>
        <div class="card"><h2>缺测/超标</h2><div class="stat">${(s.missing || 0) + (s.over || 0)}</div><span class="muted">缺项单 ${s.missing || 0} · 超标单 ${s.over || 0}</span></div>
      </div>
      <div class="card">
        <h2>出砖单齐套状态</h2>
        <div id="moist-rows"></div>
      </div>
      <div class="card">
        <h2>最近快测回执</h2>
        ${tableFrom(board.recent_receipts || [], [
          { key: "captured_at", label: "时间", fmt: (r) => (r.captured_at || "").replace("T", " ").slice(0, 16) },
          { key: "exit_code", label: "出砖单" },
          { key: "seq", label: "分项" },
          { key: "sample_slot", label: "样位" },
          { key: "moisture_pct", label: "含水%" },
          { key: "verdict", label: "判定", fmt: (r) => (r.verdict === "合格" ? "<span class='badge ok'>合格</span>" : "<span class='badge err'>超标</span>") },
          { key: "source", label: "来源" },
          { key: "operator", label: "工号" },
        ])}
      </div>`;

    const rowsWrap = document.getElementById("moist-rows");
    const orders = board.orders || [];
    if (!orders.length) {
      rowsWrap.innerHTML = "<p class='muted'>暂无出砖单，请先在出砖页登记。</p>";
    }
    orders.forEach((o) => {
      const j = o.joint || {};
      const row = el("div", "exit-row");
      row.innerHTML = `
        <div class="exit-row-main">
          <strong>${o.exit_code}</strong>
          <span class="muted">机次 ${o.shift_code} · ${o.brick_count} 砖 · 目标 ${o.pile_code}</span>
          <span>齐套 ${j.received || 0}/${j.required || 0} 项 ${gateBadge(j)}
            ${j.avg_pct != null ? `· 均值 ${j.avg_pct}%` : ""}</span>
          <span class="muted">出砖单状态：${o.status}${o.status === "已放行" ? "（已有放行章）" : ""}</span>
        </div>`;
      const b = el("button", j.releasable && o.status !== "已放行" ? "" : "secondary", "发起联检");
      b.type = "button";
      b.disabled = !(j.releasable && o.status !== "已放行");
      if (b.disabled) b.title = o.status === "已放行" ? "该单已放行" : `回执未齐套/超标（${j.received || 0}/${j.required || 0}）`;
      b.onclick = async () => {
        b.disabled = true;
        try {
          const res = await API.post("/api/exit-moisture/joint-check", { exit_id: o.id });
          flash(`联检记录 ${res.check.check_code}：${res.check.verdict}`, "ok");
          renderMoisture();
        } catch (e) {
          flash(e.message, "err");
          renderMoisture();
        }
      };
      row.appendChild(b);
      rowsWrap.appendChild(row);
    });

    document.getElementById("form-exit-moist").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/exit-moisture/receipts", {
          exit_id: parseInt(fd.get("exit_id"), 10),
          moisture_pct: fd.get("moisture_pct") ? parseFloat(fd.get("moisture_pct")) : null,
          use_stub: fd.get("use_stub") === "on",
          sample_slot: fd.get("sample_slot") || "",
        });
        flash("含水快测回执已留痕", "ok");
        renderMoisture();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderExit() {
    const [board, shifts] = await Promise.all([
      API.get("/api/exit-board"),
      API.get("/api/shifts"),
    ]);
    const batched = shifts.filter((s) => s.batched);
    const piles = board.piles || [];
    const s = board.summary || {};
    main.innerHTML = `
      <div class="card">
        <h2>出砖申请 · 入待检匣</h2>
        <p class="muted">机次结批后登记出砖单；快测回执齐套前，正式放行栏不生效。
          唯一放行写口采用甲物化：<strong>齐套核验 + 出砖放行章 + 砖垛入账同事务</strong>，
          缺快测则放行章零写入；争用键 <code>${board.lock_name || "出砖快测锁"}</code> 串行双放、一单一章。</p>
        <form class="inline" id="form-exit">
          <label>出砖单号<input name="exit_code" required placeholder="EX-F09-..." /></label>
          <label>压砖机次<select name="shift_id">${batched
            .map((x) => `<option value="${x.id}">${x.shift_code}（${x.brick_count}砖）</option>`)
            .join("")}</select></label>
          <label>出砖砖数<input name="brick_count" type="number" value="300" min="1" /></label>
          <label>目标砖垛<select name="pile_code">
            ${piles.map((p) => `<option value="${p.pile_code}">${p.pile_code}（现 ${p.brick_count} 砖）</option>`).join("")}
            <option value="">放行时自动建垛</option>
          </select></label>
          <label>齐套项数<input name="required_checks" type="number" value="3" min="1" max="20" /></label>
          <button type="submit">登记出砖单</button>
        </form>
        <p class="muted">还没有已结批机次？先到 <a href="/press.html">压砖页</a> 记砖数并结批，再到
          <a href="/moisture.html">含水快测页</a> 录齐套回执。</p>
      </div>
      <div class="grid">
        <div class="card"><h2>待检匣</h2><div class="stat">${s.pending || 0}</div><span class="muted">无正式放行章的出砖单</span></div>
        <div class="card"><h2>齐套可放</h2><div class="stat">${s.releasable || 0}</div><span class="muted">快测齐套合格</span></div>
        <div class="card"><h2>已盖放行章</h2><div class="stat">${s.released || 0}</div><span class="muted">放行章 ${s.stamp_count || 0} 枚（一单一章）</span></div>
        <div class="card"><h2>砖垛砖数</h2><div class="stat">${s.brick_in_piles || 0}</div><span class="muted">仅正式放行同事务入账</span></div>
      </div>
      <div class="card">
        <h2>出砖单与正式放行栏</h2>
        <div id="exit-rows"></div>
        <p class="muted">放行栏只认放行章行（<code>exit_release_stamps</code>）：订单状态即使被脏刷成「已放行」、
          带假章号，只要章表无行就显示「无正式章」且不可再放——幻象联检/假出砖/假库存均不能把缺测刷成可放。</p>
      </div>
      <div class="card">
        <h2>砖垛库存</h2>
        ${tableFrom(piles, [
          { key: "pile_code", label: "砖垛码" },
          { key: "yard_slot", label: "场位" },
          { key: "brick_count", label: "砖数" },
          { key: "cap_bricks", label: "容量(砖)" },
          { key: "status", label: "状态" },
        ])}
        <h2 style="margin-top:1rem">砖垛台账</h2>
        ${tableFrom(board.ledger || [], [
          { key: "created_at", label: "时间", fmt: (r) => (r.created_at || "").replace("T", " ").slice(0, 16) },
          { key: "pile_code", label: "砖垛" },
          { key: "exit_code", label: "出砖单" },
          { key: "change_bricks", label: "变动", fmt: (r) => `${r.direction === "入垛" ? "+" : ""}${r.change_bricks} 砖` },
          { key: "stamp_code", label: "放行章" },
          { key: "operator", label: "工号" },
        ])}
      </div>`;

    const wrap = document.getElementById("exit-rows");
    const orders = board.orders || [];
    if (!orders.length) {
      wrap.innerHTML = "<p class='muted'>暂无出砖单</p>";
    }
    orders.forEach((r) => {
      const j = r.joint || {};
      // 页面可放性完全由服务端现算字段决定：齐套合格且章表无行
      const canRelease = r.releasable === true && !r.stamp;
      const row = el("div", "exit-row");
      const stampCell = r.stamp
        ? `<span class="badge ok">${r.stamp.stamp_code}</span>`
        : "<span class='badge warn'>无正式章</span>";
      row.innerHTML = `
        <div class="exit-row-main">
          <strong>${r.exit_code}</strong>
          <span class="muted">机次 ${r.shift_code} · ${r.brick_count} 砖 · 目标 ${r.pile_code} · 登记 ${r.applicant || "—"}</span>
          <span>联检：${gateBadge(j)}${j.avg_pct != null ? ` 均值 ${j.avg_pct}%` : ""}</span>
          <span>正式放行栏：${stampCell}</span>
          <span class="muted">订单状态：${r.status}</span>
        </div>`;
      const btn = el("button", canRelease ? "" : "secondary",
        r.stamp ? "已放行（章已落库）" : canRelease ? "盖出砖放行章" : "缺快测·禁放");
      btn.type = "button";
      btn.disabled = !canRelease;
      btn.title = r.stamp
        ? `已有放行章 ${r.stamp.stamp_code}，禁止双放`
        : `快测未齐套（${j.received || 0}/${j.required || 0}）或判定 ${j.verdict || "缺测"}，服务端将零章拒绝`;
      btn.onclick = async () => {
        btn.disabled = true;
        try {
          const res = await API.post(`/api/exit-orders/${r.id}/release`, {});
          flash(`放行章 ${res.stamp.stamp_code} 已与齐套核验、砖垛入账同事务落库`, "ok");
          renderExit();
        } catch (e) {
          flash(e.message, "err");
          renderExit();
        }
      };
      row.appendChild(btn);
      wrap.appendChild(row);
    });

    document.getElementById("form-exit").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/exit-orders", {
          exit_code: fd.get("exit_code"),
          shift_id: parseInt(fd.get("shift_id"), 10),
          brick_count: parseInt(fd.get("brick_count") || "0", 10),
          pile_code: fd.get("pile_code") || "",
          required_checks: parseInt(fd.get("required_checks") || "3", 10),
          note: "",
        });
        flash("出砖申请已入待检匣", "ok");
        renderExit();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  function bindNav() {
    /* 顶栏由 vue-shell.js 托管 */
  }

  const routes = {
    home: renderHome,
    cut: renderCut,
    dry: renderDry,
    press: renderPress,
    exit: renderExit,
    moisture: renderMoisture,
    calorific: renderCalorific,
    stack: renderStack,
    ship: renderShip,
    stubs: renderStubs,
  };

  async function boot() {
    if (PAGE !== "login") API.requireAuth();
    bindNav();
    const fn = routes[PAGE];
    if (fn && main) {
      try {
        await fn();
      } catch (e) {
        flash(e.message, "err");
      }
    }
  }

  if (PAGE === "login") {
    const form = document.getElementById("login-form");
    if (form) {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          const res = await API.login(fd.get("login_name"), fd.get("password"));
          localStorage.setItem("peatbriq_token", res.token);
          localStorage.setItem("peatbriq_user", JSON.stringify(res.user));
          window.location.href = "/index.html";
        } catch (e) {
          flash(e.message, "err");
        }
      };
    }
  } else {
    boot();
  }
})();