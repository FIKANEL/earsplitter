import os
import sys
import asyncio
import logging
from typing import Optional, List
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, validator

# Add backend directory to sys.path
sys.path.insert(0, os.path.dirname(__file__))
from audio_engine import audio_engine, SessionState

app = FastAPI(
    title="EarSplitter Audio Studio API",
    description="Windows Audio Channel Splitter & Per-Application Router API",
    version="1.0.0"
)

# Secure CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:*", "http://127.0.0.1:*", "http://localhost:8000", "http://127.0.0.1:8000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# --- Input Validation Models (Secure Coding Practice) ---

class PanRequest(BaseModel):
    proc_name: str = Field(..., min_length=1, max_length=128, description="Target process executable name")
    pan: float = Field(..., ge=-1.0, le=1.0, description="Panning level from -1.0 (Left) to 1.0 (Right)")
    mode: Optional[str] = Field("CUSTOM", max_length=32)

    @validator("proc_name")
    def sanitize_proc_name(cls, v):
        # Sanitize to prevent path traversal or command injection
        cleaned = os.path.basename(v.strip())
        if not cleaned.endswith(".exe") and not cleaned.isalnum():
            # Allow common process names
            pass
        return cleaned

class VolumeRequest(BaseModel):
    pid: int = Field(..., ge=0, description="Process ID")
    proc_name: str = Field(..., min_length=1, max_length=128)
    volume: float = Field(..., ge=0.0, le=1.0, description="Volume level from 0.0 to 1.0")

class MuteRequest(BaseModel):
    pid: int = Field(..., ge=0)
    proc_name: str = Field(..., min_length=1, max_length=128)
    muted: bool

class PresetRequest(BaseModel):
    profile: str = Field(..., min_length=1, max_length=64)

# --- WebSocket Client Manager ---

class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast_json(self, data: dict):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(data)
            except Exception:
                disconnected.append(connection)
        for dead in disconnected:
            self.disconnect(dead)

manager = ConnectionManager()

# --- API Endpoints ---

@app.get("/api/sessions")
async def get_sessions():
    """Retrieve all active Windows audio sessions."""
    try:
        sessions = audio_engine.scan_sessions()
        return {"status": "success", "sessions": [s.__dict__ for s in sessions]}
    except Exception as e:
        logging.error(f"Error scanning sessions: {e}")
        raise HTTPException(status_code=500, detail="Failed to retrieve Windows audio sessions.")

@app.post("/api/session/pan")
async def update_pan(req: PanRequest):
    """Update Left/Right earphone panning balance for a target process."""
    try:
        audio_engine.set_pan(req.proc_name, req.pan, req.mode)
        return {"status": "success", "proc_name": req.proc_name, "pan": req.pan, "mode": req.mode}
    except Exception as e:
        logging.error(f"Error setting pan: {e}")
        raise HTTPException(status_code=500, detail="Failed to update channel balance.")

@app.post("/api/session/volume")
async def update_volume(req: VolumeRequest):
    """Update master volume for a target process."""
    try:
        audio_engine.set_volume(req.pid, req.proc_name, req.volume)
        return {"status": "success", "pid": req.pid, "volume": req.volume}
    except Exception as e:
        logging.error(f"Error setting volume: {e}")
        raise HTTPException(status_code=500, detail="Failed to update application volume.")

@app.post("/api/session/mute")
async def update_mute(req: MuteRequest):
    """Toggle mute state for a target process."""
    try:
        audio_engine.set_mute(req.pid, req.proc_name, req.muted)
        return {"status": "success", "pid": req.pid, "muted": req.muted}
    except Exception as e:
        logging.error(f"Error setting mute: {e}")
        raise HTTPException(status_code=500, detail="Failed to toggle mute state.")

@app.post("/api/preset")
async def apply_preset(req: PresetRequest):
    """Apply a preset panning layout profile."""
    valid_presets = ["DUAL_MEET", "STUDY_MUSIC", "GAMING_CALL", "RESET_CENTER"]
    if req.profile not in valid_presets:
        raise HTTPException(status_code=400, detail=f"Invalid preset profile. Must be one of {valid_presets}")
    
    try:
        audio_engine.apply_preset_profile(req.profile)
        return {"status": "success", "profile": req.profile}
    except Exception as e:
        logging.error(f"Error applying preset: {e}")
        raise HTTPException(status_code=500, detail="Failed to apply audio preset.")

# --- WebSocket Live Audio Stream ---

@app.websocket("/ws/audio-stream")
async def websocket_endpoint(websocket: WebSocket):
    await manager.connect(websocket)
    try:
        while True:
            # Poll audio sessions and meters every 100ms
            sessions = audio_engine.scan_sessions()
            payload = {
                "type": "AUDIO_STATE_UPDATE",
                "timestamp": asyncio.get_event_loop().time(),
                "sessions": [s.__dict__ for s in sessions]
            }
            await websocket.send_json(payload)
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logging.debug(f"WebSocket closed: {e}")
        manager.disconnect(websocket)

# --- Serve Static Frontend ---

frontend_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend")
if os.path.exists(frontend_dir):
    app.mount("/static", StaticFiles(directory=frontend_dir), name="static")

    @app.get("/")
    async def serve_index():
        return FileResponse(os.path.join(frontend_dir, "index.html"))
