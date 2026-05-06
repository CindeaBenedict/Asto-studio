"""
Touptek Toupcam wrapper for the HTTP/WebSocket server.

Requires libtoupcam.dylib next to toupcam.py (standard SDK layout), or on DYLD_LIBRARY_PATH.
"""
from __future__ import annotations

import ctypes
import io
import logging
import sys
import threading
from collections import deque
from typing import Any, Callable, Deque, Dict, List, Optional

import numpy as np
from PIL import Image, ImageFilter

import toupcam_path  # noqa: F401 — extend sys.path before import

from toupcam import (  # type: ignore
    HRESULTException,
    TOUPCAM_EVENT_IMAGE,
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
    TOUPCAM_OPTION_SHARPENING,
    TOUPCAM_OPTION_TEC,
    TOUPCAM_OPTION_TECTARGET,
    TOUPCAM_OPTION_TRIGGER,
    TOUPCAM_OPTION_PRECISE_FRAMERATE,
    TOUPCAM_OPTION_MAX_PRECISE_FRAMERATE,
    TOUPCAM_OPTION_MIN_PRECISE_FRAMERATE,
    Toupcam,
    ToupcamFrameInfoV4,
)

JpegListener = Callable[[bytes], None]
_log = logging.getLogger(__name__)

# SDK: TOUPCAM_OPTION_PRECISE_FRAMERATE uses 0.1 fps units (600 = 60.0 fps)
_DEFAULT_FPS_TENTHS = 600


def _hr_name(hr: int) -> str:
    m = {
        0x8000FFFF: "E_UNEXPECTED",
        0x80004001: "E_NOTIMPL",
        0x80070005: "E_ACCESSDENIED",
        0x8007000E: "E_OUTOFMEMORY",
        0x80070057: "E_INVALIDARG",
        0x8007001F: "E_GEN_FAILURE",
        0x800700AA: "E_BUSY",
    }
    return m.get(hr & 0xFFFFFFFF, f"HRESULT_0x{hr & 0xFFFFFFFF:08X}")


class CameraService:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cam: Optional[Toupcam] = None
        self._running = False
        self._jpeg_listeners: List[JpegListener] = []
        self._last_jpeg: Deque[bytes] = deque(maxlen=1)
        self._stream_enabled = True
        self._pull_warned = 0
        self._software_preview_sharp = 0  # PIL UnsharpMask percent, 0 = off
        self._init_sdk()

    def _init_sdk(self) -> None:
        """Match vendor samples: GigE/PCIe hooks + macOS HotPlug before enumeration."""
        try:
            Toupcam.GigeEnable(None, None)
        except Exception:
            pass
        try:
            Toupcam.PciEnable(None, None)
        except Exception:
            pass
        if sys.platform == "darwin":
            try:
                Toupcam.HotPlug(None, None)
            except Exception:
                pass

    def add_jpeg_listener(self, fn: JpegListener) -> None:
        self._jpeg_listeners.append(fn)

    def remove_jpeg_listener(self, fn: JpegListener) -> None:
        try:
            self._jpeg_listeners.remove(fn)
        except ValueError:
            pass

    def _emit_jpeg(self, data: bytes) -> None:
        self._last_jpeg.append(data)
        for fn in list(self._jpeg_listeners):
            try:
                fn(data)
            except Exception:
                pass

    def sdk_version(self) -> str:
        v = Toupcam.Version()
        if isinstance(v, bytes):
            return v.decode("ascii", errors="replace")
        return str(v)

    def enum_cameras(self) -> List[Dict[str, Any]]:
        devices = Toupcam.EnumV2()
        out: List[Dict[str, Any]] = []
        for d in devices:
            m = d.model
            resolutions = [{"width": r.width, "height": r.height} for r in (m.res or [])]
            out.append(
                {
                    "displayName": d.displayname,
                    "id": d.id,
                    "model": m.name,
                    "flag": m.flag,
                    "maxSpeed": m.maxspeed,
                    "previewCount": m.preview,
                    "stillCount": m.still,
                    "maxFanSpeed": m.maxfanspeed,
                    "ioControlCount": m.ioctrol,
                    "pixelSizeUm": [m.xpixsz, m.ypixsz],
                    "resolutions": resolutions,
                }
            )
        return out

    @staticmethod
    def _apply_default_60fps(cam: Toupcam) -> None:
        """60 fps default: no legacy frame cap; precise framerate 60.0 when supported (clamped to device range)."""
        try:
            cam.put_Option(TOUPCAM_OPTION_FRAMERATE, 0)
        except HRESULTException:
            pass
        try:
            vmax = cam.get_Option(TOUPCAM_OPTION_MAX_PRECISE_FRAMERATE)
            vmin = cam.get_Option(TOUPCAM_OPTION_MIN_PRECISE_FRAMERATE)
        except HRESULTException:
            return
        if vmax <= 0:
            return
        lo = int(vmin) if vmin > 0 else 0
        hi = int(vmax)
        target = max(lo, min(_DEFAULT_FPS_TENTHS, hi))
        try:
            cam.put_Option(TOUPCAM_OPTION_PRECISE_FRAMERATE, target)
        except HRESULTException:
            pass

    def open(self, camera_id: Optional[str]) -> Dict[str, Any]:
        with self._lock:
            self._shutdown_unlocked()
            cam = Toupcam.Open(camera_id.encode("ascii") if camera_id else None)
            if cam is None:
                raise RuntimeError("Toupcam_Open returned NULL (camera in use or not found)")
            self._apply_default_60fps(cam)
            self._cam = cam
            self._running = False
            return self._identity_unlocked()

    def open_by_index(self, index: int) -> Dict[str, Any]:
        """Same as vendor samples when opening by slot index (0 = first USB camera)."""
        with self._lock:
            self._shutdown_unlocked()
            cam = Toupcam.OpenByIndex(int(index))
            if cam is None:
                raise RuntimeError("Toupcam_OpenByIndex returned NULL (no camera at that index or busy)")
            self._apply_default_60fps(cam)
            self._cam = cam
            self._running = False
            return self._identity_unlocked()

    def _identity_unlocked(self) -> Dict[str, Any]:
        assert self._cam is not None
        c = self._cam
        return {
            "serial": c.SerialNumber(),
            "firmware": c.FwVersion(),
            "hardware": c.HwVersion(),
            "mono": c.MonoMode(),
            "maxBitDepth": c.MaxBitDepth(),
            "resolutionIndex": c.get_eSize(),
            "resolutionCount": c.ResolutionNumber(),
        }

    def close(self) -> None:
        with self._lock:
            self._shutdown_unlocked()

    def _shutdown_unlocked(self) -> None:
        if self._cam is not None:
            try:
                if self._running:
                    self._cam.Stop()
            except Exception:
                pass
            self._running = False
            try:
                self._cam.Close()
            except Exception:
                pass
            self._cam = None

    def _register_pull_mode(self, cam: Toupcam) -> None:
        """Must not run while holding ``_lock``: SDK may invoke the frame callback immediately."""

        def on_event(evt: int, _ctx: object) -> None:
            if evt != TOUPCAM_EVENT_IMAGE:
                return
            if not self._stream_enabled:
                return
            if not self._lock.acquire(blocking=False):
                return
            try:
                c = self._cam
                if c is None:
                    return
                self._grab_and_emit(c)
            finally:
                self._lock.release()

        cam.StartPullModeWithCallback(on_event, None)

    def start_live(self) -> None:
        with self._lock:
            if self._cam is None:
                raise RuntimeError("Camera not open")
            if self._running:
                return
            cam = self._cam
        self._register_pull_mode(cam)
        with self._lock:
            self._running = True

    def _grab_and_emit(self, cam: Toupcam) -> None:
        # FinalSize can be (0,0) before first frame; fall back to preview size (see python/samples/simplest.py).
        w, h = cam.get_FinalSize()
        if w <= 0 or h <= 0:
            w, h = cam.get_Size()
        if w <= 0 or h <= 0:
            return
        raw_mode = cam.get_Option(TOUPCAM_OPTION_RAW)
        info = ToupcamFrameInfoV4()
        try:
            if raw_mode:
                # 16-bit packed RAW: tight stride (rowPitch -1) => width * 2 bytes per row
                row_pitch = -1
                row_bytes = w * 2
                buf = (ctypes.c_char * (row_bytes * h))()
                cam.PullImageV4(buf, 0, 0, row_pitch, info)
                raw_u16 = np.frombuffer(buf, dtype=np.uint16).reshape((h, w))
                lo, hi = np.percentile(raw_u16, (1.0, 99.5))
                if hi <= lo:
                    hi = float(raw_u16.max()) + 1.0
                    lo = float(raw_u16.min())
                scaled = np.clip((raw_u16.astype(np.float32) - lo) / (hi - lo + 1e-9), 0, 1)
                rgb = (np.stack([scaled] * 3, axis=-1) * 255).astype(np.uint8)
                im = Image.fromarray(rgb, mode="RGB")
            else:
                # SDK default row pitch pads rows (TDIBWIDTHBYTES); use rowPitch=-1 for packed RGB24 (width*3 per row).
                buf = (ctypes.c_char * (w * h * 3))()
                cam.PullImageV4(buf, 0, 24, -1, info)
                im = Image.frombytes("RGB", (w, h), buf)

            pct = self._software_preview_sharp
            if pct > 0:
                im = im.filter(
                    ImageFilter.UnsharpMask(
                        radius=1.2,
                        percent=min(int(pct), 250),
                        threshold=2,
                    )
                )

            bio = io.BytesIO()
            im.save(bio, format="JPEG", quality=82, optimize=True)
            self._emit_jpeg(bio.getvalue())
        except HRESULTException as ex:
            if self._pull_warned < 8:
                self._pull_warned += 1
                _log.warning(
                    "PullImageV4 failed hr=0x%x",
                    ex.hr & 0xFFFFFFFF,
                )

    def stop_live(self) -> None:
        with self._lock:
            if self._cam is None or not self._running:
                return
            try:
                self._cam.Stop()
            finally:
                self._running = False

    def set_streaming(self, enabled: bool) -> None:
        self._stream_enabled = enabled

    def snapshot_jpeg(self) -> Optional[bytes]:
        if self._last_jpeg:
            return self._last_jpeg[-1]
        return None

    def _require_cam(self) -> Toupcam:
        if self._cam is None:
            raise RuntimeError("Camera not open")
        return self._cam

    def state(self) -> Dict[str, Any]:
        with self._lock:
            cam = self._cam
            if cam is None:
                return {"open": False}
            try:
                mn, mx, step = cam.get_ExpTimeRange()
                gmin, gmax, gdef = cam.get_ExpoAGainRange()
                auto = cam.get_AutoExpoEnable()
                return {
                    "open": True,
                    "live": self._running,
                    "identity": self._identity_unlocked(),
                    "exposureUs": cam.get_ExpoTime(),
                    "realExposureUs": cam.get_RealExpoTime(),
                    "gainPercent": cam.get_ExpoAGain(),
                    "autoExpoMode": auto,
                    "autoExpoTarget": cam.get_AutoExpoTarget(),
                    "expTimeRange": {"min": mn, "max": mx, "step": step},
                    "gainRange": {"min": gmin, "max": gmax, "default": gdef},
                    "temperatureTenthsC": self._safe_cam_int(cam.get_Temperature),
                    "tecOn": cam.get_Option(TOUPCAM_OPTION_TEC),
                    "tecTargetTenthsC": cam.get_Option(TOUPCAM_OPTION_TECTARGET),
                    "fan": cam.get_Option(TOUPCAM_OPTION_FAN),
                    "raw": cam.get_Option(TOUPCAM_OPTION_RAW),
                    "bitDepth16": cam.get_Option(TOUPCAM_OPTION_BITDEPTH),
                    "rgbOption": cam.get_Option(TOUPCAM_OPTION_RGB),
                    "trigger": cam.get_Option(TOUPCAM_OPTION_TRIGGER),
                    "bandwidth": cam.get_Option(TOUPCAM_OPTION_BANDWIDTH),
                    "frameRateLimit": cam.get_Option(TOUPCAM_OPTION_FRAMERATE),
                    "conversionGain": cam.get_Option(TOUPCAM_OPTION_CG),
                    "digitalBinning": cam.get_Option(TOUPCAM_OPTION_BINNING),
                    "rotate": cam.get_Option(TOUPCAM_OPTION_ROTATE),
                    "lowNoise": cam.get_Option(TOUPCAM_OPTION_LOW_NOISE),
                    "highFullWell": cam.get_Option(TOUPCAM_OPTION_HIGH_FULLWELL),
                    "denoise": cam.get_Option(TOUPCAM_OPTION_DENOISE),
                    "ffc": cam.get_Option(TOUPCAM_OPTION_FFC),
                    "histogramMode": cam.get_Option(TOUPCAM_OPTION_HISTOGRAM),
                    "linearTone": cam.get_Option(TOUPCAM_OPTION_LINEAR),
                    "curveTone": cam.get_Option(TOUPCAM_OPTION_CURVE),
                    "isp": cam.get_Option(TOUPCAM_OPTION_ISP),
                    "tempTint": cam.get_TempTint(),
                    "sdkSharpening": self._read_sdk_sharpening(cam),
                    "softwarePreviewSharpPercent": self._software_preview_sharp,
                    "speedLevel": self._safe_cam_prop(lambda: cam.get_Speed()),
                    "maxSpeedLevel": self._safe_cam_prop(lambda: cam.MaxSpeed()),
                    "realTimeMode": self._safe_cam_prop(lambda: cam.get_RealTime()),
                    "preciseFramerateMax": self._safe_option(cam, TOUPCAM_OPTION_MAX_PRECISE_FRAMERATE),
                    "preciseFramerateMin": self._safe_option(cam, TOUPCAM_OPTION_MIN_PRECISE_FRAMERATE),
                    "preciseFramerate": self._safe_option(cam, TOUPCAM_OPTION_PRECISE_FRAMERATE),
                }
            except HRESULTException as e:
                return {"open": True, "error": _hr_name(e.hr), "hr": e.hr}

    @staticmethod
    def _safe_cam_int(fn: Callable[[], int]) -> Optional[int]:
        try:
            return int(fn())
        except HRESULTException:
            return None

    @staticmethod
    def _safe_cam_prop(fn: Callable[[], Any]) -> Optional[Any]:
        try:
            return fn()
        except HRESULTException:
            return None

    @staticmethod
    def _safe_option(cam: Toupcam, opt: int) -> Optional[int]:
        try:
            return cam.get_Option(opt)
        except HRESULTException:
            return None

    @staticmethod
    def _read_sdk_sharpening(cam: Toupcam) -> Optional[Dict[str, int]]:
        try:
            v = cam.get_Option(TOUPCAM_OPTION_SHARPENING)
            return {
                "threshold": (v >> 24) & 0xFF,
                "radius": (v >> 16) & 0xFF,
                "strength": v & 0xFFFF,
            }
        except HRESULTException:
            return None

    def put_sdk_sharpening(self, threshold: int, radius: int, strength: int) -> None:
        packed = ((int(threshold) & 0xFF) << 24) | ((int(radius) & 0xFF) << 16) | (int(strength) & 0xFFFF)
        with self._lock:
            self._require_cam().put_Option(TOUPCAM_OPTION_SHARPENING, packed)

    def set_software_preview_sharp(self, percent: int) -> None:
        self._software_preview_sharp = max(0, min(250, int(percent)))

    def boost_preview_fps(self) -> None:
        """Best-effort: remove FPS cap, max USB bandwidth, realtime deque, max sensor speed, max precise FPS."""
        with self._lock:
            c = self._require_cam()
            try:
                c.put_Option(TOUPCAM_OPTION_FRAMERATE, 0)
            except HRESULTException:
                pass
            try:
                c.put_Option(TOUPCAM_OPTION_BANDWIDTH, 100)
            except HRESULTException:
                pass
            try:
                c.put_RealTime(1)
            except HRESULTException:
                pass
            try:
                c.put_Speed(c.MaxSpeed())
            except HRESULTException:
                pass
            try:
                vmax = c.get_Option(TOUPCAM_OPTION_MAX_PRECISE_FRAMERATE)
                if vmax > 0:
                    c.put_Option(TOUPCAM_OPTION_PRECISE_FRAMERATE, vmax)
            except HRESULTException:
                pass

    def put_precise_framerate(self, value_tenths_fps: int) -> None:
        with self._lock:
            self._require_cam().put_Option(TOUPCAM_OPTION_PRECISE_FRAMERATE, int(value_tenths_fps))

    def put_speed_level(self, level: int) -> None:
        with self._lock:
            self._require_cam().put_Speed(int(level))

    def put_realtime_mode(self, mode: int) -> None:
        with self._lock:
            self._require_cam().put_RealTime(int(mode))

    def put_exposure_us(self, value: int) -> None:
        with self._lock:
            self._require_cam().put_ExpoTime(int(value))

    def put_gain(self, value: int) -> None:
        with self._lock:
            self._require_cam().put_ExpoAGain(int(value))

    def put_auto_expo(self, mode: int) -> None:
        with self._lock:
            self._require_cam().put_AutoExpoEnable(int(mode))

    def put_auto_target(self, target: int) -> None:
        with self._lock:
            self._require_cam().put_AutoExpoTarget(int(target))

    def put_resolution_index(self, idx: int) -> None:
        restart: Optional[Toupcam] = None
        with self._lock:
            cam = self._require_cam()
            was_live = self._running
            if was_live:
                cam.Stop()
                self._running = False
            cam.put_eSize(int(idx))
            if was_live:
                restart = cam
        if restart is not None:
            self._register_pull_mode(restart)
            with self._lock:
                self._running = True

    def put_option(self, option: int, value: int) -> None:
        with self._lock:
            self._require_cam().put_Option(int(option), int(value))

    def get_option(self, option: int) -> int:
        with self._lock:
            return self._require_cam().get_Option(int(option))

    def put_temp_tint(self, temp: int, tint: int) -> None:
        with self._lock:
            self._require_cam().put_TempTint(int(temp), int(tint))

    def put_wb_gain(self, r: int, g: int, b: int) -> None:
        with self._lock:
            self._require_cam().put_WhiteBalanceGain([int(r), int(g), int(b)])

    def put_tec(self, on: bool) -> None:
        with self._lock:
            self._require_cam().put_Option(TOUPCAM_OPTION_TEC, 1 if on else 0)

    def put_tec_target_tenths(self, tenths: int) -> None:
        with self._lock:
            self._require_cam().put_Option(TOUPCAM_OPTION_TECTARGET, int(tenths))

    def put_temperature_target(self, tenths: int) -> None:
        with self._lock:
            self._require_cam().put_Temperature(int(tenths))

    def soft_trigger(self, n: int = 1) -> None:
        with self._lock:
            self._require_cam().Trigger(int(n) & 0xFFFF)

def safe_call(fn: Callable[..., Any], *a: Any, **kw: Any) -> Any:
    try:
        return fn(*a, **kw)
    except HRESULTException as e:
        raise RuntimeError(_hr_name(e.hr)) from e
