"""Playwright + Microsoft Edge DOM-grounded web navigator tools for Ultron."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from typing import Any, Callable, TypeVar

from langchain_core.tools import tool

T = TypeVar("T")

_PW_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ultron-playwright")
_PW: Any = None
_BROWSER: Any = None
_PAGE: Any = None

_EXTRACT_DOM_JS = r"""
() => {
  const selectors = 'a[href], button, input, textarea, select, [role="button"], [role="link"], [role="menuitem"], [tabindex]:not([tabindex="-1"])';
  document.querySelectorAll('[data-ultron-id]').forEach(el => el.removeAttribute('data-ultron-id'));
  const els = Array.from(document.querySelectorAll(selectors));
  const items = [];
  let idx = 1;
  for (const el of els) {
    const rect = el.getBoundingClientRect();
    const style = window.getComputedStyle(el);
    if (rect.width < 4 || rect.height < 4 || style.visibility === 'hidden' || style.display === 'none') continue;
    if (rect.bottom < 0 || rect.top > window.innerHeight * 1.5) continue;
    const tag = el.tagName.toLowerCase();
    const role = el.getAttribute('role') || '';
    const type = el.getAttribute('type') || '';
    const label = (
      el.innerText ||
      el.getAttribute('aria-label') ||
      el.getAttribute('placeholder') ||
      el.getAttribute('title') ||
      el.getAttribute('name') ||
      el.value ||
      ''
    ).replace(/\s+/g, ' ').trim().slice(0, 70);
    if (!label && tag !== 'input' && tag !== 'textarea' && tag !== 'select') continue;
    el.setAttribute('data-ultron-id', String(idx));
    const kind = type ? `${tag}[${type}]` : (role ? `${tag}[${role}]` : tag);
    items.push(`[${idx}] <${kind}> ${label || '(unnamed)'}`);
    idx++;
    if (idx > 45) break;
  }
  const text = (document.body?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 900);
  return { title: document.title, url: location.href, items, text };
}
"""


def _run_on_pw_thread(fn: Callable[[], T]) -> T:
    return _PW_EXECUTOR.submit(fn).result(timeout=45)


def _ensure_page() -> Any:
    global _PW, _BROWSER, _PAGE
    from playwright.sync_api import sync_playwright

    if _PAGE is not None and not _PAGE.is_closed():
        return _PAGE

    if _PW is None:
        _PW = sync_playwright().start()

    headless = os.environ.get("ULTRON_BROWSER_HEADLESS", "0") == "1"
    if _BROWSER is None or not _BROWSER.is_connected():
        for channel, hl in [("msedge", headless), ("chrome", headless), ("msedge", True)]:
            try:
                _BROWSER = _PW.chromium.launch(channel=channel, headless=hl)
                break
            except Exception:
                continue
        if _BROWSER is None:
            raise RuntimeError("Could not launch Edge or Chrome via Playwright.")

    context = _BROWSER.contexts[0] if _BROWSER.contexts else _BROWSER.new_context(viewport={"width": 1280, "height": 860})
    _PAGE = context.new_page()
    _PAGE.set_default_timeout(12000)
    return _PAGE


def _format_snapshot(page: Any) -> str:
    snap = page.evaluate(_EXTRACT_DOM_JS)
    items_str = "\n".join(snap.get("items", [])) or "(no visible interactive elements)"
    return (
        f"URL: {snap.get('url')}\n"
        f"Title: {snap.get('title')}\n\n"
        f"Interactive Elements:\n{items_str}\n\n"
        f"Visible Text:\n{snap.get('text', '')}"
    )


@tool
def web_open(url: str) -> str:
    """Open a website URL in Microsoft Edge via Playwright and list interactive elements with numeric IDs."""
    target = url.strip()
    if not target:
        return "Error: url cannot be empty."
    if not target.startswith(("http://", "https://")):
        target = "https://" + target

    def _task() -> str:
        page = _ensure_page()
        page.goto(target, wait_until="domcontentloaded", timeout=20000)
        page.wait_for_timeout(700)
        return _format_snapshot(page)

    try:
        return _run_on_pw_thread(_task)
    except Exception as exc:
        return f"Error opening '{target}': {exc}"


@tool
def web_inspect() -> str:
    """Inspect the current Playwright browser page and return its URL, interactive element IDs, and visible text."""
    try:
        return _run_on_pw_thread(lambda: _format_snapshot(_ensure_page()))
    except Exception as exc:
        return f"Error inspecting page: {exc}"


@tool
def web_click(element_id: int) -> str:
    """Click an interactive element by its numeric `[id]` from web_open / web_inspect."""
    def _task() -> str:
        page = _ensure_page()
        loc = page.locator(f'[data-ultron-id="{int(element_id)}"]').first
        if loc.count() == 0:
            return f"Element [{element_id}] not found on current page. Call web_inspect to refresh IDs."
        loc.scroll_into_view_if_needed()
        loc.click()
        page.wait_for_timeout(900)
        return _format_snapshot(page)

    try:
        return _run_on_pw_thread(_task)
    except Exception as exc:
        return f"Error clicking [{element_id}]: {exc}"


@tool
def web_type(element_id: int, text: str, press_enter: bool = True) -> str:
    """Type or fill text into an input/textarea element `[id]` and optionally press Enter."""
    def _task() -> str:
        page = _ensure_page()
        loc = page.locator(f'[data-ultron-id="{int(element_id)}"]').first
        if loc.count() == 0:
            return f"Element [{element_id}] not found on current page. Call web_inspect to refresh IDs."
        loc.scroll_into_view_if_needed()
        loc.fill(text)
        if press_enter:
            loc.press("Enter")
            page.wait_for_timeout(1100)
        else:
            page.wait_for_timeout(300)
        return _format_snapshot(page)

    try:
        return _run_on_pw_thread(_task)
    except Exception as exc:
        return f"Error typing into [{element_id}]: {exc}"


@tool
def web_scroll(direction: str = "down", pixels: int = 600) -> str:
    """Scroll the current browser page 'up' or 'down' and return updated interactive elements."""
    delta = -abs(int(pixels)) if direction.lower().strip() == "up" else abs(int(pixels))

    def _task() -> str:
        page = _ensure_page()
        page.mouse.wheel(0, delta)
        page.wait_for_timeout(500)
        return _format_snapshot(page)

    try:
        return _run_on_pw_thread(_task)
    except Exception as exc:
        return f"Error scrolling: {exc}"


@tool
def web_close() -> str:
    """Close the Playwright browser navigation session."""
    def _task() -> str:
        global _PW, _BROWSER, _PAGE
        try:
            if _BROWSER is not None:
                _BROWSER.close()
            if _PW is not None:
                _PW.stop()
        except Exception:
            pass
        _PAGE = None
        _BROWSER = None
        _PW = None
        return "Closed web navigator session."

    return _run_on_pw_thread(_task)


WEB_NAV_TOOLS = [web_open, web_inspect, web_click, web_type, web_scroll, web_close]
