"""
Touptek Toupcam control server for the React UI.

Place libtoupcam.dylib in toupcamsdk.20260128/python/ (next to toupcam.py) on macOS.
"""
from __future__ import annotations

import asyncio
import queue
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import toupcam_path  # noqa: F401 — link TOUPCAM_DYLIB before CameraService loads toupcam

from camera_service import CameraService, safe_call

from toupcam import (  # type: ignore
    TOUPCAM_OPTION_AUTOEXP_POLICY,
    TOUPCAM_OPTION_AUTOEXPOSURE_PERCENT,
    TOUPCAM_OPTION_BANDWIDTH,
    TOUPCAM_OPTION_BINNING,
    TOUPCAM_OPTION_BITDEPTH,
    TOUPCAM_OPTION_CG,
    TOUPCAM_OPTION_CURVE,
    TOUPCAM_OPTION_DENOISE,
    TOUPCAM_OPTION_FAN,
    TOUPCAM_OPTION_FFC,
    TOUPCAM_OPTION_FRAMERATE,
    TOUPCAM_OPTION_HIGH_FULLWELL,
    TOUPCAM_OPTION_HISTOGRAM,
    TOUPCAM_OPTION_ISP,
    TOUPCAM_OPTION_LINEAR,
    TOUPCAM_OPTION_LOW_NOISE,
    TOUPCAM_OPTION_RAW,
    TOUPCAM_OPTION_RGB,
    TOUPCAM_OPTION_ROTATE,
    TOUPCAM_OPTION_TEC,
    TOUPCAM_OPTION_TECTARGET,
    TOUPCAM_OPTION_TRIGGER,
    TOUPCAM_OPTION_UPSIDE_DOWN,
    TOUPCAM_OPTION_COLORMATIX,
    TOUPCAM_OPTION_WBGAIN,
    TOUPCAM_OPTION_DEMOSAIC,
    TOUPCAM_OPTION_PIXEL_FORMAT,
    TOUPCAM_OPTION_READOUT_MODE,
    TOUPCAM_OPTION_GIGETIMEOUT,
    TOUPCAM_OPTION_SHARPENING,
    TOUPCAM_OPTION_PRECISE_FRAMERATE,
    TOUPCAM_OPTION_MAX_PRECISE_FRAMERATE,
    TOUPCAM_OPTION_MIN_PRECISE_FRAMERATE,
)

app = FastAPI(title="Astro Studio Camera", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

cam = CameraService()


class OpenBody(BaseModel):
    cameraId: Optional[str] = None


class OpenIndexBody(BaseModel):
    index: int = Field(default=0, ge=0, le=127)


class IntValue(BaseModel):
    value: int


class IntOptionBody(BaseModel):
    option: int
    value: int


class TempTintBody(BaseModel):
    temp: int
    tint: int


class WbGainBody(BaseModel):
    r: int
    g: int
    b: int


class SharpeningBody(BaseModel):
    threshold: int = Field(ge=0, le=255)
    radius: int = Field(ge=1, le=10)
    strength: int = Field(ge=0, le=500)


class SoftwareSharpBody(BaseModel):
    percent: int = Field(ge=0, le=250)


def _ex(err: Exception) -> HTTPException:
    return HTTPException(status_code=400, detail=str(err))


@app.get("/api/health")
def health() -> Dict[str, Any]:
    try:
        v = cam.sdk_version()
    except Exception as e:  # noqa: BLE001
        return {
            "ok": "degraded",
            "sdk": "",
            "error": str(e),
            "hint": (
                "Install the native library: download the Touptek SDK from "
                "https://www.touptekphotonics.com/download/?category=SDK "
                "and copy macOS libtoupcam.dylib into toupcamsdk.20260128/python/ "
                "next to toupcam.py, or set env TOUPCAM_DYLIB to the full path "
                "to that file and restart the backend."
            ),
        }
    return {"ok": "yes", "sdk": v}


@app.get("/api/diagnostics")
def diagnostics() -> Dict[str, Any]:
    """USB/image path uses vendor SDK only — not UVC. Helps debug empty enumeration."""
    import sys

    result: Dict[str, Any] = {
        "platform": sys.platform,
        "imagePath": (
            "Touptek cameras use a proprietary USB protocol implemented in libtoupcam.dylib. "
            "They are not standard UVC webcams; you cannot read frames with AVFoundation/OpenCV "
            "without the vendor SDK."
        ),
    }
    try:
        result["sdkVersion"] = cam.sdk_version()
    except Exception as e:  # noqa: BLE001
        result["sdkError"] = str(e)
        return result

    try:
        devices = cam.enum_cameras()
        result["enumCount"] = len(devices)
        result["devices"] = [
            {"id": d["id"], "displayName": d["displayName"], "model": d["model"]}
            for d in devices
        ]
    except Exception as e:  # noqa: BLE001
        result["enumError"] = str(e)

    result["ifEmpty"] = [
        "Close SharpCap, ToupLite, Toupcam sample apps, or any app that already opened the camera.",
        "Use a USB 3 port with a data-capable cable (charge-only cables will not work).",
        "Unplug the camera, wait a few seconds, plug back in, then Refresh list.",
        "Try Toupcam_OpenByIndex(0) from a Python REPL in toupcamsdk.20260128/python if enum stays empty.",
    ]
    return result


@app.get("/api/cameras")
def list_cameras() -> List[Dict[str, Any]]:
    try:
        return cam.enum_cameras()
    except OSError as e:
        raise HTTPException(
            status_code=503,
            detail=f"Native library not loaded: {e}. Place libtoupcam.dylib next to toupcam.py under toupcamsdk.20260128/python/.",
        ) from e
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.get("/api/state")
def get_state() -> Dict[str, Any]:
    return cam.state()


@app.post("/api/open")
def open_camera(body: OpenBody) -> Dict[str, Any]:
    try:
        return safe_call(cam.open, body.cameraId)
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.post("/api/open-index")
def open_camera_by_index(body: OpenIndexBody) -> Dict[str, Any]:
    try:
        return safe_call(cam.open_by_index, body.index)
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.post("/api/close")
def close_camera() -> Dict[str, str]:
    cam.close()
    return {"ok": "true"}


@app.post("/api/live/start")
def live_start() -> Dict[str, str]:
    try:
        safe_call(cam.start_live)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.post("/api/live/stop")
def live_stop() -> Dict[str, str]:
    try:
        safe_call(cam.stop_live)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/sharpening")
def put_sharpening_isp(body: SharpeningBody) -> Dict[str, str]:
    try:
        safe_call(cam.put_sdk_sharpening, body.threshold, body.radius, body.strength)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/preview/software-sharp")
def put_preview_software_sharp(body: SoftwareSharpBody) -> Dict[str, int]:
    cam.set_software_preview_sharp(body.percent)
    return {"percent": body.percent}


@app.post("/api/preview/max-fps")
def post_preview_max_fps() -> Dict[str, str]:
    try:
        safe_call(cam.boost_preview_fps)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/preview/precise-framerate")
def put_preview_precise_fps(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_precise_framerate, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/speed-level")
def put_speed_level(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_speed_level, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/realtime-mode")
def put_realtime_mode_route(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_realtime_mode, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/exposure")
def put_exposure(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_exposure_us, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/gain")
def put_gain(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_gain, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/auto-exposure")
def put_auto_exposure(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_auto_expo, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/auto-exposure-target")
def put_auto_target(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_auto_target, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/resolution")
def put_resolution(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_resolution_index, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/option")
def put_option(body: IntOptionBody) -> Dict[str, str]:
    try:
        safe_call(cam.put_option, body.option, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.get("/api/option/{option_id}")
def get_option(option_id: int) -> Dict[str, int]:
    try:
        return {"value": safe_call(cam.get_option, option_id)}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/temp-tint")
def put_temp_tint(body: TempTintBody) -> Dict[str, str]:
    try:
        safe_call(cam.put_temp_tint, body.temp, body.tint)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/wb-gain")
def put_wb_gain(body: WbGainBody) -> Dict[str, str]:
    try:
        safe_call(cam.put_wb_gain, body.r, body.g, body.b)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


class TecBody(BaseModel):
    on: bool


@app.put("/api/tec")
def put_tec(body: TecBody) -> Dict[str, str]:
    try:
        safe_call(cam.put_tec, body.on)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/tec-target")
def put_tec_target(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_tec_target_tenths, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.put("/api/sensor-temperature-target")
def put_sensor_temp_target(body: IntValue) -> Dict[str, str]:
    try:
        safe_call(cam.put_temperature_target, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.post("/api/trigger")
def trigger(body: IntValue = IntValue(value=1)) -> Dict[str, str]:
    try:
        safe_call(cam.soft_trigger, body.value)
        return {"ok": "true"}
    except Exception as e:  # noqa: BLE001
        raise _ex(e) from e


@app.get("/api/constants")
def constants() -> Dict[str, Any]:
    return {
        "options": {
            "RAW": TOUPCAM_OPTION_RAW,
            "BITDEPTH": TOUPCAM_OPTION_BITDEPTH,
            "RGB": TOUPCAM_OPTION_RGB,
            "TRIGGER": TOUPCAM_OPTION_TRIGGER,
            "TEC": TOUPCAM_OPTION_TEC,
            "TECTARGET": TOUPCAM_OPTION_TECTARGET,
            "FAN": TOUPCAM_OPTION_FAN,
            "BANDWIDTH": TOUPCAM_OPTION_BANDWIDTH,
            "FRAMERATE": TOUPCAM_OPTION_FRAMERATE,
            "BINNING": TOUPCAM_OPTION_BINNING,
            "CG": TOUPCAM_OPTION_CG,
            "ROTATE": TOUPCAM_OPTION_ROTATE,
            "FFC": TOUPCAM_OPTION_FFC,
            "LINEAR": TOUPCAM_OPTION_LINEAR,
            "CURVE": TOUPCAM_OPTION_CURVE,
            "HISTOGRAM": TOUPCAM_OPTION_HISTOGRAM,
            "ISP": TOUPCAM_OPTION_ISP,
            "DENOISE": TOUPCAM_OPTION_DENOISE,
            "LOW_NOISE": TOUPCAM_OPTION_LOW_NOISE,
            "HIGH_FULLWELL": TOUPCAM_OPTION_HIGH_FULLWELL,
            "AUTOEXP_POLICY": TOUPCAM_OPTION_AUTOEXP_POLICY,
            "AUTOEXPOSURE_PERCENT": TOUPCAM_OPTION_AUTOEXPOSURE_PERCENT,
            "UPSIDE_DOWN": TOUPCAM_OPTION_UPSIDE_DOWN,
            "COLORMATIX": TOUPCAM_OPTION_COLORMATIX,
            "WBGAIN": TOUPCAM_OPTION_WBGAIN,
            "DEMOSAIC": TOUPCAM_OPTION_DEMOSAIC,
            "PIXEL_FORMAT": TOUPCAM_OPTION_PIXEL_FORMAT,
            "READOUT_MODE": TOUPCAM_OPTION_READOUT_MODE,
            "GIGETIMEOUT": TOUPCAM_OPTION_GIGETIMEOUT,
            "SHARPENING": TOUPCAM_OPTION_SHARPENING,
            "PRECISE_FRAMERATE": TOUPCAM_OPTION_PRECISE_FRAMERATE,
            "MAX_PRECISE_FRAMERATE": TOUPCAM_OPTION_MAX_PRECISE_FRAMERATE,
            "MIN_PRECISE_FRAMERATE": TOUPCAM_OPTION_MIN_PRECISE_FRAMERATE,
        },
        "triggerModes": {
            "VIDEO": 0,
            "SOFTWARE": 1,
            "EXTERNAL": 2,
            "EXT_PLUS_SOFT": 3,
        },
        "autoExpo": {"OFF": 0, "CONTINUOUS": 1, "ONCE": 2},
    }


@app.websocket("/ws/preview")
async def ws_preview(ws: WebSocket) -> None:
    await ws.accept()
    jpeg_q: queue.Queue[Optional[bytes]] = queue.Queue(maxsize=3)

    def on_jpeg(data: bytes) -> None:
        try:
            jpeg_q.put_nowait(data)
        except queue.Full:
            try:
                jpeg_q.get_nowait()
            except queue.Empty:
                pass
            try:
                jpeg_q.put_nowait(data)
            except queue.Full:
                pass

    cam.add_jpeg_listener(on_jpeg)
    try:
        snap = cam.snapshot_jpeg()
        if snap:
            await ws.send_bytes(snap)
        while True:
            payload = await asyncio.to_thread(jpeg_q.get)
            if payload is None:
                break
            await ws.send_bytes(payload)
    except WebSocketDisconnect:
        pass
    finally:
        cam.remove_jpeg_listener(on_jpeg)


class StreamToggle(BaseModel):
    enabled: bool = Field(default=True)


@app.put("/api/stream/enabled")
def stream_toggle(body: StreamToggle) -> Dict[str, bool]:
    cam.set_streaming(body.enabled)
    return {"enabled": body.enabled}
