"""Jarvis-inspired Ultron OS localhost HUD web interface."""

from __future__ import annotations

from datetime import datetime
import ctypes
import json
import re
import shutil
import threading
import time
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from mirage_wrapper import MirageWrapper, _post_wsl_mirage, ensure_wsl_mirage_server, get_mirage_status, mirage_describe_image
from rag import RAG_TOOLS, get_rag_stats, index_directory
from web_navigator import WEB_NAV_TOOLS
from tools import (
    FILE_TOOLS,
    WORKSPACE_DIR,
    _resolve_safe_path,
    capture_screen,
    list_installed_apps,
    mirage_click_target,
    press_hotkey,
    scroll_screen,
    ultron,
)
from voice import (
    DEFAULT_NEURAL_VOICE,
    dictate_to_active_window,
    get_active_input_name,
    record_wav_winmm,
    start_global_hotkeys,
    synthesize_speech_mp3,
    transcribe_wav_bytes_wsl,
)
from voicestudio_bridge import (
    VOICESTUDIO_TOOLS,
    ensure_voicestudio_server,
    list_voicestudio_voices,
    synthesize_voicestudio_mp3,
)
from controller_watcher import get_connected_controllers, start_controller_watcher

HUD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ULTRON OS // JARVIS HUD</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Chakra+Petch:wght@500;600&family=JetBrains+Mono:wght@400;500&family=Saira+Semi+Condensed:wght@300;400;500&display=swap" rel="stylesheet" />
  <style>
    :root {
      --void: #05080C;
      --glass: rgba(10, 18, 25, 0.72);
      --grid: #0F1E28;
      --line: rgba(42, 111, 130, 0.36);
      --text: #CDEBF2;
      --muted: #6A8A95;
      --signal: #3FD8F0;
      --signal-hi: #A8F2FF;
      --signal-dim: #2A6F82;
      --second: #5FA8B8;
      --warn: #FFB547;
      --alert: #FF4D3D;
      --chakra: 'Chakra Petch', 'Segoe UI', sans-serif;
      --mono: 'JetBrains Mono', 'Consolas', monospace;
      --saira: 'Saira Semi Condensed', 'Segoe UI', system-ui, sans-serif;
      --arrive: cubic-bezier(.2, .8, .2, 1);
      --snap: cubic-bezier(.3, 1.6, .5, 1);
    }
    [data-theme="blue"] {
      --signal: #2E9BFF;
      --signal-hi: #9DD2FF;
      --signal-dim: #1F5B94;
      --second: #5E9CE0;
    }
    [data-theme="ember"] {
      --signal: #F0A060;
      --signal-hi: #FFD4AE;
      --signal-dim: #8A542A;
      --second: #C98A55;
      --line: #3C281A;
      --grid: #1F150E;
    }
    [data-theme="ice"] {
      --signal: #D9E4EC;
      --signal-hi: #FFFFFF;
      --signal-dim: #6C7B87;
      --second: #9EB0BE;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background:
        radial-gradient(circle at 50% 42%, color-mix(in srgb, var(--signal) 9%, transparent), transparent 440px),
        linear-gradient(var(--grid) 1px, transparent 1px),
        linear-gradient(90deg, var(--grid) 1px, transparent 1px),
        var(--void);
      background-size: 100% 100%, 56px 56px, 56px 56px, 100% 100%;
      color: var(--text);
      font-family: var(--saira);
      height: 100vh;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      position: relative;
    }
    .tabnum { font-variant-numeric: tabular-nums; }

    /* Viewport corner brackets */
    .fc-l, .fc-r {
      position: fixed;
      bottom: 10px;
      width: 20px;
      height: 20px;
      border-bottom: 1.5px solid var(--signal);
      pointer-events: none;
      opacity: 0.75;
      z-index: 20;
    }
    .fc-l { left: 12px; border-left: 1.5px solid var(--signal); }
    .fc-r { right: 12px; border-right: 1.5px solid var(--signal); }

    /* Topbar */
    .topbar {
      height: 58px;
      padding: 0 28px;
      border-bottom: 1px solid var(--line);
      background: color-mix(in srgb, var(--void) 85%, transparent);
      backdrop-filter: blur(8px);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-shrink: 0;
      z-index: 10;
    }
    .top-left { display: flex; align-items: center; gap: 28px; }
    .brand { display: flex; flex-direction: column; gap: 1px; }
    .brand b {
      font: 600 13px/1 var(--chakra);
      letter-spacing: 0.2em;
      color: var(--text);
      text-transform: uppercase;
    }
    .brand span {
      font: 400 10px/1.2 var(--mono);
      color: var(--muted);
    }
    .nav { display: flex; align-items: center; gap: 6px; height: 58px; }
    .nv {
      height: 100%;
      display: flex;
      align-items: center;
      gap: 7px;
      padding: 0 12px;
      background: none;
      border: none;
      border-bottom: 2px solid transparent;
      color: var(--muted);
      font: 600 11px/1 var(--chakra);
      letter-spacing: 0.14em;
      text-transform: uppercase;
      cursor: pointer;
      transition: color 0.15s, border-color 0.15s;
    }
    .nv:hover { color: var(--text); }
    .nv.active {
      color: var(--signal-hi);
      border-bottom-color: var(--signal);
    }
    .nv .badge {
      padding: 2px 6px;
      background: color-mix(in srgb, var(--signal) 16%, transparent);
      border: 1px solid var(--signal-dim);
      color: var(--signal);
      font: 500 9.5px/1 var(--mono);
    }

    .top-right { display: flex; align-items: center; gap: 20px; }
    .pal-wrap { display: flex; align-items: center; gap: 6px; }
    .pal-l {
      font: 500 9.5px/1 var(--mono);
      letter-spacing: 0.12em;
      color: var(--muted);
      margin-right: 4px;
    }
    .pc {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 4px 8px;
      background: var(--glass);
      border: 1px solid var(--line);
      color: var(--muted);
      font: 500 9.5px/1 var(--mono);
      letter-spacing: 0.08em;
      cursor: pointer;
      clip-path: polygon(0 0, calc(100% - 6px) 0, 100% 6px, 100% 100%, 6px 100%, 0 calc(100% - 6px));
    }
    .pc .dot { width: 6px; height: 6px; border-radius: 50%; }
    .pc.active {
      border-color: var(--signal);
      color: var(--signal-hi);
      background: color-mix(in srgb, var(--signal) 12%, var(--glass));
    }
    select.pc option {
      background: var(--glass);
      color: var(--text);
    }
    .clock { text-align: right; }
    .clock b {
      display: block;
      font: 500 14px/1.1 var(--mono);
      color: var(--text);
      letter-spacing: 0.04em;
    }
    .clock span {
      font: 400 9.5px/1 var(--mono);
      color: var(--muted);
      letter-spacing: 0.08em;
      text-transform: uppercase;
    }

    /* Main 3-column grid */
    .stage {
      flex: 1;
      min-height: 0;
      display: grid;
      grid-template-columns: 330px 1fr 330px;
      gap: 16px;
      padding: 14px 28px 26px;
    }
    .col {
      display: flex;
      flex-direction: column;
      gap: 14px;
      min-height: 0;
    }
    .col.side { overflow-y: auto; padding-right: 2px; }
    .col.side::-webkit-scrollbar, .chat-box::-webkit-scrollbar, .list-scroll::-webkit-scrollbar { width: 4px; }
    .col.side::-webkit-scrollbar-thumb, .chat-box::-webkit-scrollbar-thumb, .list-scroll::-webkit-scrollbar-thumb {
      background: var(--line);
    }

    /* Chamfered Glass Panel with ReactBits Border Glow & Dribbble Specular Rim */
    .pn {
      position: relative;
      background:
        radial-gradient(320px circle at var(--mx, 50%) var(--my, 50%), color-mix(in srgb, var(--signal) 10%, transparent), transparent 70%),
        var(--glass);
      backdrop-filter: blur(14px) saturate(135%);
      -webkit-backdrop-filter: blur(14px) saturate(135%);
      border: 1px solid var(--line);
      padding: 13px 15px;
      display: flex;
      flex-direction: column;
      gap: 10px;
      clip-path: polygon(0 0, calc(100% - 14px) 0, 100% 14px, 100% 100%, 14px 100%, 0 calc(100% - 14px));
      box-shadow:
        inset 0 1px 0 rgba(255, 255, 255, 0.06),
        0 8px 30px rgba(0, 0, 0, 0.35);
      transition: border-color 0.2s var(--arrive), transform 0.2s var(--arrive), box-shadow 0.2s var(--arrive);
    }
    .pn:hover {
      border-color: color-mix(in srgb, var(--signal) 55%, transparent);
      box-shadow:
        inset 0 1px 0 rgba(255, 255, 255, 0.1),
        0 10px 36px rgba(0, 0, 0, 0.45),
        0 0 18px color-mix(in srgb, var(--signal) 10%, transparent);
    }
    /* Interactive Particle Canvas & Scanner Sweep */
    #bg-particles {
      position: fixed;
      inset: 0;
      width: 100%;
      height: 100%;
      pointer-events: none;
      z-index: 0;
      opacity: 0.55;
    }
    .topbar, .stage, .foot { position: relative; z-index: 2; }
    .scan-beam {
      position: fixed;
      left: 0;
      right: 0;
      height: 1px;
      background: linear-gradient(90deg, transparent, var(--signal), transparent);
      opacity: 0.22;
      pointer-events: none;
      z-index: 1;
      animation: beam-scan 9s linear infinite;
    }
    @keyframes beam-scan {
      0% { top: 58px; opacity: 0; }
      10% { opacity: 0.25; }
      90% { opacity: 0.25; }
      100% { top: 100vh; opacity: 0; }
    }
    /* Live Audio Spectrum Bars */
    .viz-bars {
      display: flex;
      align-items: center;
      gap: 2px;
      height: 22px;
      padding: 0 4px;
    }
    .viz-bars i {
      display: block;
      width: 2.5px;
      height: 4px;
      background: var(--signal-dim);
      border-radius: 2px;
      transition: height 0.08s ease, background 0.15s ease;
    }
    .viz-bars.live i { background: var(--signal-hi); box-shadow: 0 0 6px var(--signal); }
    .pn-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      border-bottom: 1px solid var(--grid);
      padding-bottom: 7px;
    }
    .pn-title {
      font: 600 11px/1 var(--chakra);
      letter-spacing: 0.14em;
      color: var(--text);
      text-transform: uppercase;
    }
    .chip {
      padding: 3px 7px;
      border: 1px solid var(--line);
      font: 500 9.5px/1 var(--mono);
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--signal);
      background: color-mix(in srgb, var(--signal) 8%, transparent);
    }
    .chip.warn {
      color: var(--warn);
      border-color: color-mix(in srgb, var(--warn) 45%, transparent);
      background: color-mix(in srgb, var(--warn) 10%, transparent);
    }
    .chip.btn-chip { cursor: pointer; }
    .chip.btn-chip:hover { border-color: var(--signal); color: var(--signal-hi); }

    /* Segmented Meters */
    .meter-row { display: flex; flex-direction: column; gap: 5px; }
    .meter-top {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      font: 500 10px/1 var(--mono);
      letter-spacing: 0.08em;
    }
    .meter-top .lbl { color: var(--text); }
    .meter-top .val { color: var(--signal); }
    .meter-top .val.warn { color: var(--warn); }
    .meter {
      display: grid;
      grid-template-columns: repeat(16, 1fr);
      gap: 2px;
      height: 7px;
    }
    .meter span { background: var(--grid); }
    .meter span.on { background: var(--signal); box-shadow: 0 0 6px color-mix(in srgb, var(--signal) 55%, transparent); }
    .meter span.warn { background: var(--warn); box-shadow: 0 0 6px color-mix(in srgb, var(--warn) 55%, transparent); }

    /* Quick Directive / Schedule Rows */
    .dir-list { display: flex; flex-direction: column; gap: 4px; }
    .dir-row {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding: 7px 9px;
      background: color-mix(in srgb, var(--void) 55%, transparent);
      border: 1px solid transparent;
      border-left: 2px solid var(--line);
      color: var(--text);
      font: 400 13px/1.2 var(--saira);
      cursor: pointer;
      text-align: left;
      transition: 0.15s var(--arrive);
    }
    .dir-row:hover {
      border-color: var(--signal-dim);
      border-left-color: var(--signal);
      background: color-mix(in srgb, var(--signal) 9%, var(--glass));
    }
    .dir-row span.tag {
      font: 500 9.5px/1 var(--mono);
      color: var(--second);
      letter-spacing: 0.08em;
    }

    /* ECG Pulse */
    .pulse-head { display: flex; align-items: center; gap: 12px; }
    .n30 { font: 500 28px/1 var(--mono); color: var(--text); }
    .ecg-wrap { flex: 1; height: 34px; overflow: hidden; }
    .ecg-svg { width: 200%; height: 100%; animation: ecg-scroll 1.8s linear infinite; }
    @keyframes ecg-scroll { from { transform: translateX(0); } to { transform: translateX(-50%); } }

    /* Center Hero + Reactor + Console */
    .center-col {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 10px;
      min-height: 0;
    }
    .greet { text-align: center; flex-shrink: 0; }
    .greet b {
      display: block;
      font: 500 30px/1.1 var(--chakra);
      letter-spacing: -0.01em;
      color: var(--text);
    }
    .greet b em { font-style: normal; color: var(--signal); }
    .greet p {
      margin-top: 4px;
      font: 300 14px/1.3 var(--saira);
      color: var(--muted);
    }
    .greet p strong { color: var(--warn); font-weight: 500; }

    /* Jarvis Reactor Core */
    .reactor-wrap {
      position: relative;
      width: 248px;
      height: 248px;
      flex-shrink: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      user-select: none;
    }
    body.mode-console .reactor-wrap { display: none; }
    svg.core {
      width: 100%;
      height: 100%;
      overflow: visible;
      filter: drop-shadow(0 0 8px color-mix(in srgb, var(--signal) 35%, transparent));
    }
    .spin-cw-slow { transform-origin: 200px 200px; animation: spin-cw 90s linear infinite; }
    .spin-cw-med { transform-origin: 200px 200px; animation: spin-cw 48s linear infinite; }
    .spin-ccw-fast { transform-origin: 200px 200px; animation: spin-ccw 30s linear infinite; }
    .spin-ccw-slow { transform-origin: 200px 200px; animation: spin-ccw 120s linear infinite; }
    @keyframes spin-cw { to { transform: rotate(360deg); } }
    @keyframes spin-ccw { to { transform: rotate(-360deg); } }

    .core-readout {
      position: absolute;
      text-align: center;
      pointer-events: none;
    }
    .core-readout .lbl {
      font: 500 9px/1 var(--mono);
      letter-spacing: 0.14em;
      color: var(--muted);
      text-transform: uppercase;
    }
    .core-readout .val {
      font: 500 32px/1.05 var(--mono);
      color: var(--signal-hi);
      margin: 4px 0 3px;
    }
    .core-readout .sub {
      font: 500 8.5px/1 var(--mono);
      letter-spacing: 0.12em;
      color: var(--second);
      text-transform: uppercase;
    }

    /* Tactical Console Card */
    .console-pn {
      width: 100%;
      flex: 1;
      min-height: 0;
    }
    .chat-box {
      flex: 1;
      min-height: 0;
      overflow-y: auto;
      display: flex;
      flex-direction: column;
      gap: 8px;
      padding-right: 4px;
    }
    .msg {
      padding: 9px 12px;
      background: color-mix(in srgb, var(--void) 70%, transparent);
      border-left: 2px solid var(--signal);
      font: 400 14px/1.4 var(--saira);
      white-space: pre-wrap;
      word-break: break-word;
    }
    .msg.user {
      border-left-color: var(--warn);
      background: color-mix(in srgb, var(--warn) 6%, var(--void));
      align-self: flex-end;
      max-width: 84%;
    }
    .msg .sender {
      font: 500 9.5px/1 var(--mono);
      letter-spacing: 0.12em;
      color: var(--signal);
      margin-bottom: 4px;
    }
    .msg.user .sender { color: var(--warn); }

    .cmd-bar {
      display: flex;
      gap: 6px;
      padding-top: 6px;
      border-top: 1px solid var(--grid);
      flex-shrink: 0;
    }
    .cmd-input {
      flex: 1;
      background: var(--void);
      border: 1px solid var(--line);
      color: var(--text);
      padding: 9px 12px;
      font: 400 14px/1.2 var(--saira);
      outline: none;
    }
    .cmd-input:focus { border-color: var(--signal); }

    .btn {
      padding: 0 13px;
      height: 38px;
      border: 1px solid var(--line);
      background: var(--grid);
      color: var(--text);
      font: 600 10.5px/1 var(--chakra);
      letter-spacing: 0.12em;
      text-transform: uppercase;
      cursor: pointer;
      clip-path: polygon(0 0, calc(100% - 6px) 0, 100% 6px, 100% 100%, 6px 100%, 0 calc(100% - 6px));
      transition: 0.15s;
    }
    .btn:hover { border-color: var(--signal); color: var(--signal-hi); }
    .btn.go {
      background: var(--signal);
      border-color: var(--signal);
      color: var(--void);
    }
    .btn.go:hover { background: var(--signal-hi); }
    .btn.go:disabled { opacity: 0.5; cursor: wait; }
    .btn.active { border-color: var(--warn); color: var(--warn); }

    /* Right Wing: Vision Feed, App Launcher, Files, Activity */
    .vision-box {
      border: 1px solid var(--line);
      background: var(--void);
      height: 126px;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }
    .vision-box img { width: 100%; height: 100%; object-fit: cover; display: block; }
    .empty-note { font: 400 10px/1.3 var(--mono); color: var(--muted); text-align: center; padding: 8px; }

    .app-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
    .app-btn {
      padding: 7px 8px;
      background: color-mix(in srgb, var(--void) 65%, transparent);
      border: 1px solid var(--line);
      color: var(--text);
      font: 500 10px/1 var(--mono);
      letter-spacing: 0.08em;
      cursor: pointer;
      clip-path: polygon(0 0, calc(100% - 5px) 0, 100% 5px, 100% 100%, 5px 100%, 0 calc(100% - 5px));
    }
    .app-btn:hover { border-color: var(--signal); color: var(--signal-hi); }

    .list-scroll { max-height: 112px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px; }
    .file-row {
      display: flex;
      justify-content: space-between;
      padding: 4px 7px;
      background: color-mix(in srgb, var(--void) 55%, transparent);
      border-left: 2px solid var(--signal-dim);
      font: 400 10.5px/1.2 var(--mono);
      cursor: pointer;
    }
    .file-row:hover { border-left-color: var(--signal); color: var(--signal-hi); }

    .act-row {
      display: flex;
      gap: 8px;
      font: 400 10px/1.35 var(--mono);
      padding: 3px 0;
      border-bottom: 1px solid color-mix(in srgb, var(--grid) 70%, transparent);
    }
    .act-row .ts { color: var(--muted); flex-shrink: 0; }
    .act-row .src { color: var(--signal); flex-shrink: 0; }
    .act-row .txt { color: var(--text); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

    /* Footer */
    .foot {
      position: fixed;
      bottom: 8px;
      left: 38px;
      right: 38px;
      display: flex;
      justify-content: space-between;
      font: 400 9px/1 var(--mono);
      letter-spacing: 0.1em;
      color: var(--muted);
      text-transform: uppercase;
      pointer-events: none;
    }

    /* Screen Lens Modal */
    .lens-stage {
      position: relative;
      background: #020408;
      border: 1px solid var(--line);
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      user-select: none;
    }
    .lens-canvas-wrap {
      position: relative;
      display: inline-block;
      max-width: 100%;
      max-height: 70vh;
    }
    .lens-canvas-wrap img {
      display: block;
      max-width: 100%;
      max-height: 70vh;
      pointer-events: none;
    }
    .lens-box {
      position: absolute;
      border: 1.5px solid var(--signal);
      background: color-mix(in srgb, var(--signal) 8%, transparent);
      cursor: pointer;
      transition: 0.12s;
    }
    .lens-box.ocr {
      border-color: var(--warn);
      background: color-mix(in srgb, var(--warn) 8%, transparent);
    }
    .lens-box:hover, .lens-box.sel {
      border-width: 2px;
      background: color-mix(in srgb, var(--signal) 22%, transparent);
      box-shadow: 0 0 12px color-mix(in srgb, var(--signal) 60%, transparent);
      z-index: 4;
    }
    .lens-box.ocr:hover, .lens-box.ocr.sel {
      background: color-mix(in srgb, var(--warn) 22%, transparent);
      box-shadow: 0 0 12px color-mix(in srgb, var(--warn) 60%, transparent);
    }
    .lens-tag {
      position: absolute;
      top: -16px;
      left: 0;
      padding: 1px 5px;
      font: 500 9px/1.2 var(--mono);
      background: var(--void);
      color: var(--signal-hi);
      border: 1px solid var(--signal-dim);
      white-space: nowrap;
      pointer-events: none;
      display: none;
    }
    .lens-box:hover .lens-tag, .lens-box.sel .lens-tag { display: block; }
    .lens-crop-rect {
      position: absolute;
      border: 2px dashed var(--signal-hi);
      background: color-mix(in srgb, var(--signal) 16%, transparent);
      pointer-events: none;
      display: none;
      z-index: 6;
    }

    @media (max-width: 1100px) {
      body { height: auto; overflow: auto; }
      .topbar { height: auto; flex-wrap: wrap; padding: 10px 16px; }
      .nav { height: auto; flex-wrap: wrap; }
      .stage { grid-template-columns: 1fr; padding: 12px 16px 32px; }
      .reactor-wrap { width: 210px; height: 210px; }
    }
  </style>
</head>
<body>
  <canvas id="bg-particles"></canvas>
  <div class="scan-beam"></div>
  <div class="fc-l"></div>
  <div class="fc-r"></div>

  <header class="topbar">
    <div class="top-left">
      <div class="brand">
        <b>ULTRON OS</b>
      </div>
      <nav class="nav">
        <button class="nv active" onclick="setView('overview', this)">OVERVIEW</button>
        <button class="nv" onclick="setView('console', this)">CONSOLE</button>
        <button class="nv" onclick="openScreenLens()">SCREEN LENS <span class="badge" id="nav-mirage">:8766</span></button>
        <button class="nv" onclick="openSuiteApp('handy', 8769)">HANDY</button>
        <button class="nv" onclick="openSuiteApp('voicestudio', 3900)">VOICESTUDIO</button>
      </nav>
    </div>

    <div class="top-right">
      <div class="pal-wrap">
        <select class="pc" id="model-select" onchange="switchModel(this.value)" title="Ollama Model" style="outline:none;">
          <option value="__MODEL__">__MODEL__</option>
        </select>
        <select class="pc" id="voice-select" title="Voice" style="outline:none;">
          <option value="en-GB-RyanNeural">JARVIS (UK)</option>
          <option value="en-US-AndrewMultilingualNeural">ANDREW (US)</option>
          <option value="en-US-AriaNeural">ARIA (US)</option>
        </select>
        <button class="pc active" data-t="cyan" onclick="setTheme('cyan', this)" title="Cyan"><span class="dot" style="background:#3FD8F0"></span></button>
        <button class="pc" data-t="blue" onclick="setTheme('blue', this)" title="Blue"><span class="dot" style="background:#2E9BFF"></span></button>
        <button class="pc" data-t="ember" onclick="setTheme('ember', this)" title="Ember"><span class="dot" style="background:#F0A060"></span></button>
        <button class="pc" data-t="ice" onclick="setTheme('ice', this)" title="Ice"><span class="dot" style="background:#D9E4EC"></span></button>
      </div>
      <div class="clock tabnum">
        <b id="live-clock">--:--:--</b>
        <span id="live-date">LOCAL</span>
      </div>
    </div>
  </header>

  <main class="stage">
    <!-- Left Column -->
    <section class="col side">
      <div class="pn">
        <div class="pn-head">
          <span class="pn-title">SYSTEM TELEMETRY</span>
          <span class="chip" id="tel-status">OK</span>
        </div>
        <div class="pulse-head">
          <span class="n30 tabnum" id="tools-count">31</span>
          <div class="ecg-wrap">
            <svg class="ecg-svg" viewBox="0 0 400 40" preserveAspectRatio="none">
              <path d="M0,22 L40,22 L50,22 L56,8 L63,34 L70,15 L76,22 L140,22 L150,22 L156,8 L163,34 L170,15 L176,22 L240,22 L250,22 L256,8 L263,34 L270,15 L276,22 L340,22 L350,22 L356,8 L363,34 L370,15 L376,22 L400,22" fill="none" stroke="var(--signal)" stroke-width="1.5" />
            </svg>
          </div>
          <span class="chip" id="pulse-badge">0 CALLS</span>
        </div>
        <div class="meter-row">
          <div class="meter-top"><span class="lbl">CPU</span><span class="val tabnum" id="tel-cpu">--%</span></div>
          <div class="meter" id="cpu-meter"><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
        </div>
        <div class="meter-row">
          <div class="meter-top"><span class="lbl">RAM</span><span class="val tabnum" id="tel-ram">-- / -- GB</span></div>
          <div class="meter" id="ram-meter"><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
        </div>
        <div class="meter-row">
          <div class="meter-top"><span class="lbl">DISK FREE</span><span class="val tabnum" id="tel-disk">-- GB</span></div>
          <div class="meter" id="disk-meter"><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span><span></span></div>
        </div>
      </div>

      <div class="pn">
        <div class="pn-head">
          <span class="pn-title">QUICK ACTIONS</span>
          <span class="chip">READY</span>
        </div>
        <div class="dir-list">
          <button class="dir-row" onclick="openScreenLens()"><span>Scan screen (Lens)</span><span class="tag">LENS</span></button>
          <button class="dir-row" onclick="sendPrompt('Read my clipboard and summarize or explain it')"><span>Analyze clipboard</span><span class="tag">CLIP</span></button>
          <button class="dir-row" onclick="sendPrompt('Check running heavy processes and free RAM/disk space using run_command')"><span>Processes & RAM</span><span class="tag">SYS</span></button>
          <button class="dir-row" onclick="sendPrompt('Search the web for latest AI and tech headlines')"><span>Today's tech news</span><span class="tag">WEB</span></button>
          <button class="dir-row" onclick="sendPrompt('Open https://news.ycombinator.com using web_open and summarize the top 3 stories')"><span>Browse Hacker News</span><span class="tag">NAV</span></button>
        </div>
      </div>
    </section>

    <!-- Center Column -->
    <section class="center-col">
      <div class="greet">
        <b id="greeting">Good day, <em>sir.</em></b>
      </div>

      <div class="reactor-wrap" onclick="refreshStatus(); logActivity('CORE', 'Reactor telemetry pinged')" title="Click to ping telemetry">
        <svg class="core" viewBox="0 0 400 400">
          <defs>
            <radialGradient id="u0g" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stop-color="var(--void)" stop-opacity="0.96" />
              <stop offset="72%" stop-color="var(--signal)" stop-opacity="0.14" />
              <stop offset="100%" stop-color="var(--signal-hi)" stop-opacity="0.35" />
            </radialGradient>
            <path id="u0p" d="M 200,200 m -186,0 a 186,186 0 1,1 372,0 a 186,186 0 1,1 -372,0" />
          </defs>
          <circle cx="200" cy="200" r="186" fill="none" stroke="var(--line)" stroke-width="1" />
          <g class="spin-ccw-slow">
            <text fill="var(--muted)" font-family="var(--mono)" font-size="7.5" letter-spacing="2">
              <textPath href="#u0p">ULTRON CORE // WSL2 MIRAGE :8766 // OLLAMA // SQLITE MEMORY // 15 TOOLS ARMED //</textPath>
            </text>
          </g>
          <circle cx="200" cy="200" r="170" fill="none" stroke="var(--signal-dim)" stroke-width="7" stroke-dasharray="1.5 7.5" class="spin-cw-slow" />
          <circle cx="200" cy="200" r="146" fill="none" stroke="var(--signal-dim)" stroke-width="20" stroke-dasharray="14 6" class="spin-ccw-fast" opacity="0.5" />
          <circle cx="200" cy="200" r="146" fill="none" stroke="var(--signal-hi)" stroke-width="20" stroke-dasharray="16 84" class="spin-cw-med" opacity="0.85" />
          <circle cx="200" cy="200" r="120" fill="none" stroke="var(--signal)" stroke-width="2" stroke-dasharray="34 22" class="spin-ccw-fast" />
          <circle cx="200" cy="200" r="106" fill="none" stroke="var(--line)" stroke-width="1" />
          <circle cx="200" cy="200" r="95" fill="none" stroke="var(--signal)" stroke-width="5" stroke-dasharray="5 3" class="spin-cw-med" />
          <circle cx="200" cy="200" r="78" fill="url(#u0g)" stroke="var(--signal-hi)" stroke-width="1.5" />
          <circle cx="200" cy="200" r="64" fill="none" stroke="var(--signal-dim)" stroke-width="1.2" stroke-dasharray="2 4" class="spin-ccw-slow" />
        </svg>
        <div class="core-readout">
          <div class="lbl">SYSTEM LOAD</div>
          <div class="val tabnum" id="core-val">15/15</div>
          <div class="sub" id="core-sub">MIRAGE READY</div>
        </div>
      </div>

      <div class="pn console-pn">
        <div class="pn-head">
          <span class="pn-title">TACTICAL CONSOLE // NEURAL LINK</span>
          <button class="chip btn-chip" onclick="resetThread()">NEW THREAD</button>
        </div>
        <div class="chat-box" id="chat">
          <div class="msg"><div class="sender">ULTRON</div>All systems online, sir. Local Ollama agent and WSL2 Mirage vision bridge are ready.</div>
        </div>
        <form class="cmd-bar" onsubmit="handleSend(event)">
          <div class="viz-bars" id="viz-bars" title="Voice / Audio Level">
            <i></i><i></i><i></i><i></i><i></i><i></i><i></i>
          </div>
          <input class="cmd-input" id="prompt" type="text" placeholder="Enter directive for Ultron..." autocomplete="off" />
          <button class="btn" id="wake-btn" type="button" onclick="toggleWake()" title="Require 'Ultron' wake word">WAKE: OFF</button>
          <button class="btn" id="mic-btn" type="button" onclick="toggleMic()" title="Hands-free continuous Windows mic">MIC: AUTO</button>
          <button class="btn" id="ptt-btn" type="button" onclick="listenOnceNow()" title="Listen once for 3.2s (Global: Ctrl+Alt+Space)">SPEAK</button>
          <button class="btn" id="dictate-btn" type="button" onclick="dictateOnceNow()" title="Handy-style Dictate & Paste anywhere (Global: Ctrl+Alt+D)">DICTATE</button>
          <button class="btn active" id="tts-btn" type="button" onclick="toggleTTS()" title="Voice output">TTS:ON</button>
          <button class="btn go" id="send-btn" type="submit">EXECUTE</button>
        </form>
      </div>
    </section>

    <!-- Right Column -->
    <section class="col side">
      <div class="pn">
        <div class="pn-head">
          <span class="pn-title">SCREEN LENS</span>
          <button class="chip btn-chip" onclick="openScreenLens()">OPEN</button>
        </div>
        <div class="vision-box" id="vision-frame" onclick="openScreenLens()" style="cursor:pointer;" title="Click to open Screen Lens">
          <div class="empty-note">Click OPEN to scan screen.</div>
        </div>
      </div>

      <div class="pn">
        <div class="pn-head">
          <span class="pn-title">APPS & NAVIGATOR</span>
          <span class="chip" id="apps-count">APPS</span>
        </div>
        <div style="display:flex;gap:5px;">
          <input class="cmd-input" id="custom-app" list="apps-datalist" type="text" placeholder="Open app (e.g. Spotify, Chrome)..." style="padding:6px 8px;font-size:12px;" />
          <datalist id="apps-datalist"></datalist>
          <button class="btn" style="height:30px;padding:0 10px;" onclick="launchCustomApp()">OPEN</button>
        </div>
        <div style="display:flex;gap:5px;">
          <input class="cmd-input" id="nav-target" type="text" placeholder="Click UI label on screen..." style="padding:6px 8px;font-size:12px;" />
          <button class="btn go" style="height:30px;padding:0 10px;" onclick="navClickTarget()">CLICK</button>
        </div>
      </div>

      <div class="pn">
        <div class="pn-head">
          <span class="pn-title">WORKSPACE & RAG</span>
          <div style="display:flex;gap:5px;">
            <button class="chip btn-chip" id="rag-btn" onclick="indexRag()">INDEX</button>
            <button class="chip btn-chip" onclick="refreshFiles()">REFRESH</button>
          </div>
        </div>
        <div style="display:flex;gap:5px;">
          <input class="cmd-input" id="rag-folder" type="text" placeholder="Obsidian vault path (optional)..." style="padding:5px 8px;font-size:11.5px;" />
          <span class="chip" id="rag-count" style="display:flex;align-items:center;">0 CHUNKS</span>
        </div>
        <div class="list-scroll" id="file-list">
          <div class="empty-note">Loading workspace...</div>
        </div>
      </div>

      <div class="pn">
        <div class="pn-head">
          <span class="pn-title">ACTIVITY</span>
          <span class="chip">LIVE</span>
        </div>
        <div class="list-scroll" id="activity-log"></div>
      </div>
    </section>
  </main>

  <div id="file-modal" style="display:none;position:fixed;inset:0;background:rgba(2,6,17,0.82);z-index:50;align-items:center;justify-content:center;padding:24px;">
    <div class="pn" style="width:min(720px,95vw);max-height:82vh;">
      <div class="pn-head">
        <span class="pn-title" id="modal-filename">FILE</span>
        <button class="chip btn-chip" onclick="closeFileModal()">CLOSE</button>
      </div>
      <textarea id="modal-content" style="width:100%;height:360px;background:var(--void);border:1px solid var(--line);color:var(--text);padding:10px;font-family:var(--mono);font-size:12px;outline:none;resize:vertical;"></textarea>
      <div style="display:flex;justify-content:flex-end;gap:8px;">
        <button class="btn go" onclick="saveFileModal()">SAVE FILE</button>
      </div>
    </div>
  </div>

  <div id="lens-modal" style="display:none;position:fixed;inset:0;background:rgba(2,6,17,0.9);z-index:60;align-items:center;justify-content:center;padding:18px;">
    <div class="pn" style="width:min(1320px,96vw);max-height:92vh;">
      <div class="pn-head">
        <span class="pn-title">MIRAGE SCREEN LENS // INTERACTIVE OVERLAY (CLICK BOX OR DRAG TO SCAN REGION)</span>
        <div style="display:flex;gap:8px;align-items:center;">
          <button class="chip btn-chip" onclick="openScreenLens()">RE-SCAN SCREEN</button>
          <button class="chip btn-chip" onclick="closeScreenLens()">CLOSE</button>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:1fr 340px;gap:14px;min-height:0;">
        <div class="lens-stage">
          <div class="lens-canvas-wrap" id="lens-wrap">
            <img id="lens-img" alt="Screen Lens Capture" />
            <div id="lens-boxes"></div>
            <div class="lens-crop-rect" id="lens-crop-rect"></div>
          </div>
        </div>
        <div style="display:flex;flex-direction:column;gap:10px;min-height:0;overflow-y:auto;max-height:70vh;">
          <div class="pn" style="padding:10px;">
            <div class="pn-head"><span class="pn-title">SELECTED TARGET</span><span class="chip" id="lens-sel-kind">NONE</span></div>
            <div id="lens-sel-text" style="font:400 13px/1.4 var(--saira);color:var(--text);min-height:42px;">Click any cyan (object) or amber (text) box, or drag anywhere on the screen to analyze a region.</div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn" style="height:28px;padding:0 9px;font-size:9.5px;" onclick="lensCopySelected()">COPY</button>
              <button class="btn" style="height:28px;padding:0 9px;font-size:9.5px;" onclick="lensSearchSelected()">WEB SEARCH</button>
              <button class="btn go" style="height:28px;padding:0 9px;font-size:9.5px;" onclick="lensAskUltron()">ASK ULTRON</button>
            </div>
          </div>
          <div class="pn" style="padding:10px;">
            <div class="pn-head"><span class="pn-title">SCENE & OCR SUMMARY</span></div>
            <div id="lens-summary" style="font:400 12.5px/1.4 var(--saira);color:var(--muted);">Ready.</div>
          </div>
          <div class="pn" style="padding:10px;flex:1;">
            <div class="pn-head"><span class="pn-title">DETECTED TEXT & OBJECTS</span></div>
            <div class="list-scroll" id="lens-items" style="max-height:220px;"></div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    const chat = document.getElementById("chat");
    const promptInput = document.getElementById("prompt");
    const sendBtn = document.getElementById("send-btn");
    const telStatusEl = document.getElementById("tel-status");
    const telMirageEl = document.getElementById("tel-mirage");
    const threadEl = document.getElementById("thread-id");
    const fileListEl = document.getElementById("file-list");
    const visionFrameEl = document.getElementById("vision-frame");
    const activityLogEl = document.getElementById("activity-log");
    const coreSubEl = document.getElementById("core-sub");
    const ttsBtn = document.getElementById("tts-btn");
    const micBtn = document.getElementById("mic-btn");

    let ttsEnabled = true;
    let wakeEnabled = false;
    let awakeUntil = 0;
    let autoVoice = false;
    let isSpeaking = false;
    let currentAudio = null;
    let recognition = null;
    let selectedLensValue = "";
    const wakeBtn = document.getElementById("wake-btn");
    const modelSelect = document.getElementById("model-select");
    const voiceSelect = document.getElementById("voice-select");

    function notifyBackendSpeaking(speaking) {
      fetch("/api/voice/speaking", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ speaking: !!speaking }),
      }).catch(() => {});
    }

    async function speakText(text, onDone) {
      if (!ttsEnabled || !text.trim()) {
        if (onDone) onDone();
        return;
      }
      if (currentAudio) {
        currentAudio.pause();
        currentAudio = null;
      }
      if ("speechSynthesis" in window) window.speechSynthesis.cancel();
      isSpeaking = true;
      notifyBackendSpeaking(true);
      const finishSpeaking = () => {
        isSpeaking = false;
        notifyBackendSpeaking(false);
        if (onDone) onDone();
      };
      try {
        const res = await fetch("/api/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, voice: voiceSelect.value }),
        });
        if (!res.ok) throw new Error("Neural TTS failed");
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        currentAudio = audio;
        audio.onended = () => {
          URL.revokeObjectURL(url);
          currentAudio = null;
          finishSpeaking();
        };
        audio.onerror = () => {
          URL.revokeObjectURL(url);
          currentAudio = null;
          finishSpeaking();
        };
        await audio.play();
        return;
      } catch {
        if ("speechSynthesis" in window) {
          const utter = new SpeechSynthesisUtterance(text);
          utter.onend = finishSpeaking;
          utter.onerror = finishSpeaking;
          window.speechSynthesis.speak(utter);
          return;
        }
        finishSpeaking();
      }
    }

    function updateClock() {
      const now = new Date();
      document.getElementById("live-clock").textContent = now.toTimeString().slice(0, 8);
      document.getElementById("live-date").textContent = now.toDateString().toUpperCase();
      const hr = now.getHours();
      const sal = hr < 12 ? "Good morning" : hr < 18 ? "Good afternoon" : "Good evening";
      document.getElementById("greeting").innerHTML = `${sal}, <em>sir.</em>`;
    }

    function setTheme(theme, btn) {
      if (theme === "cyan") document.documentElement.removeAttribute("data-theme");
      else document.documentElement.setAttribute("data-theme", theme);
      document.querySelectorAll(".pc").forEach((el) => el.classList.remove("active"));
      if (btn) btn.classList.add("active");
      logActivity("THEME", `Switched palette to ${theme.toUpperCase()}`);
    }

    async function openSuiteApp(app, port) {
      logActivity("SUITE", `Opening ${app} on :${port}...`);
      try {
        await fetch("/api/launch-suite", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ app, port }),
        });
      } catch {}
      window.open(`http://127.0.0.1:${port}`, "_blank");
    }

    function setView(mode, btn) {
      document.body.classList.toggle("mode-console", mode === "console");
      document.querySelectorAll(".nv").forEach((el) => el.classList.remove("active"));
      if (btn) btn.classList.add("active");
    }

    function logActivity(src, text) {
      const row = document.createElement("div");
      row.className = "act-row";
      const ts = new Date().toTimeString().slice(0, 8);
      row.innerHTML = `<span class="ts tabnum">${ts}</span><span class="src">${src}</span>`;
      const msgSpan = document.createElement("span");
      msgSpan.className = "txt";
      msgSpan.textContent = text;
      row.appendChild(msgSpan);
      activityLogEl.prepend(row);
      while (activityLogEl.children.length > 20) activityLogEl.removeChild(activityLogEl.lastChild);
    }

    function appendMsg(sender, text, isUser = false) {
      const div = document.createElement("div");
      div.className = "msg" + (isUser ? " user" : "");
      div.innerHTML = `<div class="sender">${sender}</div>`;
      div.appendChild(document.createTextNode(text));
      chat.appendChild(div);
      chat.scrollTop = chat.scrollHeight;
      if (!isUser) {
        speakText(text, () => {
          if (autoVoice && !recognition) startListening();
        });
      }
    }

    function paintMeter(id, pct) {
      const segs = document.querySelectorAll(`#${id} span`);
      const lit = Math.round((Math.max(0, Math.min(100, pct)) / 100) * segs.length);
      const cls = pct >= 85 ? "warn" : "on";
      segs.forEach((s, i) => { s.className = i < lit ? cls : ""; });
    }

    async function refreshStatus() {
      try {
        const res = await fetch("/api/status");
        const data = await res.json();
        const tc = document.getElementById("tools-count");
        if (tc) tc.textContent = data.tools_count;
        document.getElementById("core-val").textContent = `${data.tools_count}/${data.tools_count}`;
        document.getElementById("pulse-badge").textContent = `${data.tool_calls || 0} CALLS`;
        if (data.rag) {
          document.getElementById("rag-count").textContent = `${data.rag.chunks} CHUNKS`;
        }

        const host = data.host || {};
        if (typeof host.cpu_pct === "number") {
          document.getElementById("tel-cpu").textContent = `${host.cpu_pct}%`;
          paintMeter("cpu-meter", host.cpu_pct);
        }
        if (typeof host.ram_used_gb === "number") {
          document.getElementById("tel-ram").textContent = `${host.ram_used_gb} / ${host.ram_total_gb} GB`;
          paintMeter("ram-meter", host.ram_pct);
        }
        if (typeof host.disk_free_gb === "number") {
          document.getElementById("tel-disk").textContent = `${host.disk_free_gb} / ${host.disk_total_gb} GB`;
          paintMeter("disk-meter", host.disk_used_pct);
        }

        const m = data.mirage || {};
        const isOk = m.status === "ok";
        coreSubEl.textContent = isOk ? "MIRAGE ONLINE" : "MIRAGE STANDBY";
        document.getElementById("nav-mirage").textContent = isOk ? "ONLINE" : "OFFLINE";
      } catch {}
    }

    async function refreshFiles() {
      try {
        const res = await fetch("/api/files");
        const data = await res.json();
        const files = data.files || [];
        if (!files.length) {
          fileListEl.innerHTML = '<div class="empty-note">(workspace empty)</div>';
          return;
        }
        fileListEl.innerHTML = "";
        files.forEach((f) => {
          const row = document.createElement("div");
          row.className = "file-row";
          row.innerHTML = `<span>${f.is_dir ? "[DIR] " : ""}${f.name}</span><span>${f.is_dir ? "" : f.size + "B"}</span>`;
          row.onclick = () => openFileModal(f.name);
          fileListEl.appendChild(row);
        });
      } catch {}
    }

    function refreshScreenshot() {
      const img = new Image();
      img.onload = () => {
        visionFrameEl.innerHTML = "";
        visionFrameEl.appendChild(img);
      };
      img.src = `/api/screenshot?t=${Date.now()}`;
    }

    async function sendPrompt(text) {
      if (!text.trim()) return;
      appendMsg("OPERATOR", text, true);
      logActivity("CMD", text);
      promptInput.value = "";
      sendBtn.disabled = true;
      telStatusEl.textContent = "BUSY";
      telStatusEl.className = "chip warn";
      try {
        const res = await fetch("/api/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prompt: text }),
        });
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let finalReply = "";
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split("\n");
          buffer = lines.pop();
          for (const line of lines) {
            if (!line.startsWith("data: ")) continue;
            const evt = JSON.parse(line.slice(6));
            if (evt.type === "tool") {
              logActivity("TOOL", evt.name);
            } else if (evt.type === "reply") {
              finalReply = evt.text;
            } else if (evt.type === "error") {
              finalReply = "Error: " + evt.error;
            }
          }
        }
        const reply = finalReply || "(no response)";
        appendMsg("ULTRON", reply);
        logActivity("ULTRON", reply.slice(0, 48));
        refreshFiles();
        refreshScreenshot();
        refreshStatus();
      } catch (err) {
        appendMsg("SYSTEM", "Error: " + err.message);
      } finally {
        sendBtn.disabled = false;
        telStatusEl.textContent = "OK";
        telStatusEl.className = "chip";
        promptInput.focus();
        if (autoVoice && !isSpeaking && !recognition) setTimeout(startListening, 250);
      }
    }

    async function instantScan() {
      appendMsg("OPERATOR", "[MIRAGE VISION SCAN]", true);
      logActivity("MIRAGE", "Scanning screen via WSL2 :8766");
      telStatusEl.textContent = "SCAN";
      telStatusEl.className = "chip warn";
      try {
        const res = await fetch("/api/scan-screen", { method: "POST" });
        const data = await res.json();
        if (data.ok) {
          appendMsg("MIRAGE // WSL2", data.summary);
          logActivity("MIRAGE", "Vision scan complete");
          refreshScreenshot();
          refreshFiles();
          refreshStatus();
        } else {
          appendMsg("SYSTEM", "Scan error: " + (data.error || "Unknown error"));
        }
      } catch (err) {
        appendMsg("SYSTEM", "Scan error: " + err.message);
      } finally {
        telStatusEl.textContent = "OK";
        telStatusEl.className = "chip";
      }
    }

    async function launchApp(appName) {
      logActivity("APP", `Launching ${appName}`);
      try {
        const res = await fetch("/api/launch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ app_name: appName }),
        });
        const data = await res.json();
        appendMsg("ULTRON // APP", data.result || data.error);
      } catch (err) {
        appendMsg("SYSTEM", "Launch error: " + err.message);
      }
    }

    async function resetThread() {
      const res = await fetch("/api/reset", { method: "POST" });
      const data = await res.json();
      if (threadEl) threadEl.textContent = data.thread_id;
      chat.innerHTML = "";
      appendMsg("ULTRON", `Memory thread reset (${data.thread_id}). Ready for new directives.`);
      logActivity("MEM", `Reset thread -> ${data.thread_id}`);
    }

    function toggleTTS() {
      ttsEnabled = !ttsEnabled;
      ttsBtn.classList.toggle("active", ttsEnabled);
      ttsBtn.textContent = ttsEnabled ? "TTS:ON" : "TTS";
    }

    let micStream = null;
    let audioCtx = null;
    let micProcessor = null;
    let micZeroGain = null;
    let micPreRoll = [];
    let micChunks = [];
    let speechActive = false;
    let silenceTimer = null;
    let sttBusy = false;

    function encodeWav16k(floatSamples, srcRate) {
      const targetRate = 16000;
      const ratio = srcRate / targetRate;
      const outLen = Math.max(1, Math.floor(floatSamples.length / ratio));
      const buf = new ArrayBuffer(44 + outLen * 2);
      const view = new DataView(buf);
      const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
      writeStr(0, "RIFF");
      view.setUint32(4, 36 + outLen * 2, true);
      writeStr(8, "WAVE");
      writeStr(12, "fmt ");
      view.setUint32(16, 16, true);
      view.setUint16(20, 1, true);
      view.setUint16(22, 1, true);
      view.setUint32(24, targetRate, true);
      view.setUint32(28, targetRate * 2, true);
      view.setUint16(32, 2, true);
      view.setUint16(34, 16, true);
      writeStr(36, "data");
      view.setUint32(40, outLen * 2, true);
      for (let i = 0; i < outLen; i++) {
        const start = Math.floor(i * ratio);
        const end = Math.min(floatSamples.length, Math.max(start + 1, Math.floor((i + 1) * ratio)));
        let acc = 0;
        for (let j = start; j < end; j++) acc += floatSamples[j];
        const s = Math.max(-1, Math.min(1, acc / (end - start)));
        view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
      }
      return buf;
    }

    function bufToBase64(buffer) {
      const bytes = new Uint8Array(buffer);
      let bin = "";
      for (let i = 0; i < bytes.length; i += 0x8000) {
        bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      }
      return btoa(bin);
    }

    async function flushSpeechAudio() {
      if (sttBusy || !micChunks.length) return;
      const chunks = micChunks;
      micChunks = [];
      speechActive = false;
      const total = chunks.reduce((a, c) => a + c.length, 0);
      if (total < (audioCtx ? audioCtx.sampleRate * 0.25 : 4000)) return;
      const merged = new Float32Array(total);
      let offset = 0;
      for (const c of chunks) { merged.set(c, offset); offset += c.length; }

      sttBusy = true;
      micBtn.textContent = "TRANSCRIBING";
      try {
        const wav = encodeWav16k(merged, audioCtx.sampleRate);
        const res = await fetch("/api/stt", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ audio_base64: bufToBase64(wav) }),
        });
        const data = await res.json();
        let transcript = (data.text || "").trim();
        if (transcript) {
          logActivity("HEARD", transcript.slice(0, 42));
          if (wakeEnabled && Date.now() > awakeUntil) {
            const match = transcript.match(/\b(?:(?:hey|hay|hi|ok)\s+)?(?:ultron|altron|oltron|eltron|ultra|alt\s*run|old\s*tron|all\s*tron)\b[\s,.:;!?]*(.*)$/i);
            if (!match) {
              logActivity("VOICE", `Ignored (say 'Ultron'): ${transcript.slice(0, 26)}`);
              return;
            }
            transcript = (match[1] || "").trim();
            if (!transcript) {
              awakeUntil = Date.now() + 12000;
              appendMsg("ULTRON", "Yes, sir? I'm listening.");
              return;
            }
          }
          awakeUntil = 0;
          promptInput.value = transcript;
          await sendPrompt(transcript);
        }
      } catch (err) {
        logActivity("VOICE", "STT error: " + err.message);
      } finally {
        sttBusy = false;
        if (autoVoice) micBtn.textContent = "LISTENING";
      }
    }

    let voiceEventSeq = 0;
    let voicePollTimer = null;

    async function pollVoiceEvents() {
      try {
        const res = await fetch(`/api/voice/events?since=${voiceEventSeq}`);
        const data = await res.json();
        (data.events || []).forEach((ev) => {
          voiceEventSeq = Math.max(voiceEventSeq, ev.seq || 0);
          if (ev.type === "log") logActivity(ev.src || "VOICE", ev.text || "");
          else if (ev.type === "user") appendMsg("OPERATOR", ev.text || "", true);
          else if (ev.type === "reply") {
            appendMsg("ULTRON", ev.text || "");
            refreshFiles();
            refreshScreenshot();
            refreshStatus();
          } else if (ev.type === "state") {
            if (ev.listening !== undefined) {
              autoVoice = !!ev.listening;
              micBtn.classList.toggle("active", autoVoice);
              micBtn.textContent = autoVoice ? (ev.label || "LISTENING") : "MIC: AUTO";
            }
          }
        });
      } catch {}
    }

    function ensureVoicePolling() {
      if (!voicePollTimer) {
        voicePollTimer = setInterval(pollVoiceEvents, 900);
      }
    }

    async function syncBackendVoice() {
      ensureVoicePolling();
      try {
        const res = await fetch("/api/voice/toggle", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ enabled: autoVoice, wake_only: wakeEnabled }),
        });
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || "Backend mic failed");
        micBtn.classList.toggle("active", autoVoice);
        micBtn.textContent = autoVoice ? "LISTENING" : "MIC: AUTO";
      } catch (err) {
        logActivity("VOICE", "Falling back to browser mic: " + err.message);
        if (autoVoice) startBrowserListening();
        else stopBrowserListening();
      }
    }

    async function listenOnceNow() {
      const pttBtn = document.getElementById("ptt-btn");
      pttBtn.classList.add("active");
      pttBtn.textContent = "REC 3s...";
      ensureVoicePolling();
      logActivity("VOICE", "Recording 3.2s from Windows mic...");
      try {
        const res = await fetch("/api/voice/listen-once", { method: "POST" });
        const data = await res.json();
        if (!data.ok) appendMsg("SYSTEM", "Voice error: " + (data.error || "Unknown"));
        await pollVoiceEvents();
      } catch (err) {
        appendMsg("SYSTEM", "Voice error: " + err.message);
      } finally {
        pttBtn.classList.remove("active");
        pttBtn.textContent = "SPEAK";
      }
    }

    async function dictateOnceNow() {
      const btn = document.getElementById("dictate-btn");
      btn.classList.add("active");
      btn.textContent = "DICT 4s...";
      ensureVoicePolling();
      logActivity("HANDY", "Dictating 4.0s to active window...");
      try {
        const res = await fetch("/api/voice/dictate", { method: "POST" });
        const data = await res.json();
        if (!data.ok) appendMsg("SYSTEM", "Dictate error: " + (data.error || "Unknown"));
        await pollVoiceEvents();
      } catch (err) {
        appendMsg("SYSTEM", "Dictate error: " + err.message);
      } finally {
        btn.classList.remove("active");
        btn.textContent = "DICTATE";
      }
    }

    async function startBrowserListening() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        appendMsg("SYSTEM", "Microphone access unavailable in browser.");
        autoVoice = false;
        return;
      }
      if (micStream) {
        micBtn.classList.add("active");
        micBtn.textContent = "LISTENING";
        return;
      }
      try {
        let audioConstraints = { echoCancellation: true, noiseSuppression: true };
        try {
          const allDevs = await navigator.mediaDevices.enumerateDevices();
          const mics = allDevs.filter((d) => d.kind === "audioinput");
          const headset = mics.find((d) => /headset|headphone|hands-free|handsfree|usb|bluetooth|airpods|buds|external/i.test(d.label || ""));
          if (headset && headset.deviceId) {
            audioConstraints.deviceId = { ideal: headset.deviceId };
            logActivity("VOICE", `Browser mic: ${headset.label}`);
          }
        } catch {}
        micStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints });
        audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        await audioCtx.resume();
        const src = audioCtx.createMediaStreamSource(micStream);
        micProcessor = audioCtx.createScriptProcessor(4096, 1, 1);
        micZeroGain = audioCtx.createGain();
        micZeroGain.gain.value = 0;
        micProcessor.onaudioprocess = (e) => {
          if (!autoVoice || isSpeaking || sendBtn.disabled || sttBusy) return;
          const samples = e.inputBuffer.getChannelData(0);
          let sum = 0;
          for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
          const rms = Math.sqrt(sum / samples.length);
          updateVizBars(rms);
          if (rms > 0.006) {
            if (!speechActive) {
              speechActive = true;
              micChunks = [...micPreRoll];
              micPreRoll = [];
            }
            micBtn.textContent = "SPEAKING...";
            micChunks.push(new Float32Array(samples));
            if (silenceTimer) { clearTimeout(silenceTimer); silenceTimer = null; }
            if (micChunks.length > 35) flushSpeechAudio();
          } else if (speechActive) {
            micChunks.push(new Float32Array(samples));
            if (!silenceTimer) {
              silenceTimer = setTimeout(() => {
                silenceTimer = null;
                flushSpeechAudio();
              }, 850);
            }
          } else {
            micPreRoll.push(new Float32Array(samples));
            if (micPreRoll.length > 4) micPreRoll.shift();
          }
        };
        src.connect(micProcessor);
        micProcessor.connect(micZeroGain);
        micZeroGain.connect(audioCtx.destination);
        micBtn.classList.add("active");
        micBtn.textContent = "LISTENING";
      } catch (err) {
        autoVoice = false;
        micBtn.classList.remove("active");
        micBtn.textContent = "MIC: AUTO";
        appendMsg("SYSTEM", "Microphone permission denied or unavailable: " + err.message);
      }
    }

    function stopBrowserListening() {
      if (silenceTimer) { clearTimeout(silenceTimer); silenceTimer = null; }
      if (micProcessor) { micProcessor.disconnect(); micProcessor = null; }
      if (micZeroGain) { micZeroGain.disconnect(); micZeroGain = null; }
      if (audioCtx) { audioCtx.close().catch(() => {}); audioCtx = null; }
      if (micStream) { micStream.getTracks().forEach((t) => t.stop()); micStream = null; }
      micPreRoll = [];
      micChunks = [];
      speechActive = false;
      micBtn.classList.remove("active");
      micBtn.textContent = "MIC: AUTO";
    }

    function startListening() {
      if (autoVoice) syncBackendVoice();
    }

    function toggleMic() {
      autoVoice = !autoVoice;
      logActivity("VOICE", autoVoice ? "Starting Windows mic + Whistle VAD" : "Voice listening paused");
      syncBackendVoice();
    }

    function handleSend(e) {
      e.preventDefault();
      sendPrompt(promptInput.value);
    }

    function toggleWake() {
      wakeEnabled = !wakeEnabled;
      wakeBtn.classList.toggle("active", wakeEnabled);
      wakeBtn.textContent = wakeEnabled ? "WAKE: ON" : "WAKE: OFF";
      logActivity("VOICE", `Wake word ${wakeEnabled ? "enabled" : "disabled"}`);
      if (wakeEnabled && !autoVoice) {
        autoVoice = true;
        logActivity("VOICE", "Auto-started Windows mic for wake word");
      }
      syncBackendVoice();
    }

    async function navClickTarget() {
      const target = document.getElementById("nav-target").value.trim();
      if (!target) return;
      logActivity("NAV", `Finding & clicking '${target}'`);
      try {
        const res = await fetch("/api/navigate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action: "click_target", target }),
        });
        const data = await res.json();
        appendMsg("ULTRON // NAV", data.result || data.error);
        refreshScreenshot();
      } catch (err) {
        appendMsg("SYSTEM", "Nav error: " + err.message);
      }
    }

    async function navAction(action, value) {
      logActivity("NAV", `${action}: ${value}`);
      try {
        const res = await fetch("/api/navigate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ action, value }),
        });
        const data = await res.json();
        appendMsg("ULTRON // NAV", data.result || data.error);
      } catch (err) {
        appendMsg("SYSTEM", "Nav error: " + err.message);
      }
    }

    function launchCustomApp() {
      const val = document.getElementById("custom-app").value.trim();
      if (val) launchApp(val);
    }

    async function loadApps() {
      try {
        const res = await fetch("/api/apps");
        const data = await res.json();
        const apps = data.apps || [];
        document.getElementById("apps-count").textContent = `${apps.length} APPS`;
        const dl = document.getElementById("apps-datalist");
        dl.innerHTML = "";
        apps.forEach((a) => {
          const opt = document.createElement("option");
          opt.value = a.name;
          dl.appendChild(opt);
        });
      } catch {}
    }

    function renderLensResult(result) {
      const boxesEl = document.getElementById("lens-boxes");
      const itemsEl = document.getElementById("lens-items");
      const sumEl = document.getElementById("lens-summary");
      boxesEl.innerHTML = "";
      itemsEl.innerHTML = "";

      const scene = result.scene ? JSON.stringify(result.scene) : "";
      sumEl.textContent = (result.reasoning || scene || "Analysis complete.").replace(/\s*\|\s*/g, "\n");

      const addTarget = (kind, label, bbox, score) => {
        if (Array.isArray(bbox) && bbox.length === 4) {
          const [x1, y1, x2, y2] = bbox;
          const box = document.createElement("div");
          box.className = "lens-box" + (kind === "OCR" ? " ocr" : "");
          box.style.left = (x1 / 10) + "%";
          box.style.top = (y1 / 10) + "%";
          box.style.width = Math.max(0.5, (x2 - x1) / 10) + "%";
          box.style.height = Math.max(0.5, (y2 - y1) / 10) + "%";
          const tag = document.createElement("span");
          tag.className = "lens-tag";
          tag.textContent = `${kind}: ${label.slice(0, 32)}`;
          box.appendChild(tag);
          box.onclick = (e) => {
            e.stopPropagation();
            selectLensTarget(kind, label, box);
          };
          boxesEl.appendChild(box);
        }
        const row = document.createElement("div");
        row.className = "file-row";
        row.innerHTML = `<span>[${kind}] ${label.slice(0, 28)}</span><span>${score ? Math.round(score * 100) + "%" : ""}</span>`;
        row.onclick = () => selectLensTarget(kind, label, null);
        itemsEl.appendChild(row);
      };

      (result.text || []).forEach((t) => {
        if (t.string) addTarget("OCR", t.string.trim(), t.bbox, t.score);
      });
      (result.objects || []).forEach((o) => {
        if (o.name) addTarget("OBJ", `${o.name}${o.position ? " (" + o.position + ")" : ""}`, o.bbox, o.score);
      });
    }

    function selectLensTarget(kind, text, boxEl) {
      document.querySelectorAll(".lens-box.sel").forEach((el) => el.classList.remove("sel"));
      if (boxEl) boxEl.classList.add("sel");
      selectedLensValue = text;
      document.getElementById("lens-sel-kind").textContent = kind;
      document.getElementById("lens-sel-text").textContent = text;
    }

    async function openScreenLens() {
      document.getElementById("lens-modal").style.display = "flex";
      document.getElementById("lens-summary").textContent = "Capturing screen & running Mirage WSL2 vision...";
      logActivity("LENS", "Running full-screen Mirage Lens");
      try {
        const res = await fetch("/api/lens", { method: "POST" });
        const data = await res.json();
        if (!data.ok) {
          document.getElementById("lens-summary").textContent = "Error: " + (data.error || "Lens failed");
          return;
        }
        document.getElementById("lens-img").src = `/api/screenshot?t=${Date.now()}`;
        renderLensResult(data.result || {});
        refreshScreenshot();
        refreshStatus();
      } catch (err) {
        document.getElementById("lens-summary").textContent = "Error: " + err.message;
      }
    }

    function closeScreenLens() {
      document.getElementById("lens-modal").style.display = "none";
    }

    function lensCopySelected() {
      if (!selectedLensValue) return;
      navigator.clipboard?.writeText(selectedLensValue);
      logActivity("LENS", `Copied: ${selectedLensValue.slice(0, 30)}`);
    }

    function lensSearchSelected() {
      if (!selectedLensValue) return;
      closeScreenLens();
      sendPrompt(`Search the web for: ${selectedLensValue}`);
    }

    function lensAskUltron() {
      const q = selectedLensValue || document.getElementById("lens-summary").textContent;
      if (!q) return;
      closeScreenLens();
      sendPrompt(`Explain or help with what I scanned on my screen: ${q}`);
    }

    // Drag-to-crop region scan on Screen Lens
    (function setupLensDrag() {
      const wrap = document.getElementById("lens-wrap");
      const rect = document.getElementById("lens-crop-rect");
      const img = document.getElementById("lens-img");
      let startX = 0, startY = 0, dragging = false;

      wrap.addEventListener("mousedown", (e) => {
        if (e.target.classList.contains("lens-box")) return;
        const r = wrap.getBoundingClientRect();
        startX = e.clientX - r.left;
        startY = e.clientY - r.top;
        dragging = true;
        rect.style.left = startX + "px";
        rect.style.top = startY + "px";
        rect.style.width = "0px";
        rect.style.height = "0px";
        rect.style.display = "block";
      });

      window.addEventListener("mousemove", (e) => {
        if (!dragging) return;
        const r = wrap.getBoundingClientRect();
        const curX = Math.max(0, Math.min(r.width, e.clientX - r.left));
        const curY = Math.max(0, Math.min(r.height, e.clientY - r.top));
        rect.style.left = Math.min(startX, curX) + "px";
        rect.style.top = Math.min(startY, curY) + "px";
        rect.style.width = Math.abs(curX - startX) + "px";
        rect.style.height = Math.abs(curY - startY) + "px";
      });

      window.addEventListener("mouseup", async (e) => {
        if (!dragging) return;
        dragging = false;
        const r = wrap.getBoundingClientRect();
        const curX = Math.max(0, Math.min(r.width, e.clientX - r.left));
        const curY = Math.max(0, Math.min(r.height, e.clientY - r.top));
        const rx = Math.min(startX, curX), ry = Math.min(startY, curY);
        const rw = Math.abs(curX - startX), rh = Math.abs(curY - startY);
        rect.style.display = "none";
        if (rw < 18 || rh < 18 || !img.naturalWidth) return;

        const scaleX = img.naturalWidth / r.width;
        const scaleY = img.naturalHeight / r.height;
        const canvas = document.createElement("canvas");
        canvas.width = Math.round(rw * scaleX);
        canvas.height = Math.round(rh * scaleY);
        const ctx = canvas.getContext("2d");
        ctx.drawImage(img, rx * scaleX, ry * scaleY, canvas.width, canvas.height, 0, 0, canvas.width, canvas.height);
        const b64 = canvas.toDataURL("image/png").split(",")[1];
        document.getElementById("lens-summary").textContent = "Scanning selected region via Mirage...";
        try {
          const res = await fetch("/api/lens-crop", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ image_base64: b64 }),
          });
          const data = await res.json();
          if (data.ok) {
            const out = data.result || {};
            const txt = (out.text || []).map((t) => t.string).filter(Boolean).join(" | ");
            const desc = out.reasoning || "";
            document.getElementById("lens-sel-kind").textContent = "CROP";
            document.getElementById("lens-sel-text").textContent = txt || desc || "No text found in region.";
            selectedLensValue = txt || desc;
            document.getElementById("lens-summary").textContent = desc || txt || "Region scanned.";
          }
        } catch {}
      });
    })();

    async function loadModels() {
      try {
        const res = await fetch("/api/models");
        const data = await res.json();
        if (!data.models || !data.models.length) return;
        modelSelect.innerHTML = "";
        data.models.forEach((m) => {
          const opt = document.createElement("option");
          opt.value = m;
          opt.textContent = m;
          if (m === data.current) opt.selected = true;
          modelSelect.appendChild(opt);
        });
      } catch {}
    }

    async function switchModel(modelName) {
      logActivity("MODEL", `Switching to ${modelName}...`);
      try {
        const res = await fetch("/api/model", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ model: modelName }),
        });
        const data = await res.json();
        if (data.ok) {
          const mn = document.getElementById("model-name");
          if (mn) mn.textContent = data.model;
          logActivity("MODEL", `Active: ${data.model}`);
        }
      } catch {}
    }

    async function indexRag() {
      const folder = document.getElementById("rag-folder").value.trim();
      const btn = document.getElementById("rag-btn");
      btn.textContent = "INDEXING...";
      logActivity("RAG", folder ? `Indexing ${folder}` : "Indexing workspace...");
      try {
        const res = await fetch("/api/rag/index", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ folder }),
        });
        const data = await res.json();
        if (data.ok) {
          document.getElementById("rag-count").textContent = `${data.total_chunks} CHUNKS`;
          logActivity("RAG", `Indexed ${data.indexed_files} files (${data.total_chunks} chunks)`);
        } else {
          appendMsg("SYSTEM", "RAG error: " + (data.error || "Unknown error"));
        }
      } catch (err) {
        appendMsg("SYSTEM", "RAG error: " + err.message);
      } finally {
        btn.textContent = "INDEX RAG";
      }
    }

    async function openFileModal(name) {
      try {
        const res = await fetch(`/api/file?name=${encodeURIComponent(name)}`);
        const data = await res.json();
        if (!data.ok) {
          appendMsg("SYSTEM", data.error || "Cannot open file");
          return;
        }
        document.getElementById("modal-filename").textContent = name;
        document.getElementById("modal-content").value = data.content;
        document.getElementById("file-modal").style.display = "flex";
      } catch {}
    }

    function closeFileModal() {
      document.getElementById("file-modal").style.display = "none";
    }

    async function saveFileModal() {
      const name = document.getElementById("modal-filename").textContent;
      const content = document.getElementById("modal-content").value;
      const res = await fetch("/api/file", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, content }),
      });
      const data = await res.json();
      if (data.ok) {
        logActivity("FILE", `Saved ${name}`);
        closeFileModal();
        refreshFiles();
      }
    }

    // ReactBits-style Border Glow tracking + Ambient Particle Field + Audio Spectrum
    document.querySelectorAll(".pn").forEach((pn) => {
      pn.addEventListener("mousemove", (e) => {
        const r = pn.getBoundingClientRect();
        pn.style.setProperty("--mx", (e.clientX - r.left) + "px");
        pn.style.setProperty("--my", (e.clientY - r.top) + "px");
      });
    });

    function updateVizBars(level) {
      const wrap = document.getElementById("viz-bars");
      if (!wrap) return;
      const bars = wrap.querySelectorAll("i");
      const active = level > 0.012 || isSpeaking;
      wrap.classList.toggle("live", active);
      bars.forEach((b, idx) => {
        const amp = active ? Math.min(20, 4 + (isSpeaking ? Math.random() * 14 : level * 220 * (0.6 + (idx % 3) * 0.25))) : 4;
        b.style.height = Math.round(amp) + "px";
      });
    }
    setInterval(() => {
      if (isSpeaking) updateVizBars(0.05);
      else if (!autoVoice) updateVizBars(0);
    }, 110);

    (function initParticles() {
      const c = document.getElementById("bg-particles");
      if (!c) return;
      const ctx = c.getContext("2d");
      let w = 0, h = 0;
      const pts = Array.from({ length: 42 }, () => ({
        x: Math.random(),
        y: Math.random(),
        vx: (Math.random() - 0.5) * 0.00025,
        vy: (Math.random() - 0.5) * 0.00025,
        r: 1 + Math.random() * 1.4,
      }));
      function resize() { w = c.width = window.innerWidth; h = c.height = window.innerHeight; }
      window.addEventListener("resize", resize);
      resize();
      function tick() {
        ctx.clearRect(0, 0, w, h);
        const col = getComputedStyle(document.documentElement).getPropertyValue("--signal").trim() || "#3FD8F0";
        ctx.fillStyle = col;
        for (const p of pts) {
          p.x = (p.x + p.vx + 1) % 1;
          p.y = (p.y + p.vy + 1) % 1;
          ctx.globalAlpha = 0.35;
          ctx.beginPath();
          ctx.arc(p.x * w, p.y * h, p.r, 0, Math.PI * 2);
          ctx.fill();
        }
        requestAnimationFrame(tick);
      }
      tick();
    })();

    async function loadVoices() {
      try {
        const res = await fetch("/api/voicestudio/voices");
        const data = await res.json();
        (data.voices || []).forEach((v) => {
          const opt = document.createElement("option");
          opt.value = "vs:" + v.id;
          opt.textContent = "VS: " + v.name;
          voiceSelect.appendChild(opt);
        });
      } catch {}
    }

    updateClock();
    setInterval(updateClock, 1000);
    refreshStatus();
    refreshFiles();
    refreshScreenshot();
    loadModels();
    loadApps();
    loadVoices();
    ensureVoicePolling();
    logActivity("BOOT", "Ultron OS initialized");
    setInterval(refreshStatus, 10000);
  </script>
</body>
</html>
"""


def _get_host_telemetry() -> dict[str, Any]:
    """Read live Windows CPU, RAM, and workspace disk stats via kernel32 & shutil."""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", ctypes.c_ulong), ("dwHighDateTime", ctypes.c_ulong)]

    def _ft(ft: FILETIME) -> int:
        return (ft.dwHighDateTime << 32) | ft.dwLowDateTime

    mem = MEMORYSTATUSEX(dwLength=ctypes.sizeof(MEMORYSTATUSEX))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem))
    ram_total = mem.ullTotalPhys / (1024**3)
    ram_used = (mem.ullTotalPhys - mem.ullAvailPhys) / (1024**3)

    i1, k1, u1 = FILETIME(), FILETIME(), FILETIME()
    i2, k2, u2 = FILETIME(), FILETIME(), FILETIME()
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i1), ctypes.byref(k1), ctypes.byref(u1))
    time.sleep(0.08)
    ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(i2), ctypes.byref(k2), ctypes.byref(u2))
    idle = _ft(i2) - _ft(i1)
    total = (_ft(k2) - _ft(k1)) + (_ft(u2) - _ft(u1))
    cpu_pct = round(max(0.0, min(100.0, (1.0 - idle / total) * 100.0)), 1) if total > 0 else 0.0

    disk = shutil.disk_usage(WORKSPACE_DIR)
    return {
        "cpu_pct": cpu_pct,
        "ram_pct": int(mem.dwMemoryLoad),
        "ram_used_gb": round(ram_used, 1),
        "ram_total_gb": round(ram_total, 1),
        "disk_free_gb": round(disk.free / (1024**3), 1),
        "disk_total_gb": round(disk.total / (1024**3), 1),
        "disk_used_pct": round(((disk.total - disk.free) / disk.total) * 100, 1),
    }


_WAKE_RE = re.compile(
    r"\b(?:(?:hey|hay|hi|ok)\s+)?(?:ultron|altron|oltron|eltron|ultra|alt\s*run|old\s*tron|all\s*tron|tran)\b[\s,.:;!?]*(.*)$",
    re.IGNORECASE,
)


def _ensure_suite_app(app_name: str, port_num: int) -> str:
    """Start handy_web.py or voicestudio_web.py on localhost if not already reachable."""
    import subprocess
    import sys
    import urllib.request

    app = app_name.strip().lower()
    script = "handy_web.py" if app == "handy" else "voicestudio_web.py"
    url = f"http://127.0.0.1:{port_num}"
    try:
        urllib.request.urlopen(f"{url}/health", timeout=0.8).read()
        return url
    except Exception:
        subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve().parent / script), "--no-browser", "--port", str(port_num)],
            cwd=str(Path(__file__).resolve().parent),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(0.9)
    return url


def start_hud_server(
    agent: Any,
    run_once_fn: Any,
    model_name: str,
    thread_id: str = "default",
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
) -> None:
    """Start the localhost Jarvis-style Ultron OS HUD web server."""
    state: dict[str, Any] = {
        "thread_id": thread_id,
        "agent": agent,
        "model": model_name,
        "tool_calls": 0,
        "voice_enabled": False,
        "wake_only": False,
        "awake_until": 0.0,
        "voice_seq": 0,
        "voice_events": [],
        "voice_thread": None,
        "tts_speaking": False,
        "tts_cooldown_until": 0.0,
        "tts_epoch": 0,
        "last_tts_text": "",
        "last_tts_at": 0.0,
    }
    voice_lock = threading.Lock()

    def _is_tts_active() -> bool:
        return bool(state["tts_speaking"]) or time.time() < float(state["tts_cooldown_until"])

    def _mark_tts_spoken(text: str, extra_sec: float = 0.0) -> None:
        clean = text.strip()
        if not clean:
            return
        est_sec = min(20.0, max(2.8, len(clean.split()) * 0.45 + 1.6)) + extra_sec
        state["last_tts_text"] = clean
        state["last_tts_at"] = time.time()
        state["tts_epoch"] = int(state["tts_epoch"]) + 1
        state["tts_cooldown_until"] = max(float(state["tts_cooldown_until"]), time.time() + est_sec)

    def _is_self_echo(transcript: str) -> bool:
        last_txt = str(state.get("last_tts_text") or "").strip().lower()
        if not last_txt or (time.time() - float(state.get("last_tts_at") or 0.0)) > 25.0:
            return False
        norm_in = re.sub(r"[^a-z0-9\s]", "", transcript.lower()).strip()
        norm_tts = re.sub(r"[^a-z0-9\s]", "", last_txt).strip()
        if not norm_in or not norm_tts:
            return False
        if len(norm_in) >= 12 and norm_in in norm_tts:
            return True
        in_words = norm_in.split()
        tts_words = set(norm_tts.split())
        if len(in_words) >= 2:
            overlap = sum(1 for w in in_words if w in tts_words) / len(in_words)
            if overlap >= 0.55:
                return True
        return False

    def _emit_voice_event(ev: dict[str, Any]) -> None:
        with voice_lock:
            state["voice_seq"] += 1
            ev["seq"] = state["voice_seq"]
            state["voice_events"].append(ev)
            if len(state["voice_events"]) > 100:
                state["voice_events"] = state["voice_events"][-100:]

    def _handle_voice_transcript(transcript: str, enforce_wake: bool, show_pill: bool = False) -> bool:
        txt = transcript.strip()
        if not txt:
            return False
        if _is_self_echo(txt):
            _emit_voice_event({"type": "log", "src": "VOICE", "text": f"Ignored self-echo: {txt[:32]}"})
            return False
        _emit_voice_event({"type": "log", "src": "HEARD", "text": txt[:48]})
        if enforce_wake and time.time() > float(state["awake_until"]):
            m = _WAKE_RE.search(txt)
            if not m:
                _emit_voice_event({"type": "log", "src": "VOICE", "text": f"Ignored (no wake): {txt[:28]}"})
                return False
            cmd = (m.group(1) or "").strip()
            if not cmd:
                state["awake_until"] = time.time() + 12.0
                reply_txt = "Yes, sir? I'm listening."
                _mark_tts_spoken(reply_txt)
                if show_pill:
                    _pill_call("finish", "Ultron awake...", mode="ok", auto_hide_ms=1100)
                _emit_voice_event({"type": "reply", "text": reply_txt})
                return True
            txt = cmd
        state["awake_until"] = 0.0
        if show_pill:
            _pill_call("finish", f"Prompt: {txt}", mode="ok", auto_hide_ms=1400)
        _emit_voice_event({"type": "user", "text": txt})
        reply = run_once_fn(state["agent"], txt, thread_id=state["thread_id"])
        _mark_tts_spoken(reply, extra_sec=1.2)
        _emit_voice_event({"type": "reply", "text": reply})
        return True

    def _pill_call(method: str, *args: Any, **kwargs: Any) -> None:
        try:
            from handy_pill import get_handy_pill

            getattr(get_handy_pill(), method)(*args, **kwargs)
        except Exception:
            pass

    def _run_voice_prompt(wav_bytes: bytes) -> str:
        _pill_call("update", "Handy · Transcribing...", mode="proc")
        transcript = transcribe_wav_bytes_wsl(wav_bytes)
        if transcript:
            accepted = _handle_voice_transcript(transcript, enforce_wake=False, show_pill=True)
            if not accepted:
                _pill_call("hide")
        else:
            _pill_call("finish", "No speech recognized", mode="idle", auto_hide_ms=1100)
        return transcript

    def _run_command_hotkey() -> None:
        _emit_voice_event({"type": "log", "src": "HOTKEY", "text": "Ctrl+Alt+Space: recording 3.2s..."})
        _pill_call("show", "Handy · Listening...", mode="rec")
        try:
            wav_bytes, rms = record_wav_winmm(duration_sec=3.2)
            if rms < 90.0:
                _pill_call("finish", "No speech detected", mode="idle", auto_hide_ms=1100)
                _emit_voice_event({"type": "log", "src": "VOICE", "text": "No speech detected"})
                return
            _run_voice_prompt(wav_bytes)
        except Exception as exc:
            _pill_call("finish", f"Error: {exc}", mode="rec", auto_hide_ms=1800)
            _emit_voice_event({"type": "log", "src": "VOICE", "text": f"Hotkey error: {exc}"})

    def _run_dictate_hotkey() -> None:
        _emit_voice_event({"type": "log", "src": "HANDY", "text": "Ctrl+Alt+D: dictating 4.0s..."})
        try:
            text = dictate_to_active_window(duration=4.0)
            if text:
                _emit_voice_event({"type": "log", "src": "HANDY", "text": f"Pasted: {text[:40]}"})
            else:
                _emit_voice_event({"type": "log", "src": "HANDY", "text": "No speech detected"})
        except Exception as exc:
            _emit_voice_event({"type": "log", "src": "HANDY", "text": f"Dictate error: {exc}"})

    start_global_hotkeys(_run_command_hotkey, _run_dictate_hotkey)

    def _voice_loop() -> None:
        last_mic = ""
        while state["voice_enabled"]:
            try:
                if _is_tts_active():
                    time.sleep(0.15)
                    continue
                epoch_before = int(state["tts_epoch"])
                wav_bytes, rms = record_wav_winmm(duration_sec=2.8)
                cur_mic = get_active_input_name()
                if cur_mic and cur_mic != last_mic:
                    last_mic = cur_mic
                    _emit_voice_event({"type": "log", "src": "MIC", "text": f"Active mic: {cur_mic[:40]}"})
                if not state["voice_enabled"]:
                    break
                if _is_tts_active() or int(state["tts_epoch"]) != epoch_before or rms < 110.0:
                    continue
                _pill_call("show", "Handy · Transcribing...", mode="proc")
                _emit_voice_event({"type": "state", "listening": True, "label": "TRANSCRIBING"})
                transcript = transcribe_wav_bytes_wsl(wav_bytes)
                _emit_voice_event({"type": "state", "listening": True, "label": "LISTENING"})
                if transcript and not _is_tts_active():
                    if not _handle_voice_transcript(transcript, enforce_wake=bool(state["wake_only"]), show_pill=True):
                        _pill_call("hide")
                else:
                    _pill_call("hide")
            except Exception as exc:
                _pill_call("finish", f"Mic error: {exc}", mode="rec", auto_hide_ms=1800)
                _emit_voice_event({"type": "log", "src": "VOICE", "text": f"Mic error: {exc}"})
                state["voice_enabled"] = False
                _emit_voice_event({"type": "state", "listening": False})
                break
    html_bytes = (
        HUD_HTML.replace("__MODEL__", model_name)
        .replace("__THREAD__", thread_id)
        .replace("__PORT__", str(port))
        .encode("utf-8")
    )

    class HudHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, data: dict[str, Any]) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return

            if path == "/api/voice/events":
                from urllib.parse import parse_qs, urlparse

                qs = parse_qs(urlparse(self.path).query)
                since = int((qs.get("since") or ["0"])[0] or 0)
                with voice_lock:
                    events = [e for e in state["voice_events"] if e["seq"] > since]
                self._send_json(200, {"events": events})
                return

            if path == "/api/voicestudio/voices":
                self._send_json(200, {"voices": list_voicestudio_voices()})
                return

            if path == "/api/apps":
                self._send_json(200, {"apps": list_installed_apps()})
                return

            if path == "/api/models":
                models = [state["model"]]
                try:
                    import ollama

                    listed = [m.model for m in ollama.list().models]
                    if listed:
                        models = listed
                except Exception:
                    pass
                self._send_json(200, {"models": models, "current": state["model"]})
                return

            if path == "/api/file":
                from urllib.parse import parse_qs, urlparse

                qs = parse_qs(urlparse(self.path).query)
                name = (qs.get("name") or [""])[0]
                try:
                    target = _resolve_safe_path(name)
                    if not target.is_file():
                        self._send_json(404, {"ok": False, "error": "File not found"})
                        return
                    self._send_json(200, {"ok": True, "name": name, "content": target.read_text(encoding="utf-8")})
                except UnicodeDecodeError:
                    self._send_json(400, {"ok": False, "error": "Binary file cannot be edited as text."})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if path == "/api/status":
                self._send_json(
                    200,
                    {
                        "model": state["model"],
                        "thread_id": state["thread_id"],
                        "tools_count": len(FILE_TOOLS) + len(RAG_TOOLS) + len(WEB_NAV_TOOLS) + len(VOICESTUDIO_TOOLS) + 2,
                        "tool_calls": state["tool_calls"],
                        "host": _get_host_telemetry(),
                        "rag": get_rag_stats(),
                        "workspace": str(WORKSPACE_DIR),
                        "time": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S"),
                        "mirage": get_mirage_status(),
                    },
                )
                return

            if path == "/api/files":
                files = []
                for entry in sorted(WORKSPACE_DIR.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
                    files.append(
                        {
                            "name": entry.name,
                            "is_dir": entry.is_dir(),
                            "size": 0 if entry.is_dir() else entry.stat().st_size,
                        }
                    )
                self._send_json(200, {"files": files})
                return

            if path == "/api/screenshot":
                shot = WORKSPACE_DIR / "screenshot.png"
                if not shot.exists():
                    self.send_error(404)
                    return
                img_bytes = shot.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(img_bytes)))
                self.end_headers()
                self.wfile.write(img_bytes)
                return

            self.send_error(404)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}

            if self.path == "/api/chat":
                try:
                    reply = run_once_fn(state["agent"], payload.get("prompt", ""), thread_id=state["thread_id"])
                    self._send_json(200, {"reply": reply, "thread_id": state["thread_id"]})
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})
                return

            if self.path == "/api/chat/stream":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                prompt = payload.get("prompt", "")

                def _stream_into_sse(tid: str) -> str:
                    cfg = {"configurable": {"thread_id": tid}}
                    reply_acc = ""
                    for chunk in state["agent"].stream({"messages": [("user", prompt)]}, config=cfg, stream_mode="updates"):
                        for node, data in chunk.items():
                            msgs = data.get("messages", []) if isinstance(data, dict) else []
                            for m in msgs:
                                tcalls = getattr(m, "tool_calls", None) or []
                                for tc in tcalls:
                                    state["tool_calls"] += 1
                                    evt = json.dumps({"type": "tool", "name": tc.get("name", "tool")})
                                    self.wfile.write(f"data: {evt}\n\n".encode("utf-8"))
                                    self.wfile.flush()
                                if getattr(m, "content", None) and not tcalls and node == "agent":
                                    reply_acc = m.content
                    return reply_acc

                try:
                    from agent import maybe_fast_app_launch

                    fast = maybe_fast_app_launch(prompt)
                    if fast is not None:
                        state["tool_calls"] += 1
                        self.wfile.write(f"data: {json.dumps({'type': 'tool', 'name': 'ultron'})}\n\n".encode("utf-8"))
                        self.wfile.write(f"data: {json.dumps({'type': 'reply', 'text': fast})}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        return
                    try:
                        final_text = _stream_into_sse(state["thread_id"])
                    except Exception as inner_exc:
                        if "INVALID_CHAT_HISTORY" in str(inner_exc) or "tool_calls" in str(inner_exc):
                            state["thread_id"] = f"{thread_id}-{uuid.uuid4().hex[:6]}"
                            final_text = _stream_into_sse(state["thread_id"])
                        else:
                            raise
                    evt = json.dumps({"type": "reply", "text": final_text})
                    self.wfile.write(f"data: {evt}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except Exception as exc:
                    evt = json.dumps({"type": "error", "error": str(exc)})
                    self.wfile.write(f"data: {evt}\n\n".encode("utf-8"))
                    self.wfile.flush()
                return

            if self.path == "/api/model":
                try:
                    from agent import build_agent

                    new_model = str(payload.get("model", "")).strip()
                    if not new_model:
                        self._send_json(400, {"ok": False, "error": "Missing model name"})
                        return
                    state["agent"] = build_agent(model_name=new_model)
                    state["model"] = new_model
                    self._send_json(200, {"ok": True, "model": new_model})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/file":
                try:
                    name = str(payload.get("name", ""))
                    content = str(payload.get("content", ""))
                    target = _resolve_safe_path(name)
                    target.write_text(content, encoding="utf-8")
                    self._send_json(200, {"ok": True, "name": name})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/reset":
                state["thread_id"] = f"{thread_id}-{uuid.uuid4().hex[:6]}"
                self._send_json(200, {"thread_id": state["thread_id"]})
                return

            if self.path == "/api/voice/toggle":
                try:
                    enabled = bool(payload.get("enabled", False))
                    wake_only = bool(payload.get("wake_only", False))
                    state["wake_only"] = wake_only
                    if enabled:
                        if ctypes.windll.winmm.waveInGetNumDevs() == 0:
                            self._send_json(400, {"ok": False, "error": "No Windows mic device found."})
                            return
                        if not state["voice_enabled"]:
                            state["voice_enabled"] = True
                            t = threading.Thread(target=_voice_loop, daemon=True)
                            state["voice_thread"] = t
                            t.start()
                    else:
                        state["voice_enabled"] = False
                    self._send_json(200, {"ok": True, "enabled": state["voice_enabled"], "wake_only": wake_only})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/voice/dictate":
                try:
                    text = dictate_to_active_window(duration=4.0)
                    if text:
                        _emit_voice_event({"type": "log", "src": "HANDY", "text": f"Dictated: {text[:40]}"})
                    else:
                        _emit_voice_event({"type": "log", "src": "HANDY", "text": "No speech detected"})
                    self._send_json(200, {"ok": True, "text": text})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/voice/listen-once":
                _pill_call("show", "Handy · Listening...", mode="rec")
                try:
                    wav_bytes, rms = record_wav_winmm(duration_sec=3.2)
                    if rms < 90.0:
                        _pill_call("finish", "No speech detected", mode="idle", auto_hide_ms=1100)
                        _emit_voice_event({"type": "log", "src": "VOICE", "text": f"No speech detected (rms={int(rms)})"})
                        self._send_json(200, {"ok": True, "text": ""})
                        return
                    transcript = _run_voice_prompt(wav_bytes)
                    if not transcript:
                        _emit_voice_event({"type": "log", "src": "VOICE", "text": "Could not transcribe audio"})
                    self._send_json(200, {"ok": True, "text": transcript})
                except Exception as exc:
                    _pill_call("finish", f"Error: {exc}", mode="rec", auto_hide_ms=1800)
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/stt":
                try:
                    import urllib.request

                    b64 = str(payload.get("audio_base64", ""))
                    if not b64:
                        self._send_json(400, {"ok": False, "error": "Missing audio_base64"})
                        return
                    base_url = ensure_wsl_mirage_server()
                    req = urllib.request.Request(
                        f"{base_url}/transcribe",
                        data=json.dumps({"audio_base64": b64, "language": "en"}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        out = json.loads(resp.read().decode("utf-8"))
                    self._send_json(200, out)
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/rag/index":
                try:
                    folder = str(payload.get("folder", "")).strip() or None
                    res = index_directory(folder)
                    self._send_json(200, {"ok": True, **res})
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/voice/speaking":
                speaking = bool(payload.get("speaking", False))
                state["tts_speaking"] = speaking
                state["tts_epoch"] = int(state["tts_epoch"]) + 1
                if not speaking:
                    state["tts_cooldown_until"] = max(float(state["tts_cooldown_until"]), time.time() + 1.8)
                self._send_json(200, {"ok": True, "speaking": speaking})
                return

            if self.path == "/api/tts":
                try:
                    text = str(payload.get("text", "")).strip()
                    _mark_tts_spoken(text, extra_sec=1.0)
                    raw_voice = str(payload.get("voice") or DEFAULT_NEURAL_VOICE)
                    clean_voice = raw_voice[3:] if raw_voice.startswith("vs:") else raw_voice
                    try:
                        mp3 = synthesize_voicestudio_mp3(text, voice=clean_voice)
                    except Exception:
                        mp3 = synthesize_speech_mp3(text, voice=clean_voice)
                    _mark_tts_spoken(text, extra_sec=1.5)
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.send_header("Content-Length", str(len(mp3)))
                    self.end_headers()
                    self.wfile.write(mp3)
                except Exception as exc:
                    self._send_json(500, {"error": str(exc)})
                return

            if self.path == "/api/lens":
                try:
                    cap_msg = capture_screen.invoke({"filename": "screenshot.png"})
                    shot = WORKSPACE_DIR / "screenshot.png"
                    if cap_msg.startswith("Error") and not shot.exists():
                        self._send_json(500, {"ok": False, "error": cap_msg})
                        return
                    res = MirageWrapper(use_wsl=True).describe("screenshot.png")
                    self._send_json(200, {"ok": True, "result": res, "capture_note": cap_msg})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/lens-crop":
                try:
                    b64 = str(payload.get("image_base64", ""))
                    if not b64:
                        self._send_json(400, {"ok": False, "error": "Missing image_base64"})
                        return
                    res = _post_wsl_mirage("/describe", {"image_base64": b64, "include_masks": False})
                    self._send_json(200, {"ok": True, "result": res})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/scan-screen":
                try:
                    cap_msg = capture_screen.invoke({"filename": "screenshot.png"})
                    shot = WORKSPACE_DIR / "screenshot.png"
                    if cap_msg.startswith("Error") and not shot.exists():
                        self._send_json(500, {"ok": False, "error": cap_msg})
                        return
                    summary = mirage_describe_image.invoke({"image_path": "screenshot.png"})
                    if cap_msg.startswith("Error"):
                        summary = f"[{cap_msg}; analyzed existing screenshot.png]\n{summary}"
                    self._send_json(200, {"ok": True, "summary": summary})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/navigate":
                try:
                    act = str(payload.get("action", "")).strip()
                    if act == "click_target":
                        res = mirage_click_target.invoke({"target_description": str(payload.get("target", ""))})
                    elif act == "scroll":
                        res = scroll_screen.invoke({"clicks": int(payload.get("value", -3))})
                    elif act == "hotkey":
                        res = press_hotkey.invoke({"keys": str(payload.get("value", "enter"))})
                    else:
                        res = f"Unknown action: {act}"
                    self._send_json(200, {"ok": True, "result": res})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/launch-suite":
                try:
                    app = str(payload.get("app", "")).strip().lower()
                    port_num = int(payload.get("port", 8769 if app == "handy" else 3900))
                    url = _ensure_suite_app(app, port_num)
                    self._send_json(200, {"ok": True, "url": url})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/launch":
                try:
                    app_name = payload.get("app_name", "")
                    result = ultron.invoke({"app_name": app_name, "app_args": payload.get("args", "")})
                    self._send_json(200, {"ok": True, "result": result})
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                return

            self.send_error(404)

        def log_message(self, format: str, *args: Any) -> None:
            return

    class _HudHTTPServer(ThreadingHTTPServer):
        allow_reuse_address = False

    def _on_controller_detected(controllers: list[dict[str, Any]]) -> None:
        label = controllers[0].get("name", "Controller") if controllers else "Controller"
        _emit_voice_event({"type": "log", "src": "CTRL", "text": f"{label} connected -> opening Steam"})
        try:
            res = ultron.invoke({"app_name": "Steam"})
        except Exception as exc:
            res = f"Error launching Steam: {exc}"
        msg = f"Controller detected. {res}"
        _mark_tts_spoken(msg, extra_sec=1.0)
        _emit_voice_event({"type": "reply", "text": msg})

    ctrl_stop = start_controller_watcher(_on_controller_detected, poll_interval=1.5, trigger_on_initial=True)

    server = _HudHTTPServer((host, port), HudHandler)
    url = f"http://{host}:{port}"
    print(f"Ultron OS Jarvis HUD online at {url}")
    threading.Thread(
        target=lambda: (_ensure_suite_app("handy", 8769), _ensure_suite_app("voicestudio", 3900)),
        daemon=True,
    ).start()
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Ultron HUD.")
    finally:
        ctrl_stop.set()
        server.server_close()
