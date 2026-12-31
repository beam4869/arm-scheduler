"use strict";
// This client replays archived solver output. No optimization is performed here.
const $ = (s) => document.querySelector(s);
const $$ = (s) => [...document.querySelectorAll(s)];
const { cases, meta, stability } = JSON.parse($("#payload").textContent);
const baseMethods = ["Sequential", "Greedy", "MILP", "CP-SAT"];
const state = {
  zh: document.documentElement.lang === "zh",
  view: 0,
  kind: "outage",
  size: meta.sizes.includes(8) ? 8 : meta.sizes[0],
  seed: Math.min(10, meta.seeds - 1),
  method: "CP-SAT",
  group: "all",
  batch: 0,
  selected: "",
  time: 0,
};
let timer = null;
const tr = (en, zh) => (state.zh ? zh : en);
const fmt = (n, d = 2) =>
  n == null || !Number.isFinite(n) ? "—" : n.toFixed(d);
const num = (n) => fmt(n, n < 1 ? 3 : 2);
const mean = (a) => (a.length ? a.reduce((a, b) => a + b, 0) / a.length : null);
const sorted = (a) => [...a].sort((a, b) => a - b);
const median = (a) => {
  const v = sorted(a);
  return mean([v[Math.floor((v.length - 1) / 2)], v[Math.floor(v.length / 2)]]);
};
const p95 = (a) => sorted(a)[Math.ceil(0.95 * a.length) - 1];

const percent = (x) => (x == null ? "—" : fmt(x, 1) + "%");
function evt(k) {
  return {
    all: tr("All scenarios", "全部场景"),
    repair: tr("All incidents", "所有异常"),
    base: tr("Initial plan", "初始排程"),
    outage: tr("Arm outage", "机械臂停机"),
    delay: tr("Mill overrun", "加工延迟"),
    rush: tr("Rush order", "紧急插单"),
  }[k];
}
function method(m) {
  return {
    Sequential: tr("Sequential", "顺序排程"),
    Greedy: tr("Greedy", "贪心排程"),
    MILP: "MILP",
    "CP-SAT": "CP-SAT",
    stable: tr("Min. changes", "最少改动"),
    ref: tr("Original", "原计划"),
  }[m];
}
function resource(k) {
  return tr(
    k,
    {
      "Arm A": "A 臂",
      "Arm B": "B 臂",
      "Mill 1": "铣床 1",
      "Mill 2": "铣床 2",
      Gauge: "检测台",
      Aisle: "共享区",
    }[k] || k,
  );
}
function action(k) {
  const t = k.split(".")[1];
  return {
    load: tr("Load", "上料"),
    move: tr("Transfer", "转运"),
    cut: tr("Machine", "加工"),
    check: tr("Inspect", "检测"),
  }[t];
}
function stat(k) {
  return {
    OPTIMAL: tr("Optimal", "最优解"),
    FEASIBLE: tr("Feasible", "可行解"),
    REJECTED: tr("Rejected", "校验未通过"),
    NO_PLAN: tr("No plan found", "未找到方案"),
    INFEASIBLE: tr("Infeasible", "已证无解"),
    REFERENCE: tr("Before incident", "异常前"),
    FALLBACK: tr("First pass", "第一阶段"),
  }[k];
}
function describe(c) {
  const t = c.problem.now,
    d = c.detail;
  if (c.kind === "base")
    return tr(
      "A fresh schedule with no committed operations.",
      "所有工序均可调度，尚无已执行任务。",
    );
  if (c.kind === "outage")
    return tr(
      `${d.resource} is unavailable from ${t} to ${t + d.seconds} s. Started operations stay fixed.`,
      `第 ${t} 秒，${resource(d.resource)}停机 ${d.seconds} 秒。已开始的工序保持锁定。`,
    );
  if (c.kind === "delay")
    return tr(
      `At ${t} s, ${d.task} needs ${d.seconds} extra seconds. Its start stays fixed.`,
      `第 ${t} 秒，${d.task.split(".")[0]} 的加工时间延长 ${d.seconds} 秒，开始时间不变。`,
    );
  return tr(
    `Order R01 arrives at ${t} s and must finish by ${d.deadline} s.`,
    `第 ${t} 秒收到紧急订单 R01，必须在第 ${d.deadline} 秒前完成。`,
  );
}
const colors = [
  ["#215c93", "#cce4fa"],
  ["#006458", "#b5ecdc"],
  ["#934212", "#ffdbb9"],
  ["#5e49a1", "#ddd5fb"],
  ["#765707", "#f5e4a8"],
  ["#943363", "#f7cee1"],
  ["#1c687a", "#bce6ef"],
  ["#4f7221", "#d8ecba"],
  ["#954532", "#f9d4c8"],
  ["#35579e", "#d5dfff"],
  ["#68426e", "#e9d3f1"],
  ["#786045", "#eadfd0"],
];
function tone(j) {
  const [fg, bg] =
    j[0] === "R"
      ? ["#9f213e", "#ffb9c5"]
      : colors[(Number(j.slice(1)) - 1) % colors.length];
  return `--tone:${fg};--tint:${bg}`;
}
function glyph(name) {
  const path = name.startsWith("Arm")
    ? "M3 20h10M8 20v-5l-3-4 6-7 7 4m-9 7 6-6 3 1m1-4-2 5 3 3m-3-3-3 2M6 10h1"
    : name.startsWith("Mill")
      ? "M4 20V4h16v16H4Zm0-11h16M9 9v5h6V9M7 17h10"
      : name === "Gauge"
        ? "M4 5h16v14H4zm4 7 3 3 5-6"
        : "M3 8h17l-4-4m4 12H3l4 4";
  return `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${path}"/></svg>`;
}
function selector(k, title, options, show = String) {
  return `<label>${title}<select id="${k}">${options.map((v) => `<option value="${v}" ${v === state[k] ? "selected" : ""}>${show(v)}</option>`).join("")}</select></label>`;
}
function header() {
  document.documentElement.lang = state.zh ? "zh" : "en";
  $("#nav").innerHTML = [
    tr("Schedule replay", "排程回放"),
    tr("Benchmarks", "算法对比"),
  ]
    .map(
      (name, i) =>
        `<button data-view="${i}" class="${state.view === i ? "active" : ""}" aria-pressed="${i === state.view}">${name}</button>`,
    )
    .join("");
  $("#lang").textContent = tr("中文", "English");
  $("#lang").onclick = () => {
    state.zh = !state.zh;
    render();
  };
  $$("[data-view]").forEach(
    (b) =>
      (b.onclick = () => {
        state.view = Number(b.dataset.view);
        render();
      }),
  );
}
function bindSelectors() {
  $$("select").forEach(
    (el) =>
      (el.onchange = () => {
        state[el.id] = ["size", "seed", "batch"].includes(el.id)
          ? Number(el.value)
          : el.value;
        state.selected = "";
        render();
      }),
  );
}
function save(name, text, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1500);
}
function footer() {
  return `<div class="foot"><span>${tr("Synthetic workcell · recorded runs · integer seconds", "模拟工作站 · 实验记录回放 · 时间精度为秒")}</span><span>OR-Tools ${meta.ortools} · SCIP ${meta.mip.split(" ")[1]} · ${tr("1 thread", "单线程")} · ${meta.seconds} s ${tr("per optimizer pass", "每轮求解上限")}</span></div>`;
}
function grid(headers, rows) {
  return `<div class="tablewrap"><table><thead><tr>${headers.map((h) => `<th scope="col">${h}</th>`).join("")}</tr></thead><tbody>${rows.map(([id, values]) => `<tr class="${!state.view && id === state.method ? "active" : ""}">${values.map((v) => `<td>${v}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}
const metric = (title, value, unit = "") =>
  `<div class="metric"><span>${title}</span><strong>${value}</strong><em> ${unit}</em></div>`;
const good = (k) => ["FEASIBLE", "OPTIMAL", "FALLBACK"].includes(k);
const badge = (k, cls = "tag") =>
  `<span class="${cls} ${k === "REFERENCE" ? "neutral" : good(k) ? "" : "warn"}">${stat(k)}</span>`;
function variants(c) {
  const v = { ...c.results },
    extra = stability.cases[c.id];
  if (c.reference.length)
    v.ref = {
      plan: c.reference,
      row: {
        status: "REFERENCE",
        span_s: Math.max(...c.reference.map((s) => s.end)),
        ms: null,
      },
    };
  if (extra)
    v.stable = {
      plan: extra.plan,
      row: { ...extra.row, ms: extra.row.total_ms, valid: true },
    };
  return v;
}
function note(c, out) {
  const r = out.row,
    k = r.status;
  let msg = "";
  if (k === "REJECTED") {
    const err = r.errors
      .split(" | ")
      .map((e) =>
        state.zh
          ? e
              .replace(
                /(\S+): waited (\d+)s after (\S+), limit (\d+)s/,
                "$1 在 $3 后等待 $2 秒，超过 $4 秒上限",
              )
              .replace(
                /(\S+): deadline (\d+)s missed by (\d+)s/,
                "$1 超过第 $2 秒的截止时间，迟到 $3 秒",
              )
          : e,
      );
    msg = tr("Draft only. ", "仅显示未通过校验的候选方案。") + err.join(" · ");
  } else if (k === "INFEASIBLE") {
    msg = tr(
      "No schedule meets all commitments and time windows. Inspect the original plan or try another seed.",
      "现有承诺与时间窗无法同时满足。可查看原计划或切换随机种子。",
    );
  } else if (k === "NO_PLAN") {
    msg = tr(
      "The solver found no plan within the budget. Feasibility is unknown.",
      "求解时限内未返回方案，可行性未知。",
    );
  } else if (state.method === "stable") {
    msg = tr(
      `Changes ${r.prior_changed} → ${r.changed} of ${r.eligible} pending tasks. Second pass +${num(r.additional_ms)} ms. Finish cap ${r.old_span_s} s.`,
      `在 ${r.eligible} 道待执行工序中，改动从 ${r.prior_changed} 道变为 ${r.changed} 道。第二轮增加 ${num(r.additional_ms)} 毫秒，完工上限为 ${r.old_span_s} 秒。`,
    );
  } else if (k === "REFERENCE") {
    msg = tr(
      "Shared pre-incident plan from " +
        method(c.source) +
        ". It does not include the new disruption.",
      "所有方法共用的异常前计划，来自" + method(c.source) + "，尚未应用异常。",
    );
  } else if (r.bound_s != null && k === "FEASIBLE") {
    msg =
      tr("Best bound ", "最优下界 ") +
      num(r.bound_s) +
      " s · " +
      tr("relative gap ", "相对间隙 ") +
      percent(r.gap_pct);
  } else if (state.method === "CP-SAT" && stability.cases[c.id]) {
    const a = stability.cases[c.id].row;
    msg = tr(
      `At the same finish time cap, the second pass changes ${a.changed} of ${a.eligible} pending tasks. Select “Min. changes” to compare.`,
      `在同一完工上限下，第二轮只需改动 ${a.eligible} 道待执行工序中的 ${a.changed} 道。选择“最少改动”查看方案。`,
    );
  }
  return msg
    ? `<div class="note ${good(k) || k === "REFERENCE" ? "" : "warn"}">${msg}</div>`
    : "";
}
function replay() {
  const c = cases.find(
    (x) =>
      x.size === state.size && x.seed === state.seed && x.kind === state.kind,
  );
  const v = variants(c),
    order = ["ref", ...baseMethods, "stable"].filter((k) => v[k]);
  if (!v[state.method]) state.method = "CP-SAT";
  const out = v[state.method],
    r = out.row;
  const title = tr("Workcell schedule", "双臂工作站排程");
  const filters =
    selector(
      "kind",
      tr("Scenario", "场景"),
      ["base", "outage", "delay", "rush"],
      evt,
    ) +
    selector("size", tr("Base orders", "基础订单数"), meta.sizes) +
    selector(
      "seed",
      tr("Seed", "随机种子"),
      Array.from({ length: meta.seeds }, (_, i) => i),
    );
  const buttons = order
    .map(
      (m) =>
        `<button data-pick="${m}" aria-pressed="${state.method === m}" class="${state.method === m ? "active" : ""} ${v[m].row.status === "REJECTED" ? "warn" : ""}">${method(m)}</button>`,
    )
    .join("");
  const heads = [
    tr("Method", "方法"),
    tr("Validation", "结果"),
    tr("Finish (s)", "完工 (秒)"),
    tr("Wall time (ms)", "总耗时 (毫秒)"),
    tr("Changed", "改动工序"),
    tr("Reassigned", "改派"),
    tr("Avg. shift (s)", "平均时移 (秒)"),
  ];
  const rows = order
    .filter((k) => k !== "ref")
    .map((m) => {
      const z = v[m].row;
      return [
        m,
        [
          `<button data-pick="${m}">${method(m)}</button>`,
          badge(z.status, "flag"),
          z.span_s ?? "—",
          num(z.ms),
          z.eligible ? z.changed + " / " + z.eligible : "—",
          z.swaps ?? "—",
          fmt(z.shift_s),
        ],
      ];
    });
  $("#app").innerHTML =
    `<div class="flex top"><div><h1>${title}</h1><p class="lead">${describe(c)}</p></div><div class="filters">${filters}</div></div>
 <section class="panel"><div class="barhead flex split"><div class="modes">${buttons}</div>${badge(r.status)}</div>
 <div class="metrics">${metric(tr("Finish time", "完工时间"), r.span_s ?? "—", r.span_s ? "s" : "")}${metric(tr("Planning time", "计算耗时"), num(r.ms), r.ms ? "ms" : "")}${metric(tr("Pending tasks changed", "待执行工序改动"), r.changed ?? "—", r.eligible ? "/ " + r.eligible : "")}${metric(tr("Machine changes", "设备改派"), r.swaps ?? "—")}</div>
 ${note(c, out)}<div id="gantt"></div></section>
 <section class="panel"><div class="barhead flex split"><h2>${tr("Same snapshot, different policies", "同一现场状态下的算法对比")}</h2><button id="export">${tr("Export case", "导出场景")} ↓ JSON</button></div>${grid(heads, rows)}</section>
 <div class="small">${tr("A change means a new start time or machine for an original pending task. The aisle has capacity one. Geometric collision checks are outside this model.", "改动指原有待执行工序的开始时间或设备发生改变。共享区按独占资源建模，未模拟三维碰撞。")}</div>${footer()}`;
  $$("[data-pick]").forEach(
    (b) =>
      (b.onclick = () => {
        state.method = b.dataset.pick;
        render();
      }),
  );
  $("#export").onclick = () =>
    save(
      c.id + ".json",
      JSON.stringify({ ...c, stability: stability.cases[c.id] }, null, 2),
      "application/json",
    );
  if (out.plan.length) timeline(c, out);
  bindSelectors();
}

function stop() {
  clearInterval(timer);
  timer = null;
  if ($("#play")) $("#play").textContent = tr("▶ Play", "▶ 播放");
}
function timeline(c, out) {
  const p = c.problem,
    ref = state.method === "ref",
    now = p.now;
  const tasks = Object.fromEntries(p.tasks.map((x) => [x.id, x])),
    old = Object.fromEntries(c.reference.map((s) => [s.task, s]));
  const locked = new Set(p.frozen.map((s) => s.task)),
    rows = ["Arm A", "Arm B", "Mill 1", "Mill 2", "Gauge", "Aisle"];
  const jobs = [...new Set(out.plan.map((s) => tasks[s.task].job))].sort();
  if (!jobs.includes(state.selected)) state.selected = "";
  const raw = Math.max(
    ...out.plan.map((s) => s.end),
    ...p.outages.map((o) => o.end),
    c.detail.deadline || 0,
  );
  const small = innerWidth < 630;
  const step =
    [2, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 240].find(
      (t) => raw / t <= (small ? 5 : 10),
    ) || Math.ceil(raw / 5);
  const max = step * Math.ceil(raw / step),
    pct = (x) => (100 * x) / max + "%";
  const axis = Array.from(
    { length: max / step + 1 },
    (_, i) =>
      `<span class="tick" style="left:${pct(i * step)}">${i * step}</span>`,
  ).join("");
  function content(s) {
    const k = s.task,
      task = tasks[k],
      prev = old[k],
      f = locked.has(k);
    let detail =
      task.job +
      " · " +
      action(k) +
      " · " +
      resource(s.machine) +
      " · " +
      s.start +
      "–" +
      s.end +
      " s";
    if (!ref && f) detail += tr(" · locked", " · 已锁定");
    if (
      !ref &&
      prev &&
      (s.machine !== prev.machine ||
        s.start !== prev.start ||
        s.end !== prev.end)
    )
      detail +=
        tr(" · originally ", " · 原为 ") +
        resource(prev.machine) +
        " " +
        prev.start +
        "–" +
        prev.end +
        " s";
    if (task.max_wait != null) {
      const end = out.plan.find((b) => b.task === task.after[0]).end;
      detail +=
        tr(" · wait ", " · 等待 ") +
        (s.start - end) +
        " / " +
        task.max_wait +
        " s";
    }
    if (task.deadline != null)
      detail += tr(" · due ", " · 截止 ") + task.deadline + " s";
    return detail;
  }
  const html = rows
    .map((lane) => {
      const bars = out.plan
        .filter((s) => s.machine === lane || tasks[s.task].zone === lane)
        .map((s) => {
          const j = tasks[s.task].job,
            bad = out.row.errors?.includes(s.task + ":");
          return `<button class="task ${!ref && locked.has(s.task) ? "lock" : ""} ${bad ? "fail" : ""}" style="left:${pct(s.start)};width:${pct(s.end - s.start)};${tone(j)}" data-job="${j}" data-id="${s.task}" aria-label="${content(s)}" data-tip="${content(s)}"><span>${j}</span></button>`;
        })
        .join("");
      const down = ref
        ? ""
        : p.outages
            .filter((o) => o.machine === lane)
            .map(
              (o) =>
                `<div class="down" style="left:${pct(o.start)};width:${pct(o.end - o.start)}" data-tip="${resource(lane)} · ${o.start}–${o.end} s"><span>${tr("Offline", "停机")}</span></div>`,
            )
            .join("");
      return `<div class="lane"><div class="lname">${glyph(lane)}${resource(lane)}</div><div class="track">${down}${bars}${now ? `<div class="mark" style="left:${pct(now)}"></div>` : ""}${!ref && c.detail.deadline ? `<div class="mark due" style="left:${pct(c.detail.deadline)}"></div>` : ""}<div class="mark clock" hidden></div></div></div>`;
    })
    .join("");
  const keys = jobs
    .map((j) => `<button style="${tone(j)}" data-select="${j}">${j}</button>`)
    .join("");
  $("#gantt").innerHTML =
    `<div role="group" aria-label="Gantt" class="chart" style="--grid:${pct(step)}"><div class="axis"><div>${tr("Time (s)", "时间 (秒)")}</div><div class="ruler">${axis}</div></div>${html}</div>
 <div class="playbar"><button id="play">${tr("▶ Play", "▶ 播放")}</button>
 <input aria-label="${tr("Playback time", "回放时间")}" type="range" min="0" max="${max}" step="1" id="clock" value="${now}"><span id="readout" class="time"></span>
 <div class="key">${now ? `<span><i class="swatch cut"></i>${tr("Event", "事件")} ${now}s</span>` : ""}${now && !ref ? `<span><i class="swatch"></i>${tr("Locked", "已锁定")}</span>` : ""}${!ref && p.outages.length ? `<span><i class="swatch downkey"></i>${tr("Outage", "停机")}</span>` : ""}</div></div>
 <div class="detail"><div><div class="jobkeys"><button data-select="" style="--tone:#35545c;--tint:#e6edef">${tr("All orders", "全部订单")}</button>${keys}</div><div id="focus" aria-live="polite"></div></div></div>`;
  function select(job, desc) {
    state.selected = job;
    $$("[data-select]").forEach((b) => {
      b.classList.toggle("active", b.dataset.select === job);
      b.setAttribute("aria-pressed", String(b.dataset.select === job));
    });
    $$(".task").forEach((b) => {
      b.classList.toggle("faded", !!job && job !== b.dataset.job);
      b.classList.toggle("picked", job === b.dataset.job);
    });
    $("#focus").textContent =
      desc ||
      (job
        ? out.plan
            .filter((s) => tasks[s.task].job === job)
            .sort((a, b) => a.start - b.start)
            .map(
              (s) => resource(s.machine) + " " + s.start + "–" + s.end + " s",
            )
            .join(" → ")
        : tr(
            "Select a bar to inspect its time window or an order to trace its route.",
            "选择工序查看时间窗，或选择订单查看完整路径。",
          ));
  }
  function fit() {
    $$(".task,.down").forEach((b) => {
      const s = b.querySelector("span");
      s.style.visibility =
        b.clientWidth < s.scrollWidth + 4 ? "hidden" : "visible";
    });
  }
  fit();
  window.onresize = fit;
  $$("[data-select]").forEach(
    (b) => (b.onclick = () => select(b.dataset.select)),
  );
  $$(".task").forEach(
    (b) => (b.onclick = () => select(b.dataset.job, b.dataset.tip)),
  );
  select(state.selected);
  $$("[data-tip]").forEach((b) => {
    const tip = $("#tip");
    function show(e) {
      tip.textContent = b.dataset.tip;
      tip.hidden = false;
      const rc = b.getBoundingClientRect();
      tip.style.left =
        Math.max(
          4,
          Math.min(innerWidth - tip.offsetWidth - 6, (e.clientX || rc.x) + 10),
        ) + "px";
      tip.style.top =
        Math.max(
          3,
          Math.min(
            innerHeight - tip.offsetHeight - 6,
            (e.clientY || rc.y) - tip.offsetHeight - 12,
          ),
        ) + "px";
    }
    b.onpointermove = (e) => {
      if (e.pointerType !== "touch") show(e);
    };
    b.onfocus = (e) => {
      if (b.matches(":focus-visible")) show(e);
    };
    b.onpointerleave = b.onblur = () => {
      tip.hidden = true;
    };
    b.onkeydown = (e) => {
      if (e.key === "Escape") tip.hidden = true;
    };
  });
  const clock = $("#clock");
  function move(t, initial = false) {
    state.time = t;
    clock.value = t;
    $("#readout").textContent = t + " / " + max + " s";
    $$(".clock").forEach((el) => {
      el.style.left = pct(t);
      el.hidden = initial;
    });
    if (!initial) {
      const active = out.plan.filter((s) => s.start <= t && s.end > t);
      $("#focus").textContent =
        t +
        " s · " +
        (active.length
          ? active
              .map((s) => resource(s.machine) + " " + s.task)
              .join("   /   ")
          : tr("No active operation", "暂无执行中的工序"));
    }
  }
  clock.oninput = () => {
    stop();
    move(+clock.value);
  };
  $("#play").onclick = () => {
    if (timer) {
      stop();
      return;
    }
    if (state.time >= max) move(0);
    $("#play").textContent = tr("Ⅱ Pause", "Ⅱ 暂停");
    timer = setInterval(
      () => {
        move(Math.min(state.time + 1, max));
        if (state.time >= max) stop();
      },
      Math.max(45, 9000 / max),
    );
  };
  move(now, true);
}
function graph(title, note, values, max, format, highlight, scale = (x) => x) {
  return `<section class="panel pad"><h2>${title}</h2><p class="explain">${note}</p><div class="graph">${values.map(([name, n, display]) => `<span>${name}</span><div class="rail"><div class="fill ${name === highlight ? "hi" : ""}" style="width:${max ? (scale(n) / scale(max)) * 100 : 0}%"></div></div><span class="num">${display ?? format(n)}</span>`).join("")}</div></section>`;
}
function overview() {
  const selected = cases.filter(
    (c) =>
      (!state.batch || state.batch === c.size) &&
      (state.group === "all" ||
        state.group === c.kind ||
        (state.group === "repair" && c.kind !== "base")),
  );
  const n = selected.length;
  const paired = selected.filter((c) =>
    baseMethods.every((m) => c.results[m].row.valid),
  );
  const summary = baseMethods.map((m) => {
    const rows = selected.map((c) => c.results[m].row),
      times = rows.map((r) => r.ms),
      ok = rows.filter((r) => r.valid);
    const together = selected.filter(
      (c) => c.results[m].row.valid && c.results["CP-SAT"].row.valid,
    );
    const numMean = mean(together.map((c) => c.results[m].row.span_s));
    const refMean = mean(together.map((c) => c.results["CP-SAT"].row.span_s));
    return {
      m,
      valid: ok.length,
      optimal: rows.filter((r) => r.status === "OPTIMAL").length,
      med: median(times),
      p95: p95(times),
      common: mean(paired.map((c) => c.results[m].row.span_s)),
      together: together.length,
      gap: together.length ? 100 * (numMean / refMean - 1) : null,
    };
  });
  const refined = selected
    .filter((c) => stability.cases[c.id])
    .map((c) => stability.cases[c.id].row);
  const noSolution = selected.filter((c) =>
    baseMethods.some((m) => c.results[m].row.status === "INFEASIBLE"),
  ).length;
  const filters =
    selector(
      "group",
      tr("Scenario", "场景"),
      ["all", "base", "repair", "outage", "delay", "rush"],
      evt,
    ) +
    selector(
      "batch",
      tr("Base orders", "基础订单数"),
      [0, ...meta.sizes],
      (k) => k || tr("All", "全部"),
    );
  const labels = [
    tr("Method", "算法"),
    tr("Valid", "有效方案"),
    tr("Proven optimal", "证明最优"),
    tr("Median (ms)", "中位数 (毫秒)"),
    tr("P95 (ms)", "P95 (毫秒)"),
    tr("Common finish (s)", "共同完工均值 (秒)"),
    tr("vs CP-SAT", "较 CP-SAT"),
    tr("Pairs", "配对数"),
  ];
  const rows = summary.map((z) => [
    z.m,
    [
      method(z.m),
      z.valid + " / " + n,
      ["MILP", "CP-SAT"].includes(z.m) ? z.optimal : "—",
      num(z.med),
      num(z.p95),
      fmt(z.common),
      z.m === "CP-SAT" ? "—" : percent(z.gap),
      z.m === "CP-SAT" ? "—" : z.together,
    ],
  ]);
  const ms = summary.map((z) => [method(z.m), z.med]);
  const first = mean(refined.map((r) => r.prior_change_pct)),
    last = mean(refined.map((r) => r.change_pct));
  const changes = refined.length
    ? `<section class="panel pad"><h2>${tr("How many operations changed?", "有多少工序需要改动？")}</h2>
 <p class="explain">${tr(`${refined.length} valid CP-SAT repairs. The optional pass minimizes changes to pending operations without extending the first finish time. Times include validation.`, `共 ${refined.length} 个有效的 CP-SAT 重排方案。第二轮在不推迟完工的前提下尽量保留原计划。耗时包含校验。`)}</p>
 <div class="metrics">${metric(tr("First pass", "初次重排"), percent(first))}${metric(tr("After refinement", "二次优化"), percent(last))}${metric(tr("Median added", "额外耗时中位数"), num(median(refined.map((r) => r.additional_ms))), "ms")}${metric(tr("Median combined", "两轮总耗时中位数"), num(median(refined.map((r) => r.total_ms))), "ms")}</div></section>`
    : "";
  $("#app").innerHTML =
    `<div class="flex top"><div><h1>${tr("Solver benchmarks", "算法基准测试")}</h1><p class="lead">${tr(`${n} scenarios · ${4 * n} attempts · ${noSolution} proven infeasible scenarios`, `${n} 个场景 · ${4 * n} 次求解 · ${noSolution} 个场景已证无解`)}</p></div><div class="filters">${filters}<button id="csv">${tr("Export", "导出")} ↓ CSV</button></div></div>
 <div class="comp">
 ${graph(
   tr("Validated plans", "通过校验的方案"),
   tr(
     "Share of all attempts, including infeasible cases.",
     "分母为全部尝试，包括已证无解的场景。",
   ),
   summary.map((z) => [method(z.m), (100 * z.valid) / n]),
   100,
   percent,
   "CP-SAT",
 )}
 ${graph(tr("Median planning time", "计算时间中位数"), tr("Elapsed milliseconds, log(1 + ms) scale.", "计入全部尝试，采用 log(1 + 毫秒) 刻度。"), ms, Math.max(...ms.map((x) => x[1])), (v) => num(v) + " ms", "CP-SAT", Math.log1p)}
 </div>
 <section class="panel"><div class="barhead"><h2>${tr("Paired comparisons", "配对比较")}</h2><p class="explain">${tr(`Mean finish uses the ${paired.length} cases valid for all four methods. The CP-SAT comparison uses each method’s own shared cases. Positive percentages mean longer schedules.`, `共同完工均值仅统计四种算法全部可行的 ${paired.length} 个场景。“较 CP-SAT”按两种算法均可行的场景计算平均工期之比，正值表示更慢完工。`)}</p></div>${grid(labels, rows)}</section>${changes}
 <p class="explain">${meta.cpu} · ${meta.platform} · Python ${meta.python} · ${tr("One timed call per method and scenario after warm-up. Wall time includes model construction, search and validation. Runtime varies across machines.", "每种方法预热后对每个场景计时一次，包含建模、搜索和校验。不同机器的结果会有所差异。")}</p>${footer()}`;
  bindSelectors();
  $("#csv").onclick = () => {
    const records = selected.flatMap((c) =>
      baseMethods.map((m) => c.results[m].row),
    );
    const keys = [...new Set(records.flatMap((r) => Object.keys(r)))];
    const escape = (v) => '"' + String(v ?? "").replaceAll('"', '""') + '"';
    save(
      "benchmark-" + state.group + "-" + state.batch + ".csv",
      [
        keys.join(","),
        ...records.map((r) => keys.map((k) => escape(r[k])).join(",")),
      ].join("\n"),
      "text/csv",
    );
  };
}
function render() {
  stop();
  window.onresize = null;
  $("#tip").hidden = true;
  header();
  if (state.view === 0) replay();
  else overview();
}
render();
