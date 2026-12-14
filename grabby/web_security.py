"""Keep the Python bridge attached only to the local document."""
import webbrowser
from urllib.parse import urlsplit


def local_document(uri):
    return str(uri).split('#', 1)[0] == 'about:blank'


def external_link(uri):
    parsed = urlsplit(str(uri))
    return parsed.scheme in ('https', 'http') and bool(parsed.hostname) and not parsed.username and not parsed.password


def install(window):
    import System
    def bind():
        if hasattr(window, '_security_handlers'):
            return
        browser = window.native.browser
        core = browser.webview.CoreWebView2
        core.Settings.AreDefaultContextMenusEnabled = False
        def navigation(sender, event):
            # Once the trusted document is loaded, no replacement is allowed.
            event.Cancel = True
        def popup(sender, event):
            event.Handled = True
            uri = str(event.Uri)
            if external_link(uri):
                webbrowser.open(uri)
        core.NavigationStarting += navigation
        core.FrameNavigationStarting += navigation
        core.NewWindowRequested -= browser.on_new_window_request
        core.NewWindowRequested += popup
        window._security_handlers = (navigation, popup)
    window.native.Invoke(System.Action(bind))
