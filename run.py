import subprocess
import threading
import http.server
import socketserver
import os
import webbrowser
import time

HTML_PORT = 5500
API_PORT  = 8000

# ── Serve the HTML file ──────────────────────────────────────────────────────
class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # silence request logs

def serve_html():
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    with socketserver.TCPServer(("", HTML_PORT), Handler) as httpd:
        print(f"  Website  → http://localhost:{HTML_PORT}/index.html")
        httpd.serve_forever()

# ── Start FastAPI ────────────────────────────────────────────────────────────
def serve_api():
    subprocess.run(
        ["uvicorn", "main:app", "--reload", "--port", str(API_PORT)],
        cwd=os.path.dirname(os.path.abspath(__file__))
    )

# ── Main ─────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("\n╔══════════════════════════════════════╗")
    print("║   ERA — Enterprise Risk Analyzer     ║")
    print("╚══════════════════════════════════════╝\n")
    print(f"  API      → http://localhost:{API_PORT}")
    print(f"  Website  → http://localhost:{HTML_PORT}/index.html")
    print("\n  Press CTRL+C to stop\n")

    # Start HTML server in background thread
    t = threading.Thread(target=serve_html, daemon=True)
    t.start()

    # Open browser after short delay
    def open_browser():
        time.sleep(2)
        webbrowser.open(f"http://localhost:{HTML_PORT}/index.html")

    threading.Thread(target=open_browser, daemon=True).start()

    # Start FastAPI (blocking, in main thread)
    serve_api()
