import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CameraRow,
  CamState,
  closeCam,
  fetchConstants,
  fetchDiagnostics,
  getState,
  health,
  liveStart,
  liveStop,
  listCameras,
  openCam,
  openCamByIndex,
  postPreviewMaxFps,
  putAutoExpo,
  putAutoTarget,
  putExposure,
  putGain,
  putOption,
  putResolution,
  putSensorTempTarget,
  putTec,
  putTecTarget,
  putPreciseFramerate,
  putPreviewSoftwareSharp,
  putRealtimeMode,
  putSharpening,
  putSpeedLevel,
  putTempTint,
  triggerSoft,
} from "./api";

type TabId = "connect" | "exposure" | "image" | "focus" | "cooling" | "trigger" | "advanced";

export function App() {
  const [tab, setTab] = useState<TabId>("connect");
  const [sdkOk, setSdkOk] = useState<string>("…");
  const [sdkDetail, setSdkDetail] = useState<string>("");
  const [sdkHint, setSdkHint] = useState<string>("");
  const [cameras, setCameras] = useState<CameraRow[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [connectErr, setConnectErr] = useState<string | null>(null);
  const [state, setState] = useState<CamState | null>(null);
  const [pollErr, setPollErr] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const [constants, setConstants] = useState<Awaited<ReturnType<typeof fetchConstants>> | null>(
    null
  );
  const [diag, setDiag] = useState<Record<string, unknown> | null>(null);

  const refreshCameras = useCallback(async () => {
    try {
      const list = await listCameras();
      setCameras(list);
      setSelectedId((prev) => prev ?? (list[0]?.id ?? null));
      setConnectErr(null);
    } catch (e) {
      setConnectErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    health().then((h) => {
      setSdkOk(h.ok);
      setSdkHint(typeof h.hint === "string" ? h.hint : "");
      setSdkDetail(h.sdk ? `SDK ${h.sdk}` : (h.error || "").split("\n")[0] || "");
    });
    fetchConstants().then(setConstants);
    refreshCameras();
  }, [refreshCameras]);

  const refreshState = useCallback(async () => {
    try {
      const s = await getState();
      setState(s);
      setPollErr(null);
    } catch (e) {
      setPollErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    const id = window.setInterval(refreshState, 1100);
    return () => window.clearInterval(id);
  }, [refreshState]);

  const openPreviewSocket = useCallback(() => {
    wsRef.current?.close();
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/preview`);
    ws.binaryType = "arraybuffer";
    ws.onmessage = (ev) => {
      const buf = ev.data as ArrayBuffer;
      const blob = new Blob([buf], { type: "image/jpeg" });
      const url = URL.createObjectURL(blob);
      setPreviewUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return url;
      });
    };
    ws.onclose = () => {
      /* ignore */
    };
    wsRef.current = ws;
  }, []);

  useEffect(() => {
    return () => {
      wsRef.current?.close();
      setPreviewUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });
    };
  }, []);

  const handleOpen = async () => {
    setConnectErr(null);
    try {
      await openCam(selectedId);
      await refreshState();
      await liveStart();
      openPreviewSocket();
    } catch (e) {
      setConnectErr(e instanceof Error ? e.message : String(e));
    }
  };

  const handleOpenIndex0 = async () => {
    setConnectErr(null);
    try {
      await openCamByIndex(0);
      await refreshState();
      await liveStart();
      openPreviewSocket();
    } catch (e) {
      setConnectErr(e instanceof Error ? e.message : String(e));
    }
  };

  const handleClose = async () => {
    try {
      wsRef.current?.close();
      await liveStop();
      await closeCam();
      setPreviewUrl((prev) => {
        if (prev) URL.revokeObjectURL(prev);
        return null;
      });
      await refreshState();
    } catch (e) {
      setConnectErr(e instanceof Error ? e.message : String(e));
    }
  };

  const open = Boolean(state && state.open);
  const live = Boolean(state && state.live);
  const opt = constants?.options;

  const expRange = state?.expTimeRange as { min?: number; max?: number; step?: number } | undefined;
  const gRange = state?.gainRange as { min?: number; max?: number; default?: number } | undefined;

  const exposureUs = Number(state?.exposureUs ?? 0);
  const gain = Number(state?.gainPercent ?? 100);

  const tabs: { id: TabId; label: string }[] = [
    { id: "connect", label: "Connect" },
    { id: "exposure", label: "Exposure" },
    { id: "image", label: "Image" },
    { id: "focus", label: "Focus & FPS" },
    { id: "cooling", label: "Cooling" },
    { id: "trigger", label: "Trigger" },
    { id: "advanced", label: "Advanced" },
  ];

  const mono = Boolean(state?.identity && (state.identity as { mono?: boolean }).mono);

  const resolutionIdx = Number((state?.identity as { resolutionIndex?: number })?.resolutionIndex ?? 0);
  const resCount = Number((state?.identity as { resolutionCount?: number })?.resolutionCount ?? 0);

  const resOptions = useMemo(() => {
    const cam = cameras.find((c) => c.id === selectedId);
    if (!cam?.resolutions?.length) return [];
    return cam.resolutions.map((r, i) => ({
      label: `${r.width} × ${r.height}`,
      index: i,
    }));
  }, [cameras, selectedId]);

  const sdkSharp = useMemo(
    () => ({
      threshold: Number((state?.sdkSharpening as { threshold?: number } | undefined)?.threshold ?? 0),
      radius: Number((state?.sdkSharpening as { radius?: number } | undefined)?.radius ?? 2),
      strength: Number((state?.sdkSharpening as { strength?: number } | undefined)?.strength ?? 0),
    }),
    [state?.sdkSharpening]
  );

  const softPreviewSharp = Number(state?.softwarePreviewSharpPercent ?? 0);

  return (
    <div className="app-shell">
      <header className="top">
        <div>
          <h1>Astro Studio</h1>
          <p className="subtitle">
            Touptek Toupcam control — exposure, gain (sensor analogue-style), ROI resolutions, RAW /
            depth, TEC, triggering, and SDK options exposed for deep sky or planetary capture sessions.
          </p>
          {sdkHint ? (
            <p className="hint" style={{ marginTop: "0.65rem", maxWidth: "46rem", lineHeight: 1.45 }}>
              <strong style={{ color: "var(--text)" }}>Native library missing.</strong> USB alone is not
              enough — the app needs <code style={{ fontSize: "0.85em" }}>libtoupcam.dylib</code> from the
              full Touptek SDK package. Download{" "}
              <a href="https://www.touptekphotonics.com/download/?category=SDK" target="_blank" rel="noreferrer">
                Touptek SDK (macOS)
              </a>
              , unpack it, then either copy{" "}
              <code style={{ fontSize: "0.85em" }}>libtoupcam.dylib</code> into{" "}
              <code style={{ fontSize: "0.85em" }}>toupcamsdk.20260128/python/</code> next to{" "}
              <code style={{ fontSize: "0.85em" }}>toupcam.py</code>, or set{" "}
              <code style={{ fontSize: "0.85em" }}>TOUPCAM_DYLIB</code> to the full path of that file and
              restart the backend.
            </p>
          ) : null}
        </div>
        <div className="badge-row">
          <span className={`badge ${sdkOk === "yes" ? "ok" : ""}`}>
            {sdkOk === "yes" ? "SDK ready" : "SDK issue"}
          </span>
          {sdkDetail ? <span className="badge">{sdkDetail}</span> : null}
          <span className="badge">{open ? "Camera open" : "No camera"}</span>
          <span className="badge">{live ? "Live" : "Stopped"}</span>
        </div>
      </header>

      <div className="layout">
        <section className="preview-panel">
          <div className="preview-toolbar">
            <strong style={{ fontSize: "0.85rem" }}>Live preview</strong>
            <span style={{ fontSize: "0.78rem", color: "var(--muted)" }}>
              JPEG stream · stretch applied for RAW mono
            </span>
          </div>
          <div className="preview-frame-wrap">
            {previewUrl ? (
              <img src={previewUrl} alt="Camera preview" />
            ) : (
              <div className="placeholder">
                Connect and start live view to see preview.
                <br />
                <span style={{ fontSize: "0.8rem", opacity: 0.85 }}>
                  Without libtoupcam.dylib the backend cannot see USB cameras — fix the SDK banner above first.
                </span>
              </div>
            )}
          </div>
        </section>

        <section className="controls-panel">
          <div className="tabs">
            {tabs.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`tab ${tab === t.id ? "active" : ""}`}
                onClick={() => setTab(t.id)}
              >
                {t.label}
              </button>
            ))}
          </div>

          {pollErr ? <p className="err">{pollErr}</p> : null}

          {tab === "connect" && (
            <>
              <div className="btn-row" style={{ marginBottom: "0.65rem" }}>
                <button type="button" className="btn" onClick={refreshCameras}>
                  Refresh list
                </button>
                <button
                  type="button"
                  className="btn"
                  onClick={() =>
                    fetchDiagnostics()
                      .then(setDiag)
                      .catch((e) => setDiag({ error: String(e) }))
                  }
                >
                  Diagnostics
                </button>
                <button type="button" className="btn primary" onClick={handleOpen} disabled={!selectedId}>
                  Open &amp; live
                </button>
                <button type="button" className="btn primary" onClick={handleOpenIndex0} title="Same as Toupcam_OpenByIndex(0) in the SDK">
                  Open index 0 &amp; live
                </button>
                <button type="button" className="btn danger" onClick={handleClose}>
                  Stop &amp; close
                </button>
              </div>
              {connectErr ? <p className="err">{connectErr}</p> : null}
              {diag ? (
                <pre
                  className="raw-opt"
                  style={{ marginBottom: "0.65rem", fontSize: "0.72rem", maxHeight: "220px", overflow: "auto" }}
                >
                  {JSON.stringify(diag, null, 2)}
                </pre>
              ) : null}
              <p className="section-title">Detected cameras</p>
              <div className="camera-list">
                {cameras.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    className={`camera-card ${selectedId === c.id ? "selected" : ""}`}
                    onClick={() => setSelectedId(c.id)}
                  >
                    <strong>{c.displayName || c.model}</strong>
                    <code>{c.id}</code>
                  </button>
                ))}
                {!cameras.length ? (
                  <p className="hint">
                    No cameras from Toupcam.EnumV2(). These devices are not UVC webcams — only the Touptek SDK
                    can stream them. Quit other capture apps, use a USB‑3 data cable, then Refresh. Click
                    Diagnostics to see what the backend reports.
                  </p>
                ) : null}
              </div>
            </>
          )}

          {tab === "exposure" && (
            <>
              <p className="section-title">Manual exposure</p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">Exposure (µs)</span>
                  <input
                    type="number"
                    min={expRange?.min}
                    max={expRange?.max}
                    step={expRange?.step || 1}
                    value={Number.isFinite(exposureUs) ? exposureUs : 0}
                    disabled={!open}
                    onChange={(e) => putExposure(Number(e.target.value)).then(refreshState)}
                  />
                </label>
                <label className="field">
                  <span className="key">
                    Gain ({gRange?.min ?? "?"}–{gRange?.max ?? "?"}) · analogue-style %
                  </span>
                  <input
                    type="number"
                    min={gRange?.min}
                    max={gRange?.max}
                    value={Number.isFinite(gain) ? gain : 100}
                    disabled={!open}
                    onChange={(e) => putGain(Number(e.target.value)).then(refreshState)}
                  />
                </label>
              </div>
              <label className="field" style={{ marginTop: "0.5rem" }}>
                <span className="key">Exposure slider</span>
                <input
                  type="range"
                  min={expRange?.min ?? 0}
                  max={expRange?.max ?? 10000000}
                  step={expRange?.step || 1}
                  value={Math.min(
                    Math.max(exposureUs, expRange?.min ?? 0),
                    expRange?.max ?? exposureUs
                  )}
                  disabled={!open || expRange == null}
                  onChange={(e) => putExposure(Number(e.target.value)).then(refreshState)}
                />
              </label>

              <p className="section-title">Auto exposure</p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">Mode</span>
                  <select
                    disabled={!open}
                    value={Number(state?.autoExpoMode ?? 0)}
                    onChange={(e) =>
                      putAutoExpo(Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>Off</option>
                    <option value={1}>Continuous</option>
                    <option value={2}>Once</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">Target brightness</span>
                  <input
                    type="number"
                    min={16}
                    max={235}
                    value={Number(state?.autoExpoTarget ?? 120)}
                    disabled={!open}
                    onChange={(e) =>
                      putAutoTarget(Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
              </div>
              <p className="hint">
                Real exposure: {(state?.realExposureUs as number) ?? "—"} µs · Sensor temp (0.1°C):{" "}
                {(state?.temperatureTenthsC as number) ?? "—"}
              </p>
            </>
          )}

          {tab === "image" && opt && (
            <>
              <p className="section-title">Resolution</p>
              <label className="field">
                <span className="key">Preview size index ({resCount} modes)</span>
                <select
                  disabled={!open}
                  value={resolutionIdx}
                  onChange={(e) =>
                    putResolution(Number(e.target.value))
                      .then(refreshState)
                      .catch(() => undefined)
                  }
                >
                  {resOptions.map((r) => (
                    <option key={r.index} value={r.index}>
                      #{r.index} · {r.label}
                    </option>
                  ))}
                  {!resOptions.length && <option value={0}>index {resolutionIdx}</option>}
                </select>
              </label>

              <p className="section-title">Debayer / colour</p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">RAW capture (−1 FFC bypass variant)</span>
                  <select
                    disabled={!open}
                    value={Number(state?.raw ?? 0)}
                    onChange={(e) =>
                      putOption(opt.RAW, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>RGB pipeline</option>
                    <option value={1}>RAW</option>
                    <option value={-1}>RAW (−1)</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">Bit depth option</span>
                  <select
                    disabled={!open}
                    value={Number(state?.bitDepth16 ?? 0)}
                    onChange={(e) =>
                      putOption(opt.BITDEPTH, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>8-bit</option>
                    <option value={1}>16-bit</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">RGB output format</span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.rgbOption ?? 0)}
                    onChange={(e) =>
                      putOption(opt.RGB, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">Rotate (°)</span>
                  <select
                    disabled={!open}
                    value={Number(state?.rotate ?? 0)}
                    onChange={(e) =>
                      putOption(opt.ROTATE, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>0</option>
                    <option value={90}>90</option>
                    <option value={180}>180</option>
                    <option value={270}>270</option>
                  </select>
                </label>
              </div>

              {!mono && (
                <>
                  <p className="section-title">White balance</p>
                  <div className="field-grid">
                    <label className="field">
                      <span className="key">Temp</span>
                      <input
                        type="number"
                        disabled={!open}
                        value={(state?.tempTint as number[])?.[0] ?? 6503}
                        onChange={(e) =>
                          putTempTint(
                            Number(e.target.value),
                            (state?.tempTint as number[])?.[1] ?? 1000
                          )
                            .then(refreshState)
                            .catch(() => undefined)
                        }
                      />
                    </label>
                    <label className="field">
                      <span className="key">Tint</span>
                      <input
                        type="number"
                        disabled={!open}
                        value={(state?.tempTint as number[])?.[1] ?? 1000}
                        onChange={(e) =>
                          putTempTint((state?.tempTint as number[])?.[0] ?? 6503, Number(e.target.value))
                            .then(refreshState)
                            .catch(() => undefined)
                        }
                      />
                    </label>
                  </div>
                </>
              )}
            </>
          )}

          {tab === "focus" && opt && (
            <>
              <p className="section-title">Digital focus (camera ISP)</p>
              <p className="hint" style={{ marginBottom: "0.55rem" }}>
                Touptek SDK sharpening — adds edge contrast on top of physical focus. Strength 0 turns ISP sharpening off.
              </p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">Strength (0–500)</span>
                  <input
                    type="number"
                    min={0}
                    max={500}
                    disabled={!open}
                    value={sdkSharp.strength}
                    onChange={(e) =>
                      putSharpening(sdkSharp.threshold, sdkSharp.radius, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">Radius (1–10)</span>
                  <input
                    type="number"
                    min={1}
                    max={10}
                    disabled={!open}
                    value={sdkSharp.radius}
                    onChange={(e) =>
                      putSharpening(sdkSharp.threshold, Number(e.target.value), sdkSharp.strength)
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">Threshold (0–255)</span>
                  <input
                    type="number"
                    min={0}
                    max={255}
                    disabled={!open}
                    value={sdkSharp.threshold}
                    onChange={(e) =>
                      putSharpening(Number(e.target.value), sdkSharp.radius, sdkSharp.strength)
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
              </div>

              <p className="section-title">Preview sharpening (software)</p>
              <p className="hint" style={{ marginBottom: "0.55rem" }}>
                Extra unsharp mask on the live JPEG only (does not change saved RAW). Use when you need more “bite” than ISP alone.
              </p>
              <label className="field">
                <span className="key">Preview unsharp % (0 = off, max 250)</span>
                <input
                  type="range"
                  min={0}
                  max={250}
                  disabled={!open}
                  value={softPreviewSharp}
                  onChange={(e) =>
                    putPreviewSoftwareSharp(Number(e.target.value))
                      .then(refreshState)
                      .catch(() => undefined)
                  }
                />
              </label>

              <p className="section-title">Frame rate &amp; throughput</p>
              <div className="btn-row" style={{ marginBottom: "0.65rem" }}>
                <button
                  type="button"
                  className="btn primary"
                  disabled={!open}
                  onClick={() =>
                    postPreviewMaxFps()
                      .then(refreshState)
                      .catch(() => undefined)
                  }
                >
                  Max FPS preset
                </button>
              </div>
              <p className="hint" style={{ marginBottom: "0.55rem" }}>
                On connect, precise FPS defaults to 60 fps when the camera supports it (clamped to the device range). The Max FPS preset clears the FPS cap, sets bandwidth 100%, realtime delivery, max speed, and max precise FPS if supported.
              </p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">
                    Frame rate limit (0 = none) · current {Number(state?.frameRateLimit ?? 0)}
                  </span>
                  <input
                    type="number"
                    min={0}
                    disabled={!open}
                    value={Number(state?.frameRateLimit ?? 0)}
                    onChange={(e) =>
                      putOption(opt.FRAMERATE, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">
                    Bandwidth % · current {Number(state?.bandwidth ?? 100)}
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    disabled={!open}
                    value={Number(state?.bandwidth ?? 100)}
                    onChange={(e) =>
                      putOption(opt.BANDWIDTH, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">
                    Speed level · max {String(state?.maxSpeedLevel ?? "—")} · current{" "}
                    {String(state?.speedLevel ?? "—")}
                  </span>
                  <input
                    type="number"
                    min={0}
                    disabled={!open}
                    value={Number(state?.speedLevel ?? 0)}
                    onChange={(e) =>
                      putSpeedLevel(Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">Realtime mode (0=queue, 1=drop backlog, 2=soft)</span>
                  <input
                    type="number"
                    min={0}
                    max={2}
                    disabled={!open}
                    value={Number(state?.realTimeMode ?? 0)}
                    onChange={(e) =>
                      putRealtimeMode(Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">
                    Precise FPS (0.1 fps units) · range{" "}
                    {state?.preciseFramerateMin != null && state?.preciseFramerateMax != null
                      ? `${Number(state.preciseFramerateMin)}–${Number(state.preciseFramerateMax)}`
                      : "n/a"}
                  </span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.preciseFramerate ?? 0)}
                    onChange={(e) =>
                      putPreciseFramerate(Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
              </div>
            </>
          )}

          {tab === "cooling" && opt && (
            <>
              <p className="section-title">Thermoelectric &amp; fan</p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">TEC power</span>
                  <select
                    disabled={!open}
                    value={Number(state?.tecOn ?? 0) ? 1 : 0}
                    onChange={(e) =>
                      putTec(Boolean(Number(e.target.value)))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>Off</option>
                    <option value={1}>On</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">TEC target (0.1°C)</span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.tecTargetTenthsC ?? 0)}
                    onChange={(e) =>
                      putTecTarget(Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">put_Temperature target (0.1°C)</span>
                  <input
                    type="number"
                    disabled={!open}
                    placeholder="e.g. −52 for −5.2°C"
                    onBlur={(e) => {
                      const v = e.target.value;
                      if (!v) return;
                      putSensorTempTarget(Number(v))
                        .then(refreshState)
                        .catch(() => undefined);
                    }}
                  />
                </label>
                <label className="field">
                  <span className="key">Fan level</span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.fan ?? 0)}
                    onChange={(e) =>
                      putOption(opt.FAN, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
              </div>
            </>
          )}

          {tab === "trigger" && opt && constants && (
            <>
              <p className="section-title">Trigger mode</p>
              <label className="field">
                <span className="key">Mode</span>
                <select
                  disabled={!open}
                  value={Number(state?.trigger ?? 0)}
                  onChange={(e) =>
                    putOption(opt.TRIGGER, Number(e.target.value))
                      .then(refreshState)
                      .catch(() => undefined)
                  }
                >
                  {Object.entries(constants.triggerModes).map(([k, v]) => (
                    <option key={k} value={v}>
                      {k}
                    </option>
                  ))}
                </select>
              </label>
              <div className="btn-row">
                <button type="button" className="btn primary" disabled={!open} onClick={() => triggerSoft(1)}>
                  Software trigger
                </button>
              </div>
            </>
          )}

          {tab === "advanced" && opt && (
            <>
              <p className="section-title">Performance</p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">Bandwidth %</span>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    disabled={!open}
                    value={Number(state?.bandwidth ?? 100)}
                    onChange={(e) =>
                      putOption(opt.BANDWIDTH, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">Frame rate limit</span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.frameRateLimit ?? 0)}
                    onChange={(e) =>
                      putOption(opt.FRAMERATE, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">Conversion gain (CG)</span>
                  <select
                    disabled={!open}
                    value={Number(state?.conversionGain ?? 0)}
                    onChange={(e) =>
                      putOption(opt.CG, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>LCG</option>
                    <option value={1}>HCG</option>
                    <option value={2}>HDR / MCG</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">Digital binning option</span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.digitalBinning ?? 1)}
                    onChange={(e) =>
                      putOption(opt.BINNING, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
              </div>

              <p className="section-title">Processing toggles</p>
              <div className="field-grid">
                <label className="field">
                  <span className="key">Low noise</span>
                  <select
                    disabled={!open}
                    value={Number(state?.lowNoise ?? 0)}
                    onChange={(e) =>
                      putOption(opt.LOW_NOISE, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>Off</option>
                    <option value={1}>On</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">High full well</span>
                  <select
                    disabled={!open}
                    value={Number(state?.highFullWell ?? 0)}
                    onChange={(e) =>
                      putOption(opt.HIGH_FULLWELL, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  >
                    <option value={0}>Off</option>
                    <option value={1}>On</option>
                  </select>
                </label>
                <label className="field">
                  <span className="key">Denoise</span>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    disabled={!open}
                    value={Number(state?.denoise ?? 0)}
                    onChange={(e) =>
                      putOption(opt.DENOISE, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
                <label className="field">
                  <span className="key">ISP</span>
                  <input
                    type="number"
                    disabled={!open}
                    value={Number(state?.isp ?? 0)}
                    onChange={(e) =>
                      putOption(opt.ISP, Number(e.target.value))
                        .then(refreshState)
                        .catch(() => undefined)
                    }
                  />
                </label>
              </div>

              <p className="section-title">Raw option numbers</p>
              <p className="hint">
                Use SDK hex codes from toupcam.h for experiments — option id + value are passed straight to
                Toupcam_put_Option.
              </p>
              <RawOptionForm
                disabled={!open}
                onApply={(option, value) =>
                  putOption(option, value)
                    .then(refreshState)
                    .catch(() => undefined)
                }
              />
            </>
          )}
        </section>
      </div>
    </div>
  );
}

function RawOptionForm({
  disabled,
  onApply,
}: {
  disabled: boolean;
  onApply: (option: number, value: number) => void;
}) {
  const [text, setText] = useState("0x06 0");

  return (
    <>
      <textarea
        className="raw-opt"
        disabled={disabled}
        placeholder="e.g. 0x06 1   for TOUPCAM_OPTION_BITDEPTH = 16-bit"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="btn-row">
        <button
          type="button"
          className="btn"
          disabled={disabled}
          onClick={() => {
            const parts = text.trim().split(/\s+/);
            const opt = Number(parts[0]);
            const val = Number(parts[1]);
            if (Number.isFinite(opt) && Number.isFinite(val)) onApply(opt, val);
          }}
        >
          Apply option
        </button>
      </div>
    </>
  );
}
