import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Layers3,
  Activity,
  ArrowRightLeft,
  Cpu,
  TriangleAlert,
  ChartNoAxesColumn,
  Boxes,
  Play,
  Square,
  GitCompareArrows,
  Download,
  ChevronDown,
  X,
  Clock3,
  FlaskConical,
  Database,
} from "lucide-react";
import "@fontsource-variable/inter/index.css";
import "./style.css";
const names = { linux: "Linux", xdp: "XDP", dpdk: "DPDK" },
  colors = ["#829cff", "#b395ff", "#3bdcb5", "#ffb669", "#f482ad", "#6dcbff"];
function demo(t) {
  return Array.from({ length: 24 }, (_, i) =>
    Object.keys(names).map((arch, k) => {
      let n = i + t - 23,
        jitter = 1 + 0.036 * Math.sin(n * 0.7) + 0.02 * Math.sin(n * 2.2);
      return {
        arch,
        engine: "demo",
        profile: "Mixed frames",
        seconds: 1,
        pps: 0,
        timestamp: n,
        gbps: [3.69, 8.4, 9.84][k] * jitter,
        mpps: [5.5, 12.5, 14.64][k] * jitter,
        cpu_pct: Object.fromEntries(
          [55, 50, 36, 30].map((v, j) => [
            "cpu" + j,
            v + 3 * Math.sin(n + j * 2),
          ]),
        ),
        loss_pct: 0.02 + 0.012 * Math.sin(n * 1.7),
        frame_counts: { 64: 60, 128: 20, 512: 10, 1518: 10 },
      };
    }),
  ).flat();
}
const key = (r) =>
  [
    r.environment, r.network_path, r.stream_mbps, r.budget_mbps, r.configured_ceiling_mbps,
    r.queue_validation?.rxq,
    r.queue_validation?.workers || r.queue_validation?.rxq,
    r.mode,
    r.monitoring,
    r.flows,
    r.tcp_mbps,
    r.engine,
    r.profile,
    r.seconds,
    r.pps,
  ].join("|");
const cpu = (r) => {
  let a = Object.values(r?.cpu_pct || {});
  return a.length ? a.reduce((v, x) => v + x, 0) / a.length : null;
};
const num = (v, d = 2) => (v == null ? "—" : Number(v.toFixed(d)).toString());
const cards = [
  ["Throughput", "Gbps", (r) => r?.gbps, Activity, colors[2]],
  ["Packet rate", "Mpps", (r) => r?.mpps, ArrowRightLeft, colors[0]],
  ["CPU usage", "%", cpu, Cpu, colors[1]],
  ["Packet loss", "%", (r) => r?.loss_pct, TriangleAlert, colors[3]],
];
function Spark({ data, id }) {
  if (data.length < 2) return <small>Awaiting history</small>;
  let lo = Math.min(...data),
    span = Math.max(...data) - lo;
  let points = data
    .map(
      (v, i) =>
        (i * 240) / (data.length - 1) +
        "," +
        (span ? 37 - (32 * (v - lo)) / span : 20),
    )
    .join(" ");
  return (
    <svg className="spark" viewBox="0 0 240 42" preserveAspectRatio="none">
      <defs>
        <linearGradient id={"fill" + id} x2="0" y2="1">
          <stop stopColor="currentColor" stopOpacity=".25" />
          <stop offset="1" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon
        points={"0,42 " + points + " 240,42"}
        fill={"url(#fill" + id + ")"}
      />
      <polyline
        points={points}
        fill="none"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinejoin="round"
      />
    </svg>
  );
}
function DropAnalysis({ data }) {
  if (!data) return null;
  const counters = [
    ...Object.entries(data.nic_missed || {}).map(([name, n]) => [
      "NIC missed packets",
      name,
      n,
    ]),
    ...Object.entries(data.driver_drops || {}).map(([name, n]) => [
      "Driver drops",
      name,
      n,
    ]),
    ...Object.entries(data.rx_queue_drops || {}).map(([name, n]) => [
      "RX queue drops",
      name,
      n,
    ]),
    ["Kernel backlog", "Host", data.host_backlog],
    ["Firewall (Netfilter)", "Host", data.host_netfilter],
    ["Socket receive buffer", "Host", data.host_socket_rcvbuff],
    ["Unknown reason", "Host", data.host_unknown],
  ];
  return (
    <section className="live">
      <h2>
        <TriangleAlert />
        Packet drop analysis
      </h2>
      <p>
        Selected trial · Device and host counters may overlap. A dash means
        unavailable.
      </p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Counter</th>
              <th>Scope</th>
              <th>Count</th>
            </tr>
          </thead>
          <tbody>
            {counters.map(([label, scope, n]) => (
              <tr key={label + scope}>
                <td>{label}</td>
                <td>{scope}</td>
                <td>{n?.toLocaleString() ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data.trace_unavailable && (
        <p>Kernel reasons unavailable · {data.trace_unavailable}</p>
      )}
      {Object.keys(data.host_reasons || {}).length > 0 && (
        <details>
          <summary>Kernel reasons across the host</summary>
          <pre>{JSON.stringify(data.host_reasons, null, 2)}</pre>
        </details>
      )}
    </section>
  );
}
function LiveHardware() {
  const [samples, update] = useState([]);
  useEffect(() => {
    let done = false,
      timer;
    async function poll() {
      try {
        const res = await fetch("/live");
        const row = await res.json();
        if (!done)
          update((old) => {
            if (!row) return [];
            if (old[0]?.timestamp === row.timestamp) return old;
            return [
              row,
              ...(old[0]?.run_id === row.run_id ? old.slice(0, 19) : []),
            ];
          });
      } catch {
        if (!done) update([]);
      }
      if (!done) timer = setTimeout(poll, 1000);
    }
    poll();
    return () => {
      done = true;
      clearTimeout(timer);
    };
  }, []);
  const row = samples[0];
  if (!row) return null;
  return (
    <section className="live">
      <h2>
        <Activity />
        Live hardware · {row.environment} {row.network_path} · {row.loopback
          ? "Loopback smoke test"
          : names[row.arch]}{" "}
        · {row.profile}
      </h2>
      <p>Recent intervals during traffic · saved trial results below</p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th>Elapsed</th>
              <th>Busiest core</th>
              <th>RAM</th>
              <th>RX packets</th>
              <th>IRQs</th>
            </tr>
          </thead>
          <tbody>
            {samples.map((s) => {
              const core = Object.entries(s.cpu_pct || {}).sort(
                (a, b) => b[1] - a[1],
              )[0];
              const rx = Object.entries(s.nic || {}).filter(([k]) =>
                /^(?:[^/]+\/rx_packets|\d+\/stats\/ipackets)$/.test(k),
              );
              return (
                <tr key={s.timestamp}>
                  <td>{num(s.elapsed_s)} s</td>
                  <td>
                    {core ? core[0] + " · " + num(core[1], 1) + "%" : "—"}
                  </td>
                  <td>{num(s.ram_pct_end, 1)}%</td>
                  <td>
                    {rx.length
                      ? rx.reduce((n, [, v]) => n + v, 0).toLocaleString()
                      : "—"}
                  </td>
                  <td>
                    {s.interrupts
                      ? Object.values(s.interrupts)
                          .reduce((a, b) => a + b, 0)
                          .toLocaleString()
                      : "—"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <details>
        <summary>Latest core, NIC, queue and interrupt counters</summary>
        <pre>{JSON.stringify(row, null, 2)}</pre>
      </details>
    </section>
  );
}

function DetailTable({ label, values, bars = false }) {
  const entries = Object.entries(values || {}).sort(([a], [b]) =>
    a.localeCompare(b, undefined, { numeric: true }),
  );
  const max = Math.max(1, ...entries.map(([, v]) => v));
  return (
    <>
      <h3>{label}</h3>
      {entries.length ? (
        <div className="scroll">
          <table>
            <tbody>
              {entries.map(([k, v]) => (
                <tr key={k}>
                  <td>{k}</td>
                  {bars && (
                    <td>
                      <meter min="0" max={max} value={v} />
                    </td>
                  )}
                  <td>{num(v, 3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>Unavailable</p>
      )}
    </>
  );
}

function TrialDetails({ rows }) {
  const [id, select] = useState(""),
    [data, set] = useState(null);
  const row = rows.find((r) => r.id === id) || rows.at(-1);
  useEffect(() => {
    let active = true;
    set(null);
    if (row?.id)
      fetch("/history?id=" + encodeURIComponent(row.id))
        .then((r) => {
          if (!r.ok) throw Error();
          return r.json();
        })
        .then((v) => {
          if (active) set(v);
        })
        .catch(() => {
          if (active) set({ error: true });
        });
    return () => {
      active = false;
    };
  }, [row?.id]);
  if (!row) return null;
  const samples = data?.samples || [],
    hw = data?.inventory;
  const ram = samples.map((s) => s.ram_pct_end).filter(Number.isFinite);
  return (
    <section className="live history">
      <h2>
        <Database />
        Results &amp; export
      </h2>
      <p>
        Inspect a trial below. Overview cards use the latest trial. CSV covers
        the selected workload.
      </p>
      <select
        aria-label="Historical trial"
        value={row.id}
        onChange={(e) => select(e.target.value)}
      >
        {rows.map((r) => (
          <option key={r.id} value={r.id}>
            {names[r.arch]} · {new Date(r.timestamp * 1000).toLocaleString()} ·
            #{r.trial}
          </option>
        ))}
      </select>
      <p>
        {row.engine === "iperf3" ? "TCP goodput" : "Frame throughput"}{" "}
        {num(row.gbps, 6)} Gbps ·{" "}
        {row.loss_pct == null
          ? "Frame loss unavailable"
          : (row.sent - (row.received ?? 0)).toLocaleString() +
            " lost (" +
            num(row.loss_pct, 4) +
            "%)"}{" "}
        · {row.engine === "iperf3" ? "TCP RTT" : "Latency"}{" "}
        {num(row.tcp_rtt_us ?? row.latency_us)} µs · Package power{" "}
        {num(row.package_watts)} W
      </p>
      {data?.error && (
        <p role="alert">History unavailable. Refresh the server connection.</p>
      )}
      <details>
        <summary>Hardware</summary>
        <p>
          {hw?.cpu?.model || "CPU unavailable"} · {hw?.cpu?.threads ?? "—"}{" "}
          threads · Kernel {hw?.kernel || "—"} · {row.monitoring || "Unknown"}{" "}
          monitoring
        </p>
        <h3>RAM usage · %</h3>
        {ram.length > 1 ? <Spark id="ram" data={ram} /> : <p>No RAM history</p>}
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Elapsed (s)</th>
                <th>Window (s)</th>
                <th>RAM %</th>
                <th>Collection (ms)</th>
              </tr>
            </thead>
            <tbody>
              {samples.map((s, i) => (
                <tr key={i}>
                  <td>{num(s.elapsed_s, 3)}</td>
                  <td>{num(s.window_s, 3)}</td>
                  <td>{num(s.ram_pct_end)}</td>
                  <td>{num(s.collection_s * 1000)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <pre>{hw ? JSON.stringify(hw, null, 2) : "Inventory unavailable"}</pre>
      </details>
      <details>
        <summary>Network interfaces</summary>
        <DetailTable label="Counters per second" values={row.nic_per_s} />
      </details>
      <details>
        <summary>CPU &amp; interrupts</summary>
        <DetailTable label="SoftIRQ %" values={row.softirq_pct} bars />
        <DetailTable label="IRQ %" values={row.irq_pct} bars />
        <DetailTable label="Interrupt counts by CPU" values={row.interrupts} />
      </details>
      <details>
        <summary>RSS &amp; queues</summary>
        <DetailTable
          label="RX packets per second"
          values={row.queue_pps}
          bars
        />
      </details>
      <details>
        <summary>Packet drops</summary>
        {row.drop_analysis ? (
          <DropAnalysis data={row.drop_analysis} />
        ) : (
          <p>Unavailable</p>
        )}
      </details>
    </section>
  );
}

function App() {
  const [server, set] = useState(null),
    [err, error] = useState(""),
    [tick, step] = useState(0),
    [playing, play] = useState(false),
    [selected, select] = useState(""),
    [arch, pick] = useState(""),
    [modal, show] = useState(false),
    [smoke, setSmoke] = useState(false),
    [sample, preview] = useState(false);
  async function refresh() {
    try {
      let res = await fetch("/api");
      if (!res.ok) throw Error();
      set(await res.json());
      error("");
    } catch {
      error("Server unavailable");
    }
  }
  useEffect(() => {
    refresh();
    let h = setInterval(refresh, 2000);
    return () => clearInterval(h);
  }, []);
  useEffect(() => {
    if (playing) {
      let h = setInterval(() => step((t) => t + 1), 1000);
      return () => clearInterval(h);
    }
  }, [playing]);
  if (!server) return <main>{err || "Loading trials…"}</main>;
  const mock = sample,
    smokeView = !mock && smoke,
    rows = mock ? demo(tick) : smokeView ? server.smoke_rows : server.rows;
  const profiles = [...new Map(rows.map((r) => [key(r), r])).values()];
  const activeKey = profiles.some((p) => key(p) === selected)
    ? selected
    : key(rows.at(-1) || {});
  const subset = rows.filter((r) => key(r) === activeKey);
  const latest = Object.keys(names).map((a) =>
    subset.filter((r) => r.arch == a).at(-1),
  );
  const current =
    subset.filter((r) => !arch || r.arch == arch).at(-1) || subset.at(-1);
  const history = subset.filter((r) => r.arch == current?.arch).slice(-24);
  const running = mock
    ? playing
    : ["Running", "Stopping"].includes(server.status);
  const cpus = Object.entries(current?.cpu_pct || {}).sort(([a], [b]) =>
    a.localeCompare(b, undefined, { numeric: true }),
  );
  const sizes = Object.entries(current?.frame_counts || {}),
    total = sizes.reduce((a, [k, v]) => a + v, 0);
  let pos = 0;
  const ring = sizes
    .map(([k, v], i) => {
      let start = pos;
      pos += (v / total) * 100;
      return colors[[2, 0, 1, 3, 4, 5][i % 6]] + " " + start + "% " + pos + "%";
    })
    .join(",");
  const measure = subset.some((r) => r.mpps != null) ? "mpps" : "gbps";
  const unit = measure == "mpps" ? "Mpps" : "Gbps";
  const max = Math.max(0.000001, ...latest.map((r) => r?.[measure] || 0));
  async function action(path) {
    if (mock) {
      play(path == "start");
      return;
    }
    let res = await fetch("/" + path, {
      method: "POST",
      headers: { "X-PacketForge": "1" },
    });
    if (!res.ok) return error(await res.text());
    if (path == "start") {
      select("");
      pick("");
    }
    refresh();
  }
  function peak(r) {
    const cores = Object.values(r?.hardware?.peak_cpu_pct || {});
    return cores.length ? Math.max(...cores) : null;
  }
  function download() {
    const lines = [
      [
        "packetforge_version",
        "run_id",
        "fingerprint",
        "monitoring",
        "schema_version",
        "environment", "network_path", "budget_mbps", "configured_ceiling_mbps", "stream_mbps",
        "test_type",
        "loopback",
        "peak_ram_pct",
        "peak_core_pct",
        "samples",
        "missed",
        "source",
        "mode",
        "flows",
        "rxq",
        "workers",
        "tcp_mbps",
        "wire_gbps",
        "architecture",
        "profile",
        "seconds",
        "pps",
        "timestamp",
        "gbps",
        "mpps",
        "cpu_pct",
        "loss_pct",
      ],
      ...subset.map((r) => [
        r.packetforge_version,
        r.run_id,
        r.fingerprint,
        r.monitoring,
        r.schema_version,
        r.environment, r.network_path, r.budget_mbps, r.configured_ceiling_mbps, r.stream_mbps,
        mock ? "demo" : r.loopback ? "smoke" : r.network_path === "direct" ? "baseline" : "forwarding",
        r.loopback,
        r.hardware?.peak_ram_pct,
        peak(r),
        r.hardware?.samples,
        r.hardware?.missed,
        r.engine,
        r.mode,
        r.flows,
        r.queue_validation?.rxq,
        r.queue_validation?.workers,
        r.tcp_mbps,
        r.wire_gbps,
        r.arch,
        r.profile,
        r.seconds,
        r.pps,
        r.timestamp,
        r.gbps,
        r.mpps,
        cpu(r),
        r.loss_pct,
      ]),
    ];
    let a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob(
        [
          lines
            .map((row) =>
              row
                .map(
                  (v) =>
                    '"' +
                    String(v ?? "")
                      .replace(/^[=+@-]/, "'$&")
                      .replaceAll('"', '""') +
                    '"',
                )
                .join(","),
            )
            .join("\n"),
        ],
        { type: "text/csv" },
      ),
    );
    a.download = mock
      ? "demo.csv"
      : smokeView
        ? "packetforge-smoke.csv"
        : "packetforge.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 500);
  }
  return (
    <>
      <header>
        <nav>
          <div className="logo">
            <Layers3 size={28} />
            PACKETFORGE
          </div>
          <span className="divider" />{" "}
          <span className="sub">Benchmark dashboard</span>
          <span className={"badge " + (running ? "on" : "")}>
            <i />
            {mock
              ? playing
                ? "Demo running"
                : "Demo ready"
              : server.status == "Running"
                ? "Benchmark running"
                : server.status}
          </span>
        </nav>
      </header>
      <main>
        <div className="head">
          <div>
            <h1>Performance overview</h1>
            <div className="meta">
              {mock ? (
                <>
                  <FlaskConical />
                  Simulated data
                </>
              ) : (
                <>
                  <Database />
                  {smokeView ? "Loopback smoke tests" : current?.network_path === "direct" ? "Direct baseline" : "Forwarding trials"}
                </>
              )}
              <b>·</b>
              <Clock3 />
              {mock
                ? "1s playback"
                : current
                  ? new Date(current.timestamp * 1000).toLocaleString()
                  : "Waiting for results"}
            </div>
          </div>
          <div className="filters">
            {!["Running", "Stopping"].includes(server.status) && (
              <button
                onClick={() => {
                  preview(!sample);
                  play(false);
                  select("");
                  pick("");
                }}
              >
                {sample ? "Exit demo" : "Demo"}
              </button>
            )}
            {profiles.length > 0 && (
              <label>
                <select
                  aria-label="Test profile"
                  value={key(current)}
                  onChange={(e) => {
                    select(e.target.value);
                    pick("");
                  }}
                >
                  {profiles.map((r) => (
                    <option key={key(r)} value={key(r)}>
                      {mock
                        ? r.profile
                        : [r.environment, r.network_path, r.mode].filter(Boolean).join(" · ") +
                          " · " +
                          r.engine +
                          " · " +
                          r.profile +
                          " · " +
                          r.seconds +
                          "s" +
                          (r.pps
                            ? " · " + r.pps + " pps"
                            : " · " + (r.stream_mbps ?? r.tcp_mbps) + " Mbps/stream") +
                          (r.profile === "tcp-multiple"
                            ? " · " + r.flows + " streams"
                            : r.profile === "multiple"
                              ? " · " +
                                r.flows +
                                " flows · " +
                                r.queue_validation.rxq +
                                " RX queues" +
                                (r.queue_validation.workers &&
                                r.queue_validation.workers !==
                                  r.queue_validation.rxq
                                  ? " · " +
                                    r.queue_validation.workers +
                                    " workers"
                                  : "")
                              : "")}
                    </option>
                  ))}
                </select>
                <ChevronDown />
              </label>
            )}
            <label>
              <select
                aria-label="Architecture"
                value={current?.arch || ""}
                onChange={(e) => pick(e.target.value)}
              >
                {latest.filter(Boolean).map((r) => (
                  <option key={r.arch} value={r.arch}>
                    {names[r.arch]}
                  </option>
                ))}
              </select>
              <ChevronDown />
            </label>
          </div>
        </div>
        {err && <p>{err}</p>}
        {!mock && <LiveHardware />}
        {!mock && Object.keys(server.issues || {}).length > 0 && (
          <p role="status">
            Excluded ·{" "}
            {Object.entries(server.issues)
              .map(([reason, n]) => n + " " + reason)
              .join(" · ")}
          </p>
        )}
        {!mock && new Set(subset.map((r) => r.fingerprint)).size > 1 && (
          <p role="alert">
            Different hardware fingerprints. Check the inventory before
            comparing.
          </p>
        )}
        {!mock && server.status === "Failed" && (
          <p role="alert">
            Test failed. Check the runner log and run manifest.
          </p>
        )}
        {!mock && (server.smoke_rows.length > 0 || smoke) && (
          <p>
            <button
              onClick={() => {
                setSmoke(!smoke);
                select("");
                pick("");
                show(false);
              }}
            >
              {smoke
                ? "Back to forwarding"
                : "View loopback smoke tests (" +
                  server.smoke_rows.length +
                  ")"}
            </button>
            {smoke
              ? "Local diagnostics only. Architecture comparison is disabled."
              : !server.rows.length
                ? "No forwarding results yet."
                : "Smoke tests are excluded from comparisons."}
          </p>
        )}
        {!mock && current && <p>
          Environment · {current.environment}
          {current.environment === "cloud-vm" && <> · guest-visible {current.network_path === "direct" ? "client baseline" : "Linux DUT"} · aggregate target budget {current.budget_mbps} Mbps · configured ceiling {current.configured_ceiling_mbps == null ? "unknown" : current.configured_ceiling_mbps + " Mbps"} · physical capacity unmeasured</>}
        </p>}
        {current?.hardware && (
          <p>
            Hardware · {current.hardware.samples} intervals · peak core{" "}
            {num(peak(current), 1)}% · peak RAM{" "}
            {num(current.hardware.peak_ram_pct, 1)}% · {current.hardware.missed}{" "}
            missed
          </p>
        )}
        <div className="cards">
          {cards.map(([title, u, get, Icon, color], i) => (
            <article key={title} style={{ "--tone": color }}>
              <div className="kicker">
                <Icon />
                {title}
              </div>
              <strong>
                {num(get(current), i == 2 ? 1 : i == 3 ? 3 : mock ? 2 : 5)}
              </strong>{" "}
              <span>{u}</span>
              <Spark id={i} data={history.map(get).filter((v) => v != null)} />
            </article>
          ))}
        </div>
        {!smokeView && current?.network_path !== "direct" && (
          <section>
            <h2>
              <ChartNoAxesColumn />
              Forwarding performance<small>Latest · {unit}</small>
            </h2>
            {Object.values(names).map((name, i) => (
              <div className="row" key={name} style={{ "--tone": colors[i] }}>
                <div>
                  <i />
                  {name}
                </div>
                <div className="track">
                  <div
                    style={{
                      width: (100 * (latest[i]?.[measure] || 0)) / max + "%",
                    }}
                  />
                </div>
                <output>
                  {num(latest[i]?.[measure], mock ? 2 : 5)} <span>{unit}</span>
                </output>
              </div>
            ))}
          </section>
        )}
        <DropAnalysis data={current?.drop_analysis} />
        <div className="split">
          <section>
            <h2>
              <Cpu />
              CPU distribution<small>{cpus.length} cores</small>
            </h2>
            <div className="cores">
              {cpus.map(([k, v]) => (
                <div className="row" key={k}>
                  <div>{k.replace("cpu", "CPU ")}</div>
                  <div className="track">
                    <div style={{ width: v + "%" }} />
                  </div>
                  <output>{num(v, 1)}%</output>
                </div>
              ))}
              {!cpus.length && "No CPU samples"}
            </div>
          </section>
          <section>
            <h2>
              <Boxes />
              Packet size distribution
            </h2>
            {total ? (
              <div className="dist">
                <div
                  className="ring"
                  style={{ background: "conic-gradient(" + ring + ")" }}
                >
                  <div>
                    {sizes.length}
                    <span>sizes</span>
                  </div>
                </div>
                <div className="legend">
                  {sizes.map(([s, v], i) => (
                    <div
                      key={s}
                      style={{ "--tone": colors[[2, 0, 1, 3, 4, 5][i % 6]] }}
                    >
                      <i />
                      {s} B<output>{num((v / total) * 100, 1)}%</output>
                    </div>
                  ))}
                </div>
              </div>
            ) : (
              "No received frame sizes in this trial"
            )}
          </section>
        </div>
        {!mock && (
          <p>
            {server.enabled
              ? "Configured test · " + server.target
              : "Read-only · configure runner arguments at startup to enable tests"}
          </p>
        )}
        {!mock && <TrialDetails rows={subset} />}
        <footer>
          <button
            className="primary"
            disabled={running || (!mock && !server.enabled)}
            onClick={() => action("start")}
          >
            <Play />
            {mock ? "Start demo" : "Start test"}
          </button>
          <button disabled={!running} onClick={() => action("stop")}>
            <Square />
            Stop
          </button>
          <button disabled={smokeView || current?.network_path === "direct" || !current} onClick={() => show(true)}>
            <GitCompareArrows />
            Compare results
          </button>
          <button disabled={mock || !current || !!err} onClick={download}>
            <Download />
            Export report
          </button>
        </footer>
        {modal && current && current.network_path !== "direct" && !smokeView && (
          <dialog
            ref={(el) => el && !el.open && el.showModal()}
            onClose={() => show(false)}
          >
            <h2>
              Latest results · {current.profile}
              <button aria-label="Close" onClick={() => show(false)}>
                <X />
              </button>
            </h2>
            <table>
              <thead>
                <tr>
                  <th>Metric</th>
                  {Object.values(names).map((n) => (
                    <th key={n}>{n}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {cards.map(([title, u, get]) => (
                  <tr key={title}>
                    <td>
                      {title} ({u})
                    </td>
                    {latest.map((r, i) => (
                      <td key={i}>{num(get(r), 6)}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </dialog>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
