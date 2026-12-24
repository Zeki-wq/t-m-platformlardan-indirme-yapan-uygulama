# -*- coding: utf-8 -*-
"""Chester Download Manager - masaüstü uygulaması.

Flask sunucusunu arka planda çalıştırır, arayüzü pywebview (Edge WebView2)
penceresinde açar. Pencere kapatıldığında sistem tepsisine küçülerek arka
planda çalışmaya devam eder.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

WINDOW_TITLE = "Chester Download Manager"
TEST_MODE = os.environ.get("CROW_TEST") == "1" or os.environ.get("INDIRICI_TEST") == "1"
START_IN_TRAY = "--tray" in sys.argv[1:]


def resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


def log_path() -> Path:
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent
    return base / "crow-hata.log"


def log_exception() -> None:
    try:
        with log_path().open("a", encoding="utf-8") as handle:
            handle.write(time.strftime("[%Y-%m-%d %H:%M:%S]\n"))
            handle.write(traceback.format_exc())
            handle.write("\n")
    except Exception:
        pass


def show_error(message: str) -> None:
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, WINDOW_TITLE, 0x10)
    except Exception:
        print(message)


def serve(app, port: int) -> None:
    app.run(host="127.0.0.1", port=port, debug=False, threaded=True, use_reloader=False)


def try_focus_existing(port: int) -> bool:
    """Zaten canlı penceresi olan bir Chester örneği varsa öne getirir ve True döndürür."""
    try:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/focus",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=0.8) as resp:
            if resp.status != 200:
                return False
            body = json.loads(resp.read().decode("utf-8", errors="replace") or "{}")
            return bool(body.get("has_window"))
    except Exception:
        return False


def wait_for_server(url: str, timeout: float = 25.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/status", timeout=1.5) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def keep_alive(url: str) -> None:
    """Pencere açılamazsa tarayıcıya düş ve sunucuyu ayakta tut."""
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass


def main() -> None:
    default_port = int(os.environ.get("PORT", "8765"))
    if not TEST_MODE and not START_IN_TRAY and try_focus_existing(default_port):
        return

    try:
        import app as app_module
        from app import app, pick_port
    except Exception:
        log_exception()
        show_error(
            "Uygulama modülleri yüklenemedi. Uygulamayı yeniden kurmayı dene.\n\n"
            "Ayrıntı: crow-hata.log"
        )
        return

    port = pick_port(default_port)
    url = f"http://127.0.0.1:{port}"
    threading.Thread(target=serve, args=(app, port), daemon=True, name="sunucu").start()

    if not wait_for_server(url):
        show_error("Sunucu başlatılamadı. Ayrıntı için crow-hata.log dosyasına bak.")
        return

    try:
        import webview
    except Exception:
        log_exception()
        keep_alive(url)
        return

    state = {
        "quitting": False,
        "tray_ready": False,
        "notify": None,
        "form": None,
        "action_type": None,
        "window_state_normal": None,
    }

    try:
        window = webview.create_window(
            WINDOW_TITLE,
            url,
            width=1140,
            height=830,
            min_size=(420, 600),
            background_color="#0a0c10",
            hidden=TEST_MODE or START_IN_TRAY,
        )

        def invoke_ui(fn) -> bool:
            form = state["form"]
            action_t = state["action_type"]
            if form is None or action_t is None:
                return False
            try:
                if form.IsDisposed:
                    return False
                if form.InvokeRequired:
                    form.BeginInvoke(action_t(fn))
                else:
                    fn()
                return True
            except Exception:
                return False

        def focus_window() -> None:
            def _do_show() -> None:
                form = state["form"]
                if form is None or form.IsDisposed:
                    return
                form.ShowInTaskbar = True
                form.Show()
                if state["window_state_normal"] is not None:
                    form.WindowState = state["window_state_normal"]
                form.BringToFront()
                form.Activate()
                # Başka uygulama odaktayken pencereyi güvenle öne çıkar.
                prev_top = form.TopMost
                form.TopMost = True
                form.TopMost = prev_top

            if not invoke_ui(_do_show):
                try:
                    window.show()
                    window.restore()
                except Exception:
                    pass

        def hide_to_tray() -> None:
            def _do_hide() -> None:
                form = state["form"]
                if form is None or form.IsDisposed:
                    return
                form.Hide()

            invoke_ui(_do_hide)

        def open_folder() -> None:
            try:
                folder = app_module.get_download_dir()
                if sys.platform == "win32":
                    os.startfile(str(folder))  # type: ignore[attr-defined]
            except Exception:
                pass

        def dispose_tray() -> None:
            notify = state["notify"]
            state["notify"] = None
            state["tray_ready"] = False
            if notify is not None:
                try:
                    notify.Visible = False
                    notify.Dispose()
                except Exception:
                    pass

        def exit_app() -> None:
            state["quitting"] = True
            app_module.WINDOW_ALIVE = False

            def _do_close() -> None:
                dispose_tray()
                form = state["form"]
                if form is not None and not form.IsDisposed:
                    form.Close()

            invoke_ui(_do_close)

            def _force_exit() -> None:
                dispose_tray()
                os._exit(0)

            threading.Timer(0.6, _force_exit).start()

        def pick_folder(initial: str) -> str:
            folder_mode = getattr(
                getattr(webview, "FileDialog", None),
                "FOLDER",
                getattr(webview, "FOLDER_DIALOG", 20),
            )
            result = window.create_file_dialog(folder_mode, directory=initial or "")
            if isinstance(result, (list, tuple)) and result:
                return str(result[0] or "")
            if isinstance(result, str):
                return result
            return ""

        def attach_winforms_tray() -> None:
            """Chester'in kendi WinForms STA arayüz thread'inde tepsi ikonu ve kapanış kancasını kurar."""
            if sys.platform != "win32":
                return
            try:
                import webview.platforms.winforms as wf
                from System import Action
                from System.Drawing import Icon, SystemIcons
                from System.Windows.Forms import (
                    ContextMenuStrip,
                    FormWindowState,
                    MouseButtons,
                    NotifyIcon,
                )

                # BrowserForm oluşana kadar kısa bekleme
                form = None
                for _ in range(40):
                    form = wf.BrowserView.instances.get(window.uid)
                    if form is not None and form.IsHandleCreated:
                        break
                    time.sleep(0.05)
                if form is None:
                    return

                state["form"] = form
                state["action_type"] = Action
                state["window_state_normal"] = FormWindowState.Normal

                def _setup_on_ui() -> None:
                    try:
                        ico_path = resource_root() / "assets" / "crow.ico"
                        app_icon = (
                            Icon(str(ico_path))
                            if ico_path.is_file()
                            else SystemIcons.Application
                        )
                        try:
                            form.Icon = app_icon
                        except Exception:
                            pass

                        if not TEST_MODE:
                            notify = NotifyIcon()
                            notify.Icon = app_icon
                            notify.Text = WINDOW_TITLE
                            notify.Visible = True

                            menu = ContextMenuStrip()
                            item_open = menu.Items.Add("Chester'ı Aç")
                            item_open.Click += lambda _s, _e: focus_window()
                            item_folder = menu.Items.Add("İndirme Klasörünü Aç")
                            item_folder.Click += lambda _s, _e: open_folder()
                            menu.Items.Add("-")
                            item_quit = menu.Items.Add("Çıkış")
                            item_quit.Click += lambda _s, _e: exit_app()

                            notify.ContextMenuStrip = menu
                            notify.DoubleClick += lambda _s, _e: focus_window()

                            def _on_mouse_click(_s, e) -> None:
                                if e.Button == MouseButtons.Left:
                                    focus_window()

                            notify.MouseClick += _on_mouse_click
                            state["notify"] = notify
                            state["tray_ready"] = True

                            if START_IN_TRAY:
                                form.Hide()
                    except Exception:
                        log_exception()

                form.BeginInvoke(Action(_setup_on_ui))
            except Exception:
                log_exception()

        def on_closing():
            if TEST_MODE or state["quitting"] or not state["tray_ready"]:
                dispose_tray()
                return True
            hide_to_tray()
            return False

        window.events.closing += on_closing

        def on_webview_ready() -> None:
            app_module.WINDOW_ALIVE = True
            app_module.FOCUS_CALLBACK = focus_window
            app_module.QUIT_CALLBACK = exit_app
            app_module.PICK_FOLDER_CALLBACK = pick_folder
            attach_winforms_tray()
            if TEST_MODE:
                time.sleep(3.5)
                exit_app()

        webview.start(on_webview_ready)
        dispose_tray()
        app_module.WINDOW_ALIVE = False
    except Exception:
        dispose_tray()
        try:
            app_module.WINDOW_ALIVE = False
            app_module.FOCUS_CALLBACK = None
            app_module.PICK_FOLDER_CALLBACK = None
        except Exception:
            pass
        log_exception()
        show_error(
            "Masaüstü penceresi açılamadı, uygulama tarayıcıda açılıyor.\n\n"
            "Ayrıntı: crow-hata.log"
        )
        keep_alive(url)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_exception()
        show_error("Chester Download Manager başlatılamadı. Ayrıntı: crow-hata.log")
        raise
