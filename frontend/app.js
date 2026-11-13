/**
 * EarSplitter Audio Studio - Frontend Controller
 * Real-time WebSocket audio session manager & channel router
 */

let ws = null;
let currentSessions = [];
let isDraggingSlider = false;
let searchFilter = "";

document.addEventListener("DOMContentLoaded", () => {
    initWebSocket();
    setupEventListeners();
});

function initWebSocket() {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/audio-stream`;
    
    updateStatusBadge("connecting", "Connecting...");

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        updateStatusBadge("connected", "Live Engine Connected");
    };

    ws.onmessage = (event) => {
        try {
            const data = JSON.parse(event.data);
            if (data.type === "AUDIO_STATE_UPDATE") {
                currentSessions = data.sessions || [];
                renderUI();
            }
        } catch (err) {
            console.error("Error parsing WebSocket message:", err);
        }
    };

    ws.onerror = (err) => {
        console.error("WebSocket error:", err);
        updateStatusBadge("disconnected", "Connection Error");
    };

    ws.onclose = () => {
        updateStatusBadge("disconnected", "Engine Offline");
        // Reconnect after 2 seconds
        setTimeout(initWebSocket, 2000);
    };
}

function updateStatusBadge(state, text) {
    const badge = document.getElementById("wsStatus");
    const textEl = badge.querySelector(".status-text");
    badge.className = `status-badge ${state}`;
    textEl.textContent = text;
}

function setupEventListeners() {
    // Refresh button
    document.getElementById("btnRefresh").addEventListener("click", fetchSessionsHTTP);

    // Search filter
    document.getElementById("searchInput").addEventListener("input", (e) => {
        searchFilter = e.target.value.toLowerCase().trim();
        renderAppsGrid();
    });

    // Preset buttons
    document.querySelectorAll(".preset-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            const profile = btn.getAttribute("data-preset");
            applyPreset(profile);
        });
    });
}

async function fetchSessionsHTTP() {
    try {
        const res = await fetch("/api/sessions");
        const data = await res.json();
        if (data.status === "success") {
            currentSessions = data.sessions;
            renderUI();
        }
    } catch (err) {
        console.error("Error fetching sessions:", err);
    }
}

function renderUI() {
    renderAppsGrid();
    renderEarphoneMonitor();
}

function renderEarphoneMonitor() {
    const leftList = document.getElementById("leftAppsList");
    const rightList = document.getElementById("rightAppsList");

    const leftApps = [];
    const rightApps = [];

    let leftMasterPeak = 0;
    let rightMasterPeak = 0;

    currentSessions.forEach(app => {
        if (app.pan < 0) {
            leftApps.push(app.display_name);
        } else if (app.pan > 0) {
            rightApps.push(app.display_name);
        } else {
            leftApps.push(app.display_name);
            rightApps.push(app.display_name);
        }

        leftMasterPeak = Math.max(leftMasterPeak, app.peak_l || 0);
        rightMasterPeak = Math.max(rightMasterPeak, app.peak_r || 0);
    });

    // Render Left App Pills
    leftList.innerHTML = leftApps.length > 0 
        ? leftApps.map(name => `<div class="app-pill">${escapeHtml(name)}</div>`).join('')
        : '<div class="empty-pill">None assigned</div>';

    // Render Right App Pills
    rightList.innerHTML = rightApps.length > 0 
        ? rightApps.map(name => `<div class="app-pill">${escapeHtml(name)}</div>`).join('')
        : '<div class="empty-pill">None assigned</div>';

    // Update Master VU Meters
    document.getElementById("leftMasterVu").style.height = `${Math.min(100, leftMasterPeak * 100)}%`;
    document.getElementById("rightMasterVu").style.height = `${Math.min(100, rightMasterPeak * 100)}%`;
}

function renderAppsGrid() {
    const grid = document.getElementById("appsGrid");
    const appCountEl = document.getElementById("appCount");

    const filtered = currentSessions.filter(app => {
        if (!searchFilter) return true;
        return app.display_name.toLowerCase().includes(searchFilter) || app.name.toLowerCase().includes(searchFilter);
    });

    appCountEl.textContent = filtered.length;

    if (filtered.length === 0) {
        grid.innerHTML = `
            <div class="glass-card" style="padding: 40px; text-align: center; color: var(--text-secondary); grid-column: 1 / -1;">
                <i class="fa-solid fa-microphone-slash" style="font-size: 32px; margin-bottom: 12px; opacity: 0.5;"></i>
                <p>Tidak ada aplikasi pemutar audio yang terdeteksi.</p>
                <span style="font-size: 12px; color: var(--text-dim);">Buka aplikasi seperti Google Meet, Zoom, atau Spotify.</span>
            </div>
        `;
        return;
    }

    // Don't reconstruct full DOM if user is interacting with sliders
    if (isDraggingSlider) {
        updateMetersOnly(filtered);
        return;
    }

    grid.innerHTML = filtered.map(app => createAppCardHTML(app)).join('');
    attachCardEventListeners();
}

function updateMetersOnly(sessions) {
    sessions.forEach(app => {
        const card = document.getElementById(`card-${app.pid}`);
        if (card) {
            const meterL = card.querySelector(".meter-fill-l");
            const meterR = card.querySelector(".meter-fill-r");
            if (meterL) meterL.style.width = `${Math.min(100, (app.peak_l || 0) * 100)}%`;
            if (meterR) meterR.style.width = `${Math.min(100, (app.peak_r || 0) * 100)}%`;
        }
    });
}

function createAppCardHTML(app) {
    const isLeft = app.pan <= -0.5;
    const isRight = app.pan >= 0.5;
    const isCenter = !isLeft && !isRight;

    let modeClass = "mode-center";
    if (isLeft) modeClass = "mode-left";
    if (isRight) modeClass = "mode-right";

    const iconClass = getAppIconClass(app.name);

    return `
        <div class="app-card glass-card ${modeClass}" id="card-${app.pid}">
            <!-- Card Header -->
            <div class="card-top">
                <div class="app-identity">
                    <div class="app-avatar">
                        <i class="${iconClass}"></i>
                    </div>
                    <div class="app-info-text">
                        <h4>${escapeHtml(app.display_name)}</h4>
                        <span class="pid-tag">${escapeHtml(app.name)} &bull; PID: ${app.pid}</span>
                    </div>
                </div>
                <div class="card-actions">
                    <button class="btn-mute ${app.muted ? 'is-muted' : ''}" data-pid="${app.pid}" data-name="${app.name}" data-muted="${app.muted}">
                        <i class="fa-solid ${app.muted ? 'fa-volume-xmark' : 'fa-volume-high'}"></i>
                        <span>${app.muted ? 'Muted' : 'Sound'}</span>
                    </button>
                </div>
            </div>

            <!-- Segmented Channel Selector -->
            <div class="channel-selector-segmented">
                <button class="segment-btn btn-left ${isLeft ? 'active' : ''}" data-name="${app.name}" data-pan="-1.0">
                    <i class="fa-solid fa-ear-listen"></i> Kiri (L)
                </button>
                <button class="segment-btn btn-center ${isCenter ? 'active' : ''}" data-name="${app.name}" data-pan="0.0">
                    <i class="fa-solid fa-headphones"></i> Kedua (Both)
                </button>
                <button class="segment-btn btn-right ${isRight ? 'active' : ''}" data-name="${app.name}" data-pan="1.0">
                    Kanan (R) <i class="fa-solid fa-ear-listen"></i>
                </button>
            </div>

            <!-- Stereo Balance Panning Slider -->
            <div class="control-row">
                <div class="control-label">
                    <span><i class="fa-solid fa-sliders"></i> Stereo Balance</span>
                    <span class="value-badge">${formatPanText(app.pan)}</span>
                </div>
                <div class="slider-container">
                    <input type="range" class="pan-slider" min="-1.0" max="1.0" step="0.05" value="${app.pan}" data-name="${app.name}">
                </div>
            </div>

            <!-- Master Volume Slider -->
            <div class="control-row">
                <div class="control-label">
                    <span><i class="fa-solid fa-volume-low"></i> App Volume</span>
                    <span class="value-badge">${Math.round(app.volume * 100)}%</span>
                </div>
                <div class="slider-container">
                    <input type="range" class="vol-slider" min="0.0" max="1.0" step="0.02" value="${app.volume}" data-pid="${app.pid}" data-name="${app.name}">
                </div>
            </div>

            <!-- Audio Meter Indicator -->
            <div class="meter-row">
                <span>L</span>
                <div class="stereo-meter-bar">
                    <div class="meter-channel"><div class="meter-fill-l" style="width: ${Math.min(100, (app.peak_l || 0) * 100)}%"></div></div>
                    <div class="meter-channel"><div class="meter-fill-r" style="width: ${Math.min(100, (app.peak_r || 0) * 100)}%"></div></div>
                </div>
                <span>R</span>
            </div>
        </div>
    `;
}

function attachCardEventListeners() {
    // Segmented buttons (Quick Left / Both / Right)
    document.querySelectorAll(".segment-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            const procName = btn.getAttribute("data-name");
            const pan = parseFloat(btn.getAttribute("data-pan"));
            setPanAPI(procName, pan);
        });
    });

    // Panning slider
    document.querySelectorAll(".pan-slider").forEach(slider => {
        slider.addEventListener("mousedown", () => isDraggingSlider = true);
        slider.addEventListener("mouseup", () => isDraggingSlider = false);
        slider.addEventListener("input", (e) => {
            const procName = e.target.getAttribute("data-name");
            const pan = parseFloat(e.target.value);
            setPanAPI(procName, pan);
        });
    });

    // Volume slider
    document.querySelectorAll(".vol-slider").forEach(slider => {
        slider.addEventListener("mousedown", () => isDraggingSlider = true);
        slider.addEventListener("mouseup", () => isDraggingSlider = false);
        slider.addEventListener("input", (e) => {
            const pid = parseInt(e.target.getAttribute("data-pid"));
            const procName = e.target.getAttribute("data-name");
            const vol = parseFloat(e.target.value);
            setVolumeAPI(pid, procName, vol);
        });
    });

    // Mute button
    document.querySelectorAll(".btn-mute").forEach(btn => {
        btn.addEventListener("click", () => {
            const pid = parseInt(btn.getAttribute("data-pid"));
            const procName = btn.getAttribute("data-name");
            const currentMuted = btn.getAttribute("data-muted") === "true";
            setMuteAPI(pid, procName, !currentMuted);
        });
    });
}

// REST API calls
async function setPanAPI(procName, pan) {
    try {
        await fetch("/api/session/pan", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ proc_name: procName, pan: pan })
        });
    } catch (err) {
        console.error("Error setting pan:", err);
    }
}

async function setVolumeAPI(pid, procName, volume) {
    try {
        await fetch("/api/session/volume", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ pid: pid, proc_name: procName, volume: volume })
        });
    } catch (err) {
        console.error("Error setting volume:", err);
    }
}

async function setMuteAPI(pid, procName, muted) {
    try {
        await fetch("/api/session/mute", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ pid: pid, proc_name: procName, muted: muted })
        });
    } catch (err) {
        console.error("Error setting mute:", err);
    }
}

async function applyPreset(profile) {
    try {
        await fetch("/api/preset", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ profile: profile })
        });
        fetchSessionsHTTP();
    } catch (err) {
        console.error("Error applying preset:", err);
    }
}

// Helpers
function getAppIconClass(name) {
    const n = name.lower ? name.lower() : name.toLowerCase();
    if (n.includes("chrome") || n.includes("edge") || n.includes("firefox") || n.includes("browser")) return "fa-brands fa-chrome";
    if (n.includes("zoom")) return "fa-solid fa-video";
    if (n.includes("teams")) return "fa-solid fa-users";
    if (n.includes("discord")) return "fa-brands fa-discord";
    if (n.includes("spotify")) return "fa-brands fa-spotify";
    if (n.includes("vlc") || n.includes("media") || n.includes("player")) return "fa-solid fa-circle-play";
    return "fa-solid fa-window-maximize";
}

function formatPanText(pan) {
    if (pan <= -0.9) return "100% Kiri";
    if (pan >= 0.9) return "100% Kanan";
    if (Math.abs(pan) < 0.1) return "Balanced";
    if (pan < 0) return `${Math.round(Math.abs(pan) * 100)}% Left`;
    return `${Math.round(pan * 100)}% Right`;
}

function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;");
}
