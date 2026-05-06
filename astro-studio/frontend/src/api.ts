const apiBase = "";

async function j<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const body = await r.json();
      msg = typeof body?.detail === "string" ? body.detail : JSON.stringify(body);
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export type CameraRow = {
  displayName: string;
  id: string;
  model: string;
  flag: string | number;
  resolutions: { width: number; height: number }[];
};

export type CamState = Record<string, unknown>;

export async function health(): Promise<{
  ok: string;
  sdk?: string;
  error?: string;
  hint?: string;
}> {
  return j("/api/health");
}

export async function listCameras(): Promise<CameraRow[]> {
  return j("/api/cameras");
}

export async function getState(): Promise<CamState> {
  return j("/api/state");
}

export async function openCam(cameraId: string | null): Promise<Record<string, unknown>> {
  return j("/api/open", {
    method: "POST",
    body: JSON.stringify({ cameraId }),
  });
}

export async function openCamByIndex(index: number): Promise<Record<string, unknown>> {
  return j("/api/open-index", {
    method: "POST",
    body: JSON.stringify({ index }),
  });
}

export async function closeCam(): Promise<void> {
  await j("/api/close", { method: "POST", body: "{}" });
}

export async function liveStart(): Promise<void> {
  await j("/api/live/start", { method: "POST", body: "{}" });
}

export async function liveStop(): Promise<void> {
  await j("/api/live/stop", { method: "POST", body: "{}" });
}

export async function putExposure(us: number): Promise<void> {
  await j("/api/exposure", { method: "PUT", body: JSON.stringify({ value: us }) });
}

export async function putGain(v: number): Promise<void> {
  await j("/api/gain", { method: "PUT", body: JSON.stringify({ value: v }) });
}

export async function putAutoExpo(mode: number): Promise<void> {
  await j("/api/auto-exposure", { method: "PUT", body: JSON.stringify({ value: mode }) });
}

export async function putAutoTarget(v: number): Promise<void> {
  await j("/api/auto-exposure-target", { method: "PUT", body: JSON.stringify({ value: v }) });
}

export async function putResolution(idx: number): Promise<void> {
  await j("/api/resolution", { method: "PUT", body: JSON.stringify({ value: idx }) });
}

export async function putOption(option: number, value: number): Promise<void> {
  await j("/api/option", { method: "PUT", body: JSON.stringify({ option, value }) });
}

export async function putTempTint(temp: number, tint: number): Promise<void> {
  await j("/api/temp-tint", {
    method: "PUT",
    body: JSON.stringify({ temp, tint }),
  });
}

export async function putTec(on: boolean): Promise<void> {
  await j("/api/tec", { method: "PUT", body: JSON.stringify({ on }) });
}

export async function putTecTarget(tenths: number): Promise<void> {
  await j("/api/tec-target", { method: "PUT", body: JSON.stringify({ value: tenths }) });
}

export async function putSensorTempTarget(tenths: number): Promise<void> {
  await j("/api/sensor-temperature-target", {
    method: "PUT",
    body: JSON.stringify({ value: tenths }),
  });
}

export async function triggerSoft(n = 1): Promise<void> {
  await j("/api/trigger", { method: "POST", body: JSON.stringify({ value: n }) });
}

export async function fetchConstants(): Promise<{
  options: Record<string, number>;
  triggerModes: Record<string, number>;
  autoExpo: Record<string, number>;
}> {
  return j("/api/constants");
}

export async function fetchDiagnostics(): Promise<Record<string, unknown>> {
  return j("/api/diagnostics");
}

export async function putSharpening(threshold: number, radius: number, strength: number): Promise<void> {
  await j("/api/sharpening", {
    method: "PUT",
    body: JSON.stringify({ threshold, radius, strength }),
  });
}

export async function putPreviewSoftwareSharp(percent: number): Promise<void> {
  await j("/api/preview/software-sharp", {
    method: "PUT",
    body: JSON.stringify({ percent }),
  });
}

export async function postPreviewMaxFps(): Promise<void> {
  await j("/api/preview/max-fps", { method: "POST", body: "{}" });
}

export async function putPreciseFramerate(tenths: number): Promise<void> {
  await j("/api/preview/precise-framerate", {
    method: "PUT",
    body: JSON.stringify({ value: tenths }),
  });
}

export async function putSpeedLevel(level: number): Promise<void> {
  await j("/api/speed-level", {
    method: "PUT",
    body: JSON.stringify({ value: level }),
  });
}

export async function putRealtimeMode(mode: number): Promise<void> {
  await j("/api/realtime-mode", {
    method: "PUT",
    body: JSON.stringify({ value: mode }),
  });
}
