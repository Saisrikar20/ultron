"""Iron Man / Ultron Cockpit HUD-style localhost web interface."""

from __future__ import annotations

import json
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

HUD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ULTRON // COCKPIT HUD</title>
  <style>
    :root {
      --bg: #030712;
      --panel: rgba(6, 16, 32, 0.82);
      --cyan: #00e5ff;
      --cyan-dim: rgba(0, 229, 255, 0.25);
      --violet: #9d4edd;
      --red: #ff2a55;
      --text: #d8f3ff;
      --muted: #6c8ea8;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: "Segoe UI", "Consolas", monospace;
      background:
        radial-gradient(circle at 50% 45%, rgba(0, 229, 255, 0.1), transparent 60%),
        linear-gradient(rgba(0, 229, 255, 0.035) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0, 229, 255, 0.035) 1px, transparent 1px),
        var(--bg);
      background-size: 100% 100%, 28px 28px, 28px 28px, 100% 100%;
      color: var(--text);
      height: 100vh;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      padding: 14px 20px;
      gap: 12px;
      perspective: 1100px;
    }
    /* Top angled COMMS / INFO bars */
    .hud-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
    }
    .top-wing {
      flex: 1;
      border: 1px solid var(--cyan-dim);
      background: var(--panel);
      padding: 8px 16px;
      clip-path: polygon(0 0, 100% 0, 97% 100%, 3% 100%);
      display: flex;
      justify-content: space-between;
      font-size: 0.78rem;
      letter-spacing: 1.5px;
      color: var(--muted);
    }
    .top-wing b { color: var(--cyan); }
    .core-badge {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 6px 18px;
      border: 1px solid var(--cyan);
      background: rgba(0, 229, 255, 0.08);
      box-shadow: 0 0 18px rgba(0, 229, 255, 0.25);
    }
    .arc-ring {
      width: 28px;
      height: 28px;
      border-radius: 50%;
      border: 2.5px solid var(--cyan);
      border-top-color: var(--red);
      box-shadow: 0 0 12px var(--cyan);
      animation: spin 3.5s linear infinite;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    .core-badge h1 {
      font-size: 1rem;
      letter-spacing: 3px;
      color: var(--cyan);
      text-shadow: 0 0 8px rgba(0, 229, 255, 0.7);
    }

    /* Main 3-column cockpit layout */
    .cockpit {
      flex: 1;
      display: grid;
      grid-template-columns: 260px 1fr 260px;
      gap: 16px;
      min-height: 0;
    }
    .wing-left {
      transform: rotateY(10deg);
      transform-origin: left center;
    }
    .wing-right {
      transform: rotateY(-10deg);
      transform-origin: right center;
    }
    .panel {
      border: 1px solid var(--cyan-dim);
      background: var(--panel);
      padding: 12px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      box-shadow: inset 0 0 20px rgba(0, 229, 255, 0.07);
      position: relative;
    }
    .panel::before {
      content: "";
      position: absolute;
      inset: 0;
      border: 1px solid transparent;
      background: linear-gradient(135deg, var(--cyan), transparent 30%, transparent 70%, var(--violet)) border-box;
      -webkit-mask: linear-gradient(#fff 0 0) padding-box, linear-gradient(#fff 0 0);
      -webkit-mask-composite: xor;
      pointer-events: none;
      opacity: 0.45;
    }
    .panel-title {
      font-size: 0.74rem;
      letter-spacing: 2px;
      color: var(--cyan);
      border-bottom: 1px solid var(--cyan-dim);
      padding-bottom: 5px;
    }
    .quick-btn {
      background: rgba(0, 229, 255, 0.07);
      border: 1px solid var(--cyan-dim);
      color: var(--text);
      padding: 8px 10px;
      text-align: left;
      cursor: pointer;
      font-family: inherit;
      font-size: 0.8rem;
      letter-spacing: 0.8px;
      transition: 0.15s;
    }
    .quick-btn:hover {
      border-color: var(--cyan);
      background: rgba(0, 229, 255, 0.18);
      box-shadow: 0 0 12px rgba(0, 229, 255, 0.25);
    }

    /* Segmented telemetry bars */
    .bar-group { display: flex; flex-direction: column; gap: 6px; font-size: 0.75rem; color: var(--muted); }
    .seg-bar { display: grid; grid-template-columns: repeat(10, 1fr); gap: 3px; height: 8px; }
    .seg { background: rgba(0, 229, 255, 0.14); }
    .seg.on { background: var(--cyan); box-shadow: 0 0 6px var(--cyan); }
    .seg.warn { background: var(--violet); box-shadow: 0 0 6px var(--violet); }

    /* Center viewport with curved reticle brackets */
    .center-hud {
      display: flex;
      flex-direction: column;
      gap: 10px;
      min-height: 0;
      position: relative;
      padding: 12px 26px;
    }
    .reticle-left, .reticle-right {
      position: absolute;
      top: 12%;
      bottom: 24%;
      width: 24px;
      border: 2px solid var(--cyan);
      pointer-events: none;
      opacity: 0.55;
      filter: drop-shadow(0 0 8px var(--cyan));
    }
    .reticle-left {
      left: 0;
      border-right: none;
      border-radius: 40px 0 0 40px;
    }
    .reticle-right {
      right: 0;
      border-left: none;
      border-radius: 0 40px 40px 0;
    }
    .chat-box {
      flex: 1;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 10px;
      padding-right: 6px;
    }
    .msg {
      padding: 10px 14px;
      border-left: 3px solid var(--cyan);
      background: rgba(0, 229, 255, 0.06);
      white-space: pre-wrap;
      line-height: 1.45;
      font-size: 0.9rem;
    }
    .msg.user {
      border-left-color: var(--red);
      background: rgba(255, 42, 85, 0.08);
      align-self: flex-end;
      max-width: 82%;
    }
    .msg .sender {
      font-size: 0.7rem;
      letter-spacing: 1.5px;
      color: var(--cyan);
      margin-bottom: 3px;
    }
    .msg.user .sender { color: var(--red); }

    /* Bottom radar + input */
    .bottom-deck {
      display: flex;
      align-items: center;
      gap: 14px;
    }
    .radar {
      width: 68px;
      height: 68px;
      border-radius: 50%;
      border: 2px solid var(--cyan);
      background:
        radial-gradient(circle, rgba(0, 229, 255, 0.18) 0%, transparent 65%),
        repeating-radial-gradient(circle, transparent 0 10px, rgba(0, 229, 255, 0.22) 10px 11px);
      position: relative;
      flex-shrink: 0;
      box-shadow: 0 0 16px rgba(0, 229, 255, 0.25);
      overflow: hidden;
    }
    .radar::after {
      content: "";
      position: absolute;
      inset: 0;
      background: conic-gradient(from 0deg, rgba(0, 229, 255, 0.55), transparent 70deg);
      animation: spin 2.8s linear infinite;
      border-radius: 50%;
    }
    .input-row {
      flex: 1;
      display: flex;
      gap: 8px;
    }
    input[type="text"] {
      flex: 1;
      background: rgba(3, 7, 18, 0.92);
      border: 1px solid var(--cyan-dim);
      color: var(--text);
      padding: 12px 14px;
      font-family: inherit;
      font-size: 0.95rem;
      outline: none;
    }
    input[type="text"]:focus { border-color: var(--cyan); box-shadow: 0 0 10px rgba(0, 229, 255, 0.2); }
    .send-btn {
      background: var(--cyan);
      color: #030712;
      border: none;
      padding: 0 22px;
      font-weight: 700;
      letter-spacing: 1.5px;
      cursor: pointer;
    }
    .send-btn:disabled { opacity: 0.5; cursor: wait; }
  </style>
</head>
<body>
  <header class="hud-top">
    <div class="top-wing">
      <span>COMMS // <b>LOCALHOST</b></span>
      <span>THREAD: <b>__THREAD__</b></span>
    </div>
    <div class="core-badge">
      <div class="arc-ring"></div>
      <h1>ULTRON HUD</h1>
    </div>
    <div class="top-wing">
      <span>MODEL: <b>__MODEL__</b></span>
      <span>STATUS: <b id="status">ONLINE</b></span>
    </div>
  </header>

  <main class="cockpit">
    <aside class="panel wing-left">
      <div class="panel-title">QUICK DIRECTIVES</div>
      <button class="quick-btn" onclick="sendPrompt('List files in workspace')">LIST WORKSPACE</button>
      <button class="quick-btn" onclick="sendPrompt('What time is it?')">SYSTEM TIME</button>
      <button class="quick-btn" onclick="sendPrompt('Capture the screen and describe it with mirage')">SCAN SCREEN (MIRAGE)</button>
      <button class="quick-btn" onclick="sendPrompt('Read my clipboard')">READ CLIPBOARD</button>
      <button class="quick-btn" onclick="sendPrompt('Open notepad using ultron')">LAUNCH NOTEPAD</button>
    </aside>

    <section class="panel center-hud">
      <div class="reticle-left"></div>
      <div class="reticle-right"></div>
      <div class="panel-title">NEURAL LINK // TACTICAL CONSOLE</div>
      <div class="chat-box" id="chat">
        <div class="msg">
          <div class="sender">ULTRON</div>
          Cockpit HUD online. All local tools and Mirage vision armed.
        </div>
      </div>
      <div class="bottom-deck">
        <div class="radar" title="Scanner Active"></div>
        <form class="input-row" onsubmit="handleSend(event)">
          <input id="prompt" type="text" placeholder="Enter directive for Ultron..." autocomplete="off" />
          <button class="send-btn" id="send-btn" type="submit">EXECUTE</button>
        </form>
      </div>
    </section>

    <aside class="panel wing-right">
      <div class="panel-title">SYSTEM TELEMETRY</div>
      <div class="bar-group">
        <span>NEURAL CORE</span>
        <div class="seg-bar">
          <div class="seg on"></div><div class="seg on"></div><div class="seg on"></div><div class="seg on"></div>
          <div class="seg on"></div><div class="seg on"></div><div class="seg on"></div><div class="seg on"></div>
          <div class="seg"></div><div class="seg"></div>
        </div>
      </div>
      <div class="bar-group">
        <span>MIRAGE VISION</span>
        <div class="seg-bar">
          <div class="seg on"></div><div class="seg on"></div><div class="seg on"></div><div class="seg on"></div>
          <div class="seg on"></div><div class="seg on"></div><div class="seg warn"></div><div class="seg warn"></div>
          <div class="seg"></div><div class="seg"></div>
        </div>
      </div>
      <div class="bar-group">
        <span>TOOL BUS (13 ARMED)</span>
        <div class="seg-bar">
          <div class="seg on"></div><div class="seg on"></div><div class="seg on"></div><div class="seg on"></div>
          <div class="seg on"></div><div class="seg on"></div><div class="seg on"></div><div class="seg on"></div>
          <div class="seg on"></div><div class="seg on"></div>
        </div>
      </div>
    </aside>
  </main>

  <script>
    const chat = document.getElementById("chat");
    const promptInput = document.getElementById("prompt");
    const sendBtn = document.getElementById("send-btn");
    const statusEl = document.getElementById("status");

    function appendMsg(sender, text, isUser = false) {
      const div = document.createElement("div");
      div.className = "msg" + (isUser ? " user" : "");
      div.innerHTML = `<div class="sender">${sender}</div>`;
      div.appendChild(document.createTextNode(text));
      chat.appendChild(div);
      chat.scrollTop = chat.scrollHeight;
    }

    async function sendPrompt(text) {
      if (!text.trim()) return;
      appendMsg("OPERATOR", text, true);
      promptInput.value = "";
      sendBtn.disabled = true;
      statusEl.textContent = "PROCESSING";
      try {
        const res = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: text }),
        });
        const data = await res.json();
        appendMsg("ULTRON", data.reply || data.error || "(no response)");
      } catch (err) {
        appendMsg("SYSTEM", "Error: " + err.message);
      } finally {
        sendBtn.disabled = false;
        statusEl.textContent = "ONLINE";
        promptInput.focus();
      }
    }

    function handleSend(e) {
      e.preventDefault();
      sendPrompt(promptInput.value);
    }
  </script>
</body>
</html>
"""


def start_hud_server(
    agent: Any,
    run_once_fn: Any,
    model_name: str,
    thread_id: str = "default",
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
) -> None:
    """Start the localhost Iron Man / Ultron Cockpit HUD web server."""
    html_bytes = (
        HUD_HTML.replace("__MODEL__", model_name).replace("__THREAD__", thread_id).encode("utf-8")
    )

    class HudHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return
            self.send_error(404)

        def do_POST(self) -> None:
            if self.path != "/api/chat":
                self.send_error(404)
                return
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
                reply = run_once_fn(agent, payload.get("prompt", ""), thread_id=thread_id)
                body = json.dumps({"reply": reply}).encode("utf-8")
                self.send_response(200)
            except Exception as exc:
                body = json.dumps({"error": str(exc)}).encode("utf-8")
                self.send_response(500)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            return

    server = ThreadingHTTPServer((host, port), HudHandler)
    url = f"http://{host}:{port}"
    print(f"Ultron Cockpit HUD online at {url}")
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Ultron HUD.")
    finally:
        server.server_close()
