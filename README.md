# EarSplitter Audio Studio

Aplikasi desktop Windows untuk mengatur audio per aplikasi: volume, mute, dan panning kiri/kanan untuk tiap program yang sedang memutar suara, lengkap dengan meter level real-time.

Backend FastAPI + Windows Audio Session API (pycaw), frontend web yang dibungkus jendela native lewat pywebview.

## Menjalankan

```
pip install -r requirements.txt
python launch.py
```

Atau klik dua kali `EarSplitter.bat`. Aplikasi berjalan di `http://127.0.0.1:8000`.

## API

| Endpoint | Fungsi |
|---|---|
| `GET /api/sessions` | Daftar sesi audio aktif |
| `POST /api/session/volume` | Atur volume |
| `POST /api/session/mute` | Mute/unmute |
| `POST /api/session/pan` | Atur panning |
| `POST /api/preset` | Simpan preset |
| `WS /ws/audio-stream` | Stream level audio |

Hanya untuk Windows.

## Lisensi

MIT, lihat [LICENSE](LICENSE).
