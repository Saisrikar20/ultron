"""Sandboxed tools for the Ultron local AI agent."""

from datetime import datetime
import html
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import urllib.parse
import urllib.request
from langchain_core.tools import tool

# All file operations are restricted to this directory.
WORKSPACE_DIR = Path(__file__).resolve().parent / "workspace"
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)

APP_ALIASES = {
    "calculator": "calc",
    "calc": "calc",
    "notepad": "notepad",
    "paint": "mspaint",
    "mspaint": "mspaint",
    "explorer": "explorer",
    "files": "explorer",
    "edge": "msedge",
    "microsoft edge": "msedge",
    "chrome": "chrome",
    "google chrome": "chrome",
    "vscode": "code",
    "vs code": "code",
    "code": "code",
    "terminal": "wt",
    "windows terminal": "wt",
    "powershell": "powershell",
    "cmd": "cmd",
    "task manager": "taskmgr",
    "taskmgr": "taskmgr",
    "settings": "ms-settings:",
    "steam": r"C:\Program Files (x86)\Steam\steam.exe",
}

_KNOWN_FOLDER_GUIDS = {
    "{7C5A40EF-A0FB-4BFC-874A-C0F2E0B9FA8E}": os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    "{6D809377-6AF0-444B-8957-A3773F02200E}": os.environ.get("ProgramFiles", r"C:\Program Files"),
    "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}": str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"),
    "{F38BF404-1D43-42F2-9305-67DE0B28FC23}": os.environ.get("SystemRoot", r"C:\Windows"),
}


def _resolve_appid_exe(app_id: str) -> str | None:
    """Resolve KnownFolder-prefixed AppIDs from Get-StartApps to a real executable path."""
    for guid, base in _KNOWN_FOLDER_GUIDS.items():
        if app_id.upper().startswith(guid):
            rel = app_id[len(guid):].lstrip("\\/")
            candidate = Path(base) / rel
            if candidate.exists():
                return str(candidate)
    return None


def _resolve_safe_path(relative_path: str) -> Path:
    """Resolve a relative path inside WORKSPACE_DIR, blocking path traversal."""
    target = (WORKSPACE_DIR / relative_path).resolve()
    if target != WORKSPACE_DIR and WORKSPACE_DIR not in target.parents:
        raise ValueError(f"Access denied: '{relative_path}' is outside the workspace.")
    return target


@tool
def list_files(directory: str = ".") -> str:
    """List files and subdirectories inside the workspace.

    Args:
        directory: Relative path inside the workspace (default: ".").
    """
    target = _resolve_safe_path(directory)
    if not target.exists():
        return f"Directory not found: {directory}"
    if not target.is_dir():
        return f"Not a directory: {directory}"

    entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    if not entries:
        return "(empty directory)"

    lines = []
    for entry in entries:
        prefix = "[DIR] " if entry.is_dir() else "[FILE]"
        lines.append(f"{prefix} {entry.relative_to(WORKSPACE_DIR)}")
    return "\n".join(lines)


@tool
def read_file(file_path: str) -> str:
    """Read and return the UTF-8 text contents of a file in the workspace.

    Args:
        file_path: Relative path to the file inside the workspace.
    """
    target = _resolve_safe_path(file_path)
    if not target.exists():
        return f"File not found: {file_path}"
    if not target.is_file():
        return f"Not a file: {file_path}"
    try:
        return target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        size = target.stat().st_size
        return f"Binary file '{file_path}' ({size} bytes) cannot be displayed as UTF-8 text."


@tool
def write_file(file_path: str, content: str) -> str:
    """Create or overwrite a text file in the workspace.

    Args:
        file_path: Relative path to the file inside the workspace.
        content: Full text content to write to the file.
    """
    target = _resolve_safe_path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Successfully wrote {len(content)} characters to {file_path}."


@tool
def search_files(query: str, directory: str = ".") -> str:
    """Search for a case-insensitive text substring across files in the workspace.

    Args:
        query: Text to search for.
        directory: Relative subdirectory to search in (default: ".").
    """
    root = _resolve_safe_path(directory)
    if not root.exists() or not root.is_dir():
        return f"Directory not found: {directory}"

    matches = []
    q_lower = query.lower()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if q_lower in line.lower():
                    rel = path.relative_to(WORKSPACE_DIR)
                    matches.append(f"{rel}:{lineno}: {line.strip()}")
        except (UnicodeDecodeError, OSError):
            continue

    return "\n".join(matches) if matches else f"No matches found for '{query}'."


@tool
def delete_file(file_path: str) -> str:
    """Delete a file from the workspace.

    Args:
        file_path: Relative path to the file inside the workspace.
    """
    target = _resolve_safe_path(file_path)
    if not target.exists():
        return f"File not found: {file_path}"
    if not target.is_file():
        return f"Not a file (cannot delete directories): {file_path}"
    target.unlink()
    return f"Deleted {file_path}."


@tool
def get_current_time() -> str:
    """Return the current local date and time."""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


@tool
def web_search(query: str, max_results: int = 5) -> str:
    """Search the web and return top results with titles, URLs, and snippets.

    Args:
        query: Search query string.
        max_results: Maximum number of results to return (default: 5).
    """
    import json
    from mirage_wrapper import ensure_wsl_mirage_server

    try:
        base_url = ensure_wsl_mirage_server()
        req = urllib.request.Request(
            f"{base_url}/search",
            data=json.dumps({"query": query, "max_results": max_results}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        results = payload.get("results", [])
        if results:
            return "\n\n".join(
                f"{i}. {item.get('title', '').strip()}\n   URL: {item.get('href', '').strip()}\n   {item.get('body', '').strip()}"
                for i, item in enumerate(results, start=1)
            )
    except Exception:
        pass

    try:
        url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "opensearch", "search": query, "limit": max_results, "format": "json"}
        )
        req = urllib.request.Request(url, headers={"User-Agent": "UltronAgent/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        titles, descs, links = data[1], data[2], data[3]
        if titles:
            return "\n\n".join(
                f"{i}. {t}\n   URL: {u}\n   {d}" for i, (t, d, u) in enumerate(zip(titles, descs, links), start=1)
            )
    except Exception as exc:
        return f"Web search error: {exc}"

    return f"No web results found for '{query}'."


_START_APPS_CACHE: list[dict[str, str]] | None = None


def list_installed_apps(refresh: bool = False) -> list[dict[str, str]]:
    """Return all installed Windows Start Menu / Store apps via Get-StartApps."""
    global _START_APPS_CACHE
    if _START_APPS_CACHE is not None and not refresh:
        return _START_APPS_CACHE

    import json

    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return []
    try:
        raw = json.loads(res.stdout)
        items = raw if isinstance(raw, list) else [raw]
        apps = [
            {"name": str(item.get("Name", "")).strip(), "app_id": str(item.get("AppID", "")).strip()}
            for item in items
            if item.get("Name") and item.get("AppID")
        ]
        _START_APPS_CACHE = sorted(apps, key=lambda a: a["name"].lower())
        return _START_APPS_CACHE
    except Exception:
        return []


@tool
def list_apps(filter_text: str = "") -> str:
    """List installed applications on this laptop (optionally filtered by name)."""
    apps = list_installed_apps()
    q = filter_text.strip().lower()
    if q:
        apps = [a for a in apps if q in a["name"].lower()]
    if not apps:
        return f"No installed apps found matching '{filter_text}'."
    return "\n".join(f"- {a['name']}" for a in apps)


def _launch_steam(exe: str, app_args: str = "") -> str:
    """Launch Steam visibly, recovering if a headless tray/login Steam instance ignores launches."""
    if app_args.strip():
        proc = subprocess.Popen([exe, *shlex.split(app_args)])
        return f"Launched Steam (PID {proc.pid})."

    import ctypes
    import json
    import time

    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-Process -Name steam -ErrorAction SilentlyContinue | Select-Object Id,MainWindowHandle | ConvertTo-Json -Compress"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    procs: list[dict] = []
    if res.returncode == 0 and res.stdout.strip():
        raw = json.loads(res.stdout)
        procs = raw if isinstance(raw, list) else [raw]

    visible_hwnd = next((int(p["MainWindowHandle"]) for p in procs if int(p.get("MainWindowHandle") or 0) != 0), 0)
    if visible_hwnd:
        try:
            u32 = ctypes.windll.user32
            u32.ShowWindow(visible_hwnd, 9)
            u32.SetForegroundWindow(visible_hwnd)
        except Exception:
            pass
        proc = subprocess.Popen([exe, "steam://open/main"])
        return f"Brought Steam to foreground (PID {proc.pid})."

    if procs:
        # Existing tray/WaitingForCredentials Steam has no visible window and ignores new launches; restart cleanly.
        subprocess.run([exe, "-shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
        deadline = time.time() + 2.5
        while time.time() < deadline:
            chk = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-Process -Name steam -ErrorAction SilentlyContinue).Count"], capture_output=True, text=True, timeout=3)
            if not chk.stdout.strip() or chk.stdout.strip() == "0":
                break
            time.sleep(0.25)
        subprocess.run(["taskkill", "/F", "/IM", "steam.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["taskkill", "/F", "/IM", "steamwebhelper.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(0.4)

    proc = subprocess.Popen([exe])
    return f"Opened Steam (PID {proc.pid})."


@tool
def ultron(app_name: str, app_args: str = "") -> str:
    """Launch any installed app on the laptop, executable, URI, or file (e.g., 'Spotify', 'Chrome', 'Antigravity', 'notepad')."""
    raw = app_name.strip()
    if not raw:
        return "Error: app_name cannot be empty."
    cleaned = re.sub(r"\b(app|application|software|program)\b", "", raw, flags=re.IGNORECASE).strip()
    raw_query = cleaned or raw

    target = APP_ALIASES.get(raw_query.lower(), raw_query)
    exe = shutil.which(target)
    if exe is None and Path(target).exists():
        exe = str(Path(target).resolve())

    try:
        if exe:
            if Path(exe).name.lower() == "steam.exe":
                return _launch_steam(exe, app_args)
            cmd = [exe, *shlex.split(app_args)] if app_args.strip() else [exe]
            proc = subprocess.Popen(cmd)
            return f"Launched '{raw}' (PID {proc.pid})."

        if "://" in target or target.endswith(":"):
            os.startfile(target)  # type: ignore[attr-defined]
            return f"Opened '{raw}'."

        apps = list_installed_apps()
        q = raw_query.lower()
        match = (
            next((a for a in apps if a["name"].lower() == q), None)
            or next((a for a in apps if a["name"].lower().startswith(q)), None)
            or next((a for a in apps if q in a["name"].lower()), None)
        )
        if match:
            app_id = match["app_id"]
            resolved_exe = _resolve_appid_exe(app_id)
            if resolved_exe:
                proc = subprocess.Popen([resolved_exe])
                return f"Launched '{match['name']}' (PID {proc.pid})."
            if "://" in app_id:
                os.startfile(app_id)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
            return f"Launched '{match['name']}'."

        if not app_args.strip():
            os.startfile(target)  # type: ignore[attr-defined]
            return f"Opened '{raw}'."
        return f"Error: Application '{raw}' not found."
    except Exception as exc:
        return f"Error launching '{raw}': {exc}"


@tool
def capture_screen(filename: str = "screenshot.png") -> str:
    """Capture the current Windows screen and save it inside the workspace."""
    from PIL import ImageGrab

    target = _resolve_safe_path(filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        img = ImageGrab.grab()
        img.save(target)
        return f"Saved screenshot to {target}"
    except Exception as exc:
        return f"Error capturing screen (headless or locked session): {exc}"


@tool
def get_clipboard() -> str:
    """Read the current text from the Windows clipboard."""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if res.returncode != 0:
        return f"Error reading clipboard: {res.stderr.strip()}"
    return res.stdout.strip() or "(clipboard is empty)"


@tool
def set_clipboard(text: str) -> str:
    """Copy text to the Windows clipboard."""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "$input | Set-Clipboard"],
        input=text,
        capture_output=True,
        text=True,
        timeout=5,
    )
    if res.returncode != 0:
        return f"Error writing clipboard: {res.stderr.strip()}"
    return "Copied text to clipboard."


@tool
def run_command(command: str, timeout: int = 30) -> str:
    """Run a shell command inside the workspace with a timeout."""
    try:
        res = subprocess.run(
            command,
            shell=True,
            cwd=str(WORKSPACE_DIR),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = (res.stdout or "") + (res.stderr or "")
        out = out.strip() or "(no output)"
        return f"Exit code {res.returncode}:\n{out[:4000]}"
    except subprocess.TimeoutExpired:
        return f"Error: Command timed out after {timeout}s."
    except Exception as exc:
        return f"Error running command: {exc}"


@tool
def get_system_info() -> str:
    """Return local Windows host info, disk free space, and WSL Mirage service status."""
    from mirage_wrapper import get_mirage_status

    usage = shutil.disk_usage(WORKSPACE_DIR)
    free_gb = usage.free / (1024**3)
    total_gb = usage.total / (1024**3)
    mirage = get_mirage_status()
    return (
        f"OS: {platform.system()} {platform.release()} ({platform.machine()})\n"
        f"Python: {platform.python_version()}\n"
        f"Workspace: {WORKSPACE_DIR}\n"
        f"Disk Free: {free_gb:.1f} GB / {total_gb:.1f} GB\n"
        f"Mirage WSL Service: {mirage.get('status')} ({mirage.get('url')})"
    )


_VK_MAP = {
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "windows": 0x5B,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "f4": 0x73,
    "f5": 0x74,
}


def _get_screen_size() -> tuple[int, int]:
    import ctypes

    user32 = ctypes.windll.user32
    return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))


def _mouse_click(x: int, y: int, button: str = "left", double_click: bool = False) -> None:
    import ctypes
    import time

    user32 = ctypes.windll.user32
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.05)
    btn = button.lower().strip()
    down_flag, up_flag = (0x0008, 0x0010) if btn == "right" else (0x0002, 0x0004)
    clicks = 2 if double_click else 1
    for _ in range(clicks):
        user32.mouse_event(down_flag, 0, 0, 0, 0)
        user32.mouse_event(up_flag, 0, 0, 0, 0)
        time.sleep(0.04)


@tool
def click_at(x: int, y: int, button: str = "left", double_click: bool = False) -> str:
    """Click the mouse at screen pixel coordinates (x, y)."""
    try:
        _mouse_click(x, y, button=button, double_click=double_click)
        return f"Clicked {button} at ({x}, {y}){' (double)' if double_click else ''}."
    except Exception as exc:
        return f"Error clicking at ({x}, {y}): {exc}"


def _vlm_find_coords(shot_path: Path, query: str, width: int, height: int) -> tuple[int, int] | None:
    """Fallback visual grounding using local Ollama multimodal model (gemma4:latest)."""
    import json
    import ollama

    vlm_model = os.environ.get("ULTRON_VLM_MODEL", "gemma4:latest")
    prompt = (
        f"Locate the UI element '{query}' in this screenshot. "
        'Reply ONLY with JSON in normalized 0-1000 coordinates: {"x": 500, "y": 500} '
        'or {"found": false} if not visible.'
    )
    try:
        resp = ollama.chat(
            model=vlm_model,
            messages=[{"role": "user", "content": prompt, "images": [str(shot_path)]}],
        )
        content = resp["message"]["content"] if isinstance(resp, dict) else resp.message.content
        match = re.search(r"\{[^}]+\}", content)
        if not match:
            return None
        data = json.loads(match.group(0))
        if data.get("found") is False or "x" not in data or "y" not in data:
            return None
        nx, ny = float(data["x"]), float(data["y"])
        if nx <= 1000 and ny <= 1000:
            return int(nx / 1000.0 * width), int(ny / 1000.0 * height)
        return int(nx), int(ny)
    except Exception:
        return None


@tool
def mirage_find_element(query: str) -> str:
    """Capture the screen and use Mirage (with Ollama VLM fallback) to find a UI button, label, or object matching `query`."""
    from PIL import Image
    from mirage_wrapper import MirageWrapper

    cap = capture_screen.invoke({"filename": "screenshot.png"})
    shot = WORKSPACE_DIR / "screenshot.png"
    if cap.startswith("Error") and not shot.exists():
        return cap

    try:
        with Image.open(shot) as im:
            w, h = im.size
        res = MirageWrapper(use_wsl=True).describe("screenshot.png")
    except Exception as exc:
        return f"Error running Mirage: {exc}"

    q = query.strip().lower()
    matches: list[str] = []
    for t in res.get("text", []):
        txt = str(t.get("string", "")).strip()
        bbox = t.get("bbox")
        if txt and isinstance(bbox, list) and len(bbox) == 4 and (not q or q in txt.lower()):
            px = int((bbox[0] + bbox[2]) / 2000 * w)
            py = int((bbox[1] + bbox[3]) / 2000 * h)
            matches.append(f"[TEXT] '{txt}' -> ({px}, {py}) bbox={bbox}")

    for o in res.get("objects", []):
        name = str(o.get("name", "")).strip()
        bbox = o.get("bbox")
        if name and isinstance(bbox, list) and len(bbox) == 4 and (not q or q in name.lower()):
            px = int((bbox[0] + bbox[2]) / 2000 * w)
            py = int((bbox[1] + bbox[3]) / 2000 * h)
            matches.append(f"[OBJ] '{name}' ({o.get('position', '')}) -> ({px}, {py}) bbox={bbox}")

    if not matches and q:
        coords = _vlm_find_coords(shot, query, w, h)
        if coords:
            matches.append(f"[VLM] '{query}' -> ({coords[0]}, {coords[1]})")

    if not matches:
        return f"No UI element matching '{query}' found on screen ({w}x{h})."
    return "\n".join(matches[:20])


@tool
def mirage_click_target(target_description: str, button: str = "left", double_click: bool = False) -> str:
    """Capture the screen, locate a UI button or text matching `target_description` with Mirage (or VLM fallback), and click it."""
    from PIL import Image
    from mirage_wrapper import MirageWrapper

    cap = capture_screen.invoke({"filename": "screenshot.png"})
    shot = WORKSPACE_DIR / "screenshot.png"
    if cap.startswith("Error") and not shot.exists():
        return cap

    try:
        with Image.open(shot) as im:
            w, h = im.size
        res = MirageWrapper(use_wsl=True).describe("screenshot.png")
    except Exception as exc:
        return f"Error running Mirage: {exc}"

    q = target_description.strip().lower()
    candidates: list[tuple[int, str, list[int]]] = []
    for t in res.get("text", []):
        txt = str(t.get("string", "")).strip()
        bbox = t.get("bbox")
        if txt and isinstance(bbox, list) and len(bbox) == 4 and q in txt.lower():
            rank = 0 if txt.lower() == q else 1
            candidates.append((rank, f"text '{txt}'", bbox))
    for o in res.get("objects", []):
        name = str(o.get("name", "")).strip()
        bbox = o.get("bbox")
        if name and isinstance(bbox, list) and len(bbox) == 4 and q in name.lower():
            rank = 2 if name.lower() == q else 3
            candidates.append((rank, f"object '{name}'", bbox))

    if candidates:
        candidates.sort(key=lambda item: item[0])
        _, label, bbox = candidates[0]
        px = int((bbox[0] + bbox[2]) / 2000 * w)
        py = int((bbox[1] + bbox[3]) / 2000 * h)
        _mouse_click(px, py, button=button, double_click=double_click)
        return f"Found {label} and clicked {button} at ({px}, {py})."

    coords = _vlm_find_coords(shot, target_description, w, h)
    if coords:
        _mouse_click(coords[0], coords[1], button=button, double_click=double_click)
        return f"Found '{target_description}' via VLM and clicked {button} at ({coords[0]}, {coords[1]})."

    return f"Could not find '{target_description}' on screen."


@tool
def type_text(text: str, press_enter: bool = False) -> str:
    """Type text into the currently focused window using Windows keyboard events."""
    import ctypes
    import time

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_uint),
            ("time", ctypes.c_uint),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", ctypes.c_uint), ("union", INPUT_UNION)]

    user32 = ctypes.windll.user32
    KEYEVENTF_UNICODE = 0x0004
    KEYEVENTF_KEYUP = 0x0002

    for ch in text:
        code = ord(ch)
        down = INPUT(type=1, union=INPUT_UNION(ki=KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE)))
        up = INPUT(type=1, union=INPUT_UNION(ki=KEYBDINPUT(wVk=0, wScan=code, dwFlags=KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)))
        user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
        user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))
        time.sleep(0.005)

    if press_enter:
        user32.keybd_event(0x0D, 0, 0, 0)
        user32.keybd_event(0x0D, 0, 0x0002, 0)
    return f"Typed {len(text)} characters{' and pressed Enter' if press_enter else ''}."


@tool
def press_hotkey(keys: str) -> str:
    """Press a key or keyboard shortcut (e.g., 'enter', 'ctrl+c', 'alt+tab', 'win')."""
    import ctypes
    import time

    user32 = ctypes.windll.user32
    parts = [k.strip().lower() for k in keys.split("+") if k.strip()]
    vks: list[int] = []
    for p in parts:
        if p in _VK_MAP:
            vks.append(_VK_MAP[p])
        elif len(p) == 1 and p.isalnum():
            vks.append(ord(p.upper()))
        else:
            return f"Unknown key '{p}' in '{keys}'."

    for vk in vks:
        user32.keybd_event(vk, 0, 0, 0)
        time.sleep(0.02)
    for vk in reversed(vks):
        user32.keybd_event(vk, 0, 0x0002, 0)
        time.sleep(0.02)
    return f"Pressed '{keys}'."


@tool
def scroll_screen(clicks: int = -3) -> str:
    """Scroll the mouse wheel vertically (positive = up, negative = down)."""
    import ctypes

    ctypes.windll.user32.mouse_event(0x0800, 0, 0, int(clicks * 120), 0)
    return f"Scrolled {clicks} clicks."


@tool
def dictate_anywhere(duration: float = 4.0) -> str:
    """Handy-style offline voice dictation: listen from mic and paste transcribed text into the active window."""
    from voice import dictate_to_active_window

    try:
        text = dictate_to_active_window(duration=duration)
        if not text:
            return "No speech detected to dictate."
        return f"Dictated and pasted: {text}"
    except Exception as exc:
        return f"Dictation error: {exc}"


FILE_TOOLS = [
    list_files,
    read_file,
    write_file,
    search_files,
    delete_file,
    get_current_time,
    web_search,
    list_apps,
    ultron,
    capture_screen,
    get_clipboard,
    set_clipboard,
    run_command,
    get_system_info,
    click_at,
    mirage_find_element,
    mirage_click_target,
    type_text,
    press_hotkey,
    scroll_screen,
    dictate_anywhere,
]
