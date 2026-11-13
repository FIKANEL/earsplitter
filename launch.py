import os
import sys
import time
import threading
import webbrowser
import uvicorn
import webview

def start_server():
    """Run uvicorn server for FastAPI backend."""
    sys.path.insert(0, os.path.dirname(__file__))
    uvicorn.run(
        "backend.server:app",
        host="127.0.0.1",
        port=8000,
        log_level="info",
        reload=False
    )

def main():
    print("==================================================")
    print("   EarSplitter Audio Studio - Windows Launcher    ")
    print("==================================================")
    print("Starting backend server at http://127.0.0.1:8000 ...")

    # Start FastAPI server thread
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    # Wait for server startup
    time.sleep(1.5)

    print("Launching Desktop Application GUI...")
    try:
        # Create PyWebView native window
        window = webview.create_window(
            title="EarSplitter Audio Studio - Windows Audio Splitter",
            url="http://127.0.0.1:8000",
            width=1280,
            height=820,
            min_size=(900, 600),
            resizable=True,
            text_select=False
        )
        webview.start()
    except Exception as e:
        print(f"pywebview GUI failed to start ({e}). Opening in default web browser...")
        webbrowser.open("http://127.0.0.1:8000")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nShutting down EarSplitter Audio Studio.")

if __name__ == "__main__":
    main()
