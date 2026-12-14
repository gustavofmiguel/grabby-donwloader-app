"""Native window colors, rounded corners and resize integration."""
import ctypes
from ctypes import wintypes
import os


class WindowStyle:
    def __init__(self, window):
        self.window = window

    def apply(self, appearance):
        if os.name != 'nt' or self.window.native is None:
            return
        import System

        def update():
            from System.Drawing import Color
            form = self.window.native
            form.TopMost = appearance['always_on_top']
            hwnd = wintypes.HWND(form.Handle.ToInt64())
            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

            def attr(number, value):
                val = ctypes.c_int(value)
                return dwm.DwmSetWindowAttribute(hwnd, number, ctypes.byref(val), ctypes.sizeof(val))

            attr(20, int(appearance['mode'] == 'dark'))
            attr(33, 2)  # Uniform DWM rounded corners.
            form.BackColor = Color.FromArgb(
                *[int(appearance['background'][i:i+2], 16) for i in (1, 3, 5)])
            self._round()

        self.window.native.Invoke(System.Action(update))

    def _round(self):
        # A native region clips all four corners identically, including WebView2.
        from System.Drawing import Region
        from System.Drawing.Drawing2D import GraphicsPath
        from System.Windows.Forms import FormWindowState
        form = self.window.native
        old = form.Region
        if form.WindowState == FormWindowState.Maximized:
            form.Region = None
        else:
            width, height = form.Width, form.Height
            diameter = int(40 * form.DeviceDpi / 96)
            path = GraphicsPath()
            for x, y, angle in [(0, 0, 180), (width-diameter, 0, 270),
                                 (width-diameter, height-diameter, 0), (0, height-diameter, 90)]:
                path.AddArc(x, y, diameter, diameter, angle, 90)
            path.CloseFigure()
            form.Region = Region(path)
            path.Dispose()
        if old is not None:
            old.Dispose()

    def resized(self, *args):
        if self.window.native:
            import System
            self.window.native.Invoke(System.Action(self._round))

    def resize_edge(self, edge):
        edges = {'w': 10, 'e': 11, 'n': 12, 'nw': 13, 'ne': 14, 's': 15, 'sw': 16, 'se': 17}
        if edge not in edges or os.name != 'nt':
            return
        import System

        def resize():
            user = ctypes.windll.user32
            user.ReleaseCapture()
            user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            user.SendMessageW(wintypes.HWND(self.window.native.Handle.ToInt64()), 0xA1, edges[edge], 0)

        self.window.native.Invoke(System.Action(resize))
