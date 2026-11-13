import os
import sys
import time
import json
import logging
import threading
import numpy as np
import psutil
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, asdict

# Windows Audio Session API
import pyaudiowpatch as pyaudio
from comtypes import GUID, IUnknown, COMMETHOD, HRESULT
from ctypes import POINTER, c_float
from ctypes.wintypes import DWORD
from pycaw.pycaw import AudioUtilities, ISimpleAudioVolume, IAudioMeterInformation

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

PRESETS_FILE = os.path.join(os.path.dirname(__file__), "presets.json")

@dataclass
class SessionState:
    pid: int
    name: str
    display_name: str
    volume: float  # 0.0 to 1.0
    muted: bool
    pan: float  # -1.0 (100% Left) to 1.0 (100% Right), 0.0 is Center
    channel_mode: str  # "LEFT", "RIGHT", "CENTER", "CUSTOM"
    peak_l: float = 0.0
    peak_r: float = 0.0
    is_active: bool = True

class AudioEngine:
    def __init__(self):
        self._lock = threading.Lock()
        # Key: pid or proc_name
        self.session_configs: Dict[str, Dict] = {}  # {proc_name: {"pan": float, "volume": float, "muted": bool}}
        self.load_presets_from_disk()

        self.pyaudio_instance: Optional[pyaudio.PyAudio] = None
        self.loopback_stream = None
        self.is_running = False
        self.audio_thread: Optional[threading.Thread] = None

        # Real-time peak meters per PID
        self.peak_meters: Dict[int, Tuple[float, float]] = {}

    def load_presets_from_disk(self):
        if os.path.exists(PRESETS_FILE):
            try:
                with open(PRESETS_FILE, "r", encoding="utf-8") as f:
                    self.session_configs = json.load(f)
                logging.info(f"Loaded {len(self.session_configs)} saved session configs.")
            except Exception as e:
                logging.error(f"Error loading presets: {e}")

    def save_presets_to_disk(self):
        try:
            with open(PRESETS_FILE, "w", encoding="utf-8") as f:
                json.dump(self.session_configs, f, indent=2)
        except Exception as e:
            logging.error(f"Error saving presets to disk: {e}")

    def get_friendly_name(self, proc_name: str, pid: int) -> str:
        name_lower = proc_name.lower()
        friendly_map = {
            "chrome.exe": "Google Chrome / Meet",
            "msedge.exe": "Microsoft Edge",
            "firefox.exe": "Mozilla Firefox",
            "zoom.exe": "Zoom Meeting",
            "teams.exe": "Microsoft Teams",
            "ms-teams.exe": "Microsoft Teams",
            "discord.exe": "Discord",
            "spotify.exe": "Spotify",
            "vlc.exe": "VLC Media Player",
            "wmplayer.exe": "Windows Media Player",
            "slack.exe": "Slack",
            "whatsapp.exe": "WhatsApp Desktop",
            "telegram.exe": "Telegram Desktop",
            "opera.exe": "Opera Browser",
            "brave.exe": "Brave Browser"
        }
        if name_lower in friendly_map:
            return friendly_map[name_lower]

        # Try psutil process name or window title
        try:
            proc = psutil.Process(pid)
            return proc.name().replace(".exe", "").capitalize()
        except Exception:
            return proc_name.replace(".exe", "").capitalize()

    def scan_sessions(self) -> List[SessionState]:
        sessions_list = []
        try:
            try:
                import comtypes
                comtypes.CoInitialize()
            except Exception:
                pass

            raw_sessions = AudioUtilities.GetAllSessions()
        except Exception as e:
            logging.error(f"Error getting WASAPI sessions: {e}")
            return []

        seen_pids = set()

        for s in raw_sessions:
            if not s.Process:
                continue

            pid = s.Process.pid
            proc_name = s.Process.name()

            if pid in seen_pids or pid == 0:
                continue
            seen_pids.add(pid)

            # Volume & Mute control
            try:
                simple_vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                vol = simple_vol.GetMasterVolume()
                muted = bool(simple_vol.GetMute())
            except Exception:
                vol = 1.0
                muted = False

            # Audio Meter Information
            peak_l = 0.0
            peak_r = 0.0
            try:
                meter = s._ctl.QueryInterface(IAudioMeterInformation)
                peak_val = meter.GetPeakValue()
                peak_l = peak_val
                peak_r = peak_val
            except Exception:
                pass

            # Retrieve saved config if present
            proc_key = proc_name.lower()
            config = self.session_configs.get(proc_key, {"pan": 0.0, "channel_mode": "CENTER"})
            pan = config.get("pan", 0.0)
            channel_mode = config.get("channel_mode", "CENTER")

            friendly_name = self.get_friendly_name(proc_name, pid)

            state = SessionState(
                pid=pid,
                name=proc_name,
                display_name=friendly_name,
                volume=round(vol, 2),
                muted=muted,
                pan=round(pan, 2),
                channel_mode=channel_mode,
                peak_l=round(peak_l, 3),
                peak_r=round(peak_r, 3),
                is_active=True
            )
            sessions_list.append(state)

        return sessions_list

    def set_pan(self, proc_name: str, pan_value: float, mode: Optional[str] = None):
        """
        pan_value: -1.0 (100% Left) to 1.0 (100% Right)
        mode: "LEFT", "RIGHT", "CENTER", "CUSTOM"
        """
        proc_key = proc_name.lower()
        if mode is None:
            if pan_value == -1.0:
                mode = "LEFT"
            elif pan_value == 1.0:
                mode = "RIGHT"
            elif pan_value == 0.0:
                mode = "CENTER"
            else:
                mode = "CUSTOM"

        if proc_key not in self.session_configs:
            self.session_configs[proc_key] = {}

        self.session_configs[proc_key]["pan"] = max(-1.0, min(1.0, float(pan_value)))
        self.session_configs[proc_key]["channel_mode"] = mode
        self.save_presets_to_disk()
        logging.info(f"Updated Pan for {proc_name}: pan={pan_value}, mode={mode}")

    def set_volume(self, pid: int, proc_name: str, volume: float):
        volume = max(0.0, min(1.0, float(volume)))
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass
        try:
            sessions = AudioUtilities.GetAllSessions()
            for s in sessions:
                if s.Process and (s.Process.pid == pid or s.Process.name().lower() == proc_name.lower()):
                    simple_vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                    simple_vol.SetMasterVolume(volume, None)
        except Exception as e:
            logging.error(f"Error setting volume for PID {pid}: {e}")

    def set_mute(self, pid: int, proc_name: str, muted: bool):
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass
        try:
            sessions = AudioUtilities.GetAllSessions()
            for s in sessions:
                if s.Process and (s.Process.pid == pid or s.Process.name().lower() == proc_name.lower()):
                    simple_vol = s._ctl.QueryInterface(ISimpleAudioVolume)
                    simple_vol.SetMute(int(muted), None)
        except Exception as e:
            logging.error(f"Error setting mute for PID {pid}: {e}")

    def apply_preset_profile(self, profile_type: str):
        """
        Available profiles:
        - "DUAL_MEET": Chrome/Meet -> LEFT (-1.0), Zoom -> RIGHT (1.0)
        - "STUDY_MUSIC": Spotify/Youtube -> LEFT (-0.8), Meet/Teams -> RIGHT (1.0)
        - "GAMING_CALL": Game -> CENTER (0.0), Discord -> RIGHT (1.0)
        - "RESET_CENTER": All apps to CENTER (0.0)
        """
        if profile_type == "DUAL_MEET":
            self.set_pan("chrome.exe", -1.0, "LEFT")
            self.set_pan("msedge.exe", -1.0, "LEFT")
            self.set_pan("zoom.exe", 1.0, "RIGHT")
            self.set_pan("teams.exe", 1.0, "RIGHT")
            self.set_pan("ms-teams.exe", 1.0, "RIGHT")
        elif profile_type == "STUDY_MUSIC":
            self.set_pan("spotify.exe", -1.0, "LEFT")
            self.set_pan("vlc.exe", -1.0, "LEFT")
            self.set_pan("chrome.exe", 1.0, "RIGHT")
            self.set_pan("zoom.exe", 1.0, "RIGHT")
        elif profile_type == "GAMING_CALL":
            self.set_pan("discord.exe", 1.0, "RIGHT")
            self.set_pan("teams.exe", 1.0, "RIGHT")
        elif profile_type == "RESET_CENTER":
            for k in list(self.session_configs.keys()):
                self.session_configs[k]["pan"] = 0.0
                self.session_configs[k]["channel_mode"] = "CENTER"
            self.save_presets_to_disk()

# Global Engine Instance
audio_engine = AudioEngine()
