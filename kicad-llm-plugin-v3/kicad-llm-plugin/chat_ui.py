# -*- coding: utf-8 -*-
"""
KiCad AI sohbet paneli — görsel bileşenler ve uyumlu yerleşim.

* Palet KiCad'in lacivert tuvaline uyumlu (cyan -> mor -> pembe vurgu).
* Tüm ölçüler FromDIP ile (yüksek DPI / ölçekleme uyumlu).
* DockController paneyi KiCad'in AUI düzenine ekler; AUI yoksa pencere
  geometrisini izleyip (zamanlayıcı + EVT_SIZE) tuval ile mesaj/durum
  çubuğunun ARASINA yerleştirir — alttaki hiçbir alana binmez.
"""

import re

import wx

try:
    import wx.aui as aui
except Exception:  # pragma: no cover
    aui = None

PANE_NAME = "MerhabaLLMChat"


# ----------------------------------------------------------------------------
# Palet
# ----------------------------------------------------------------------------
class T:
    BG = wx.Colour(10, 23, 48)
    BAR = wx.Colour(12, 27, 56)
    SIDE = wx.Colour(11, 26, 54)
    CARD = wx.Colour(15, 32, 64)
    INPUT_BG = wx.Colour(15, 32, 64)
    LINE = wx.Colour(28, 53, 96)
    LINE_SOFT = wx.Colour(21, 41, 79)
    LINE_STRONG = wx.Colour(38, 68, 122)
    FOCUS = wx.Colour(47, 91, 168)

    TEXT = wx.Colour(230, 238, 255)
    TEXT_BODY = wx.Colour(220, 231, 255)
    TEXT_2 = wx.Colour(157, 177, 214)
    TEXT_3 = wx.Colour(126, 148, 188)

    CYAN = wx.Colour(45, 212, 240)
    VIOLET = wx.Colour(139, 124, 255)
    PINK = wx.Colour(255, 95, 184)
    GREEN = wx.Colour(52, 211, 153)
    GREEN_DK = wx.Colour(16, 185, 129)
    AMBER = wx.Colour(251, 191, 36)
    RED = wx.Colour(251, 113, 133)

    USER_A = wx.Colour(27, 58, 122)
    USER_B = wx.Colour(53, 41, 140)
    USER_LINE = wx.Colour(75, 95, 208)
    ERR_BG = wx.Colour(42, 18, 36)
    ERR_LINE = wx.Colour(122, 46, 82)
    ERR_TEXT = wx.Colour(255, 211, 222)
    INK = wx.Colour(6, 18, 43)


def ui_font(size=10, bold=False, mono=False):
    face = "Consolas" if mono else "Segoe UI"
    return wx.Font(
        size,
        wx.FONTFAMILY_MODERN if mono else wx.FONTFAMILY_SWISS,
        wx.FONTSTYLE_NORMAL,
        wx.FONTWEIGHT_BOLD if bold else wx.FONTWEIGHT_NORMAL,
        False,
        face,
    )


def _gc(dc):
    return wx.GraphicsContext.Create(dc)


def _clean_status(text):
    return re.sub(r"^[^\w]+", "", text or "").strip()


class GradientLine(wx.Panel):
    """Panelin üstündeki ince cyan -> mor -> pembe vurgu çizgisi."""

    def __init__(self, parent, height=2):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetMinSize(wx.Size(-1, self.FromDIP(height)))
        self.Bind(wx.EVT_PAINT, self._paint)

    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        stops = wx.GraphicsGradientStops(T.CYAN, T.PINK)
        stops.Add(T.VIOLET, 0.55)
        br = gc.CreateLinearGradientBrush(0, 0, w, 0, stops)
        gc.SetBrush(br)
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRectangle(0, 0, w, h)


# ----------------------------------------------------------------------------
# Düğme (gradient / hayalet / başarı), isteğe bağlı alt başlıklı
# ----------------------------------------------------------------------------
class Pill(wx.Control):
    def __init__(self, parent, label, kind="ghost", sub="", radius=10, size=(-1, 32), bold=True):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.label, self.sub, self.kind, self.radius = label, sub, kind, radius
        self._bold = bold
        self._hover = self._down = False
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetFont(ui_font(9, bold))
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND))
        self._fixed = size
        self.SetMinSize(self._best())
        for ev, fn in (
            (wx.EVT_PAINT, self._paint),
            (wx.EVT_ENTER_WINDOW, lambda e: self._set(hover=True)),
            (wx.EVT_LEAVE_WINDOW, lambda e: self._set(hover=False, down=False)),
            (wx.EVT_LEFT_DOWN, self._down_evt),
            (wx.EVT_LEFT_UP, self._up),
            (wx.EVT_MOUSE_CAPTURE_LOST, lambda e: self._set(hover=False, down=False)),
            (wx.EVT_KEY_UP, self._key),
        ):
            self.Bind(ev, fn)

    # -- boyut
    def _best(self):
        dc = wx.ClientDC(self)
        dc.SetFont(self.GetFont())
        tw, th = dc.GetTextExtent(self.label or " ")
        w = self.FromDIP(self._fixed[0]) if self._fixed[0] > 0 else tw + self.FromDIP(28)
        h = self.FromDIP(self._fixed[1])
        return wx.Size(w, h)

    def DoGetBestSize(self):
        return self._best()

    def set_label(self, label, sub=None):
        self.label = label
        if sub is not None:
            self.sub = sub
        self.SetMinSize(self._best())
        self.Refresh()

    def Enable(self, enable=True):
        r = super().Enable(enable)
        self.SetCursor(wx.Cursor(wx.CURSOR_HAND if enable else wx.CURSOR_ARROW))
        self.Refresh()
        return r

    def Disable(self):
        return self.Enable(False)

    # -- olaylar
    def _set(self, hover=None, down=None):
        if hover is not None:
            self._hover = hover
        if down is not None:
            self._down = down
        self.Refresh()

    def _down_evt(self, e):
        self._set(down=True)
        if not self.HasCapture():
            self.CaptureMouse()

    def _up(self, e):
        was = self._down
        self._down = False
        if self.HasCapture():
            self.ReleaseMouse()
        self.Refresh()
        # Fare hâlâ düğmenin içindeyse tıkla (hover bayrağına güvenme)
        inside = self.GetClientRect().Contains(e.GetPosition())
        if was and inside and self.IsEnabled():
            self._fire()

    def _key(self, e):
        if e.GetKeyCode() in (wx.WXK_SPACE, wx.WXK_RETURN) and self.IsEnabled():
            self._fire()
        e.Skip()

    def _fire(self):
        ev = wx.CommandEvent(wx.wxEVT_BUTTON, self.GetId())
        ev.SetEventObject(self)
        self.GetEventHandler().ProcessEvent(ev)

    # -- çizim
    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        r = self.FromDIP(self.radius)
        on = self.IsEnabled()
        k = self.kind
        text = T.TEXT
        if not on:
            fill, line, text = T.CARD, T.LINE_STRONG, T.TEXT_3
            gc.SetBrush(gc.CreateBrush(wx.Brush(fill)))
            gc.SetPen(wx.Pen(line, 1, wx.PENSTYLE_SHORT_DASH))
        elif k in ("primary", "success"):
            a, b = (T.CYAN, T.VIOLET) if k == "primary" else (T.GREEN_DK, T.GREEN)
            text = T.INK if k == "primary" else wx.Colour(3, 43, 30)
            if self._down:
                a, b = b, a
            gc.SetBrush(gc.CreateLinearGradientBrush(0, 0, w, h, a, b))
            gc.SetPen(wx.TRANSPARENT_PEN)
        else:
            fill = T.LINE if self._hover else T.CARD
            gc.SetBrush(gc.CreateBrush(wx.Brush(fill)))
            gc.SetPen(wx.Pen(T.LINE_STRONG, 1))
            text = T.TEXT_BODY
        gc.DrawRoundedRectangle(0.5, 0.5, w - 1, h - 1, r)
        if on and self._hover and k in ("primary", "success"):
            gc.SetBrush(gc.CreateBrush(wx.Brush(wx.Colour(255, 255, 255, 28))))
            gc.DrawRoundedRectangle(0.5, 0.5, w - 1, h - 1, r)
        gc.SetFont(ui_font(9, self._bold), text)
        tw, th = gc.GetTextExtent(self.label)
        if self.sub:
            gc.DrawText(self.label, self.FromDIP(14), h / 2 - th - 1)
            gc.SetFont(ui_font(8), text if on else T.TEXT_3)
            gc.DrawText(self.sub, self.FromDIP(14), h / 2 + 1)
        else:
            gc.DrawText(self.label, (w - tw) / 2, (h - th) / 2)


# ----------------------------------------------------------------------------
# Durum hapı (üst çubuk)
# ----------------------------------------------------------------------------
class StatusPill(wx.Control):
    STATES = {
        "ready": ("Hazır", wx.Colour(15, 46, 43), wx.Colour(110, 231, 183), T.GREEN),
        "busy": ("Düşünüyor", wx.Colour(34, 28, 85), wx.Colour(196, 187, 255), T.VIOLET),
        "error": ("Hata", wx.Colour(58, 23, 48), wx.Colour(255, 179, 198), T.RED),
    }

    def __init__(self, parent):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.state, self._phase = "ready", 0
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetFont(ui_font(8, True))
        self.SetMinSize(wx.Size(self.FromDIP(92), self.FromDIP(22)))
        self._timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._tick, self._timer)
        self.Bind(wx.EVT_PAINT, self._paint)
        self.Bind(wx.EVT_WINDOW_DESTROY, lambda e: (self._timer.Stop(), e.Skip()))

    def set_state(self, state):
        self.state = state if state in self.STATES else "ready"
        if self.state == "busy":
            self._timer.Start(90)
        else:
            self._timer.Stop()
        self.Refresh()

    def _tick(self, _):
        self._phase = (self._phase + 1) % 20
        self.Refresh()

    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        label, bg, fg, dot = self.STATES[self.state]
        gc.SetBrush(gc.CreateBrush(wx.Brush(bg)))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawRoundedRectangle(0, 0, w, h, h / 2)
        cx, cy, r = self.FromDIP(11), h / 2, self.FromDIP(3.5)
        if self.state == "busy":
            ring = r + (self._phase / 20.0) * self.FromDIP(4)
            gc.SetBrush(wx.TRANSPARENT_BRUSH)
            gc.SetPen(wx.Pen(wx.Colour(dot.Red(), dot.Green(), dot.Blue(), int(180 * (1 - self._phase / 20.0))), 1))
            gc.DrawEllipse(cx - ring, cy - ring, ring * 2, ring * 2)
        gc.SetBrush(gc.CreateBrush(wx.Brush(dot)))
        gc.SetPen(wx.TRANSPARENT_PEN)
        gc.DrawEllipse(cx - r, cy - r, r * 2, r * 2)
        gc.SetFont(self.GetFont(), fg)
        tw, th = gc.GetTextExtent(label)
        gc.DrawText(label, self.FromDIP(20), (h - th) / 2)


# ----------------------------------------------------------------------------
# Tasarım akışı: Gereksinim · Öneri · Onay · Çizim
# ----------------------------------------------------------------------------
class StepBar(wx.Control):
    LABELS = ("Gereksinim", "Öneri", "Onay", "Çizim")

    def __init__(self, parent):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.step = 0
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetMinSize(wx.Size(-1, self.FromDIP(52)))
        self.Bind(wx.EVT_PAINT, self._paint)

    def set_step(self, i):
        self.step = max(0, min(3, i))
        self.Refresh()

    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        n, colw, rad = len(self.LABELS), w / 4.0, self.FromDIP(11)
        cy = rad + 1
        for i, label in enumerate(self.LABELS):
            cx = colw * i + colw / 2
            if i:
                gc.SetPen(wx.Pen(T.CYAN if i <= self.step else T.LINE, 2))
                gc.StrokeLine(cx - colw + rad, cy, cx - rad, cy)
            done, now = i < self.step, i == self.step
            gc.SetBrush(gc.CreateBrush(wx.Brush(T.CYAN if done else T.BG)))
            gc.SetPen(wx.TRANSPARENT_PEN if done else wx.Pen(T.VIOLET if now else T.LINE_STRONG, 2))
            gc.DrawEllipse(cx - rad, cy - rad, rad * 2, rad * 2)
            gc.SetFont(ui_font(8, True), T.INK if done else (T.VIOLET if now else T.TEXT_3))
            t = "✓" if done else str(i + 1)
            tw, th = gc.GetTextExtent(t)
            gc.DrawText(t, cx - tw / 2, cy - th / 2)
            gc.SetFont(ui_font(8, now), T.TEXT if now else (T.TEXT_2 if done else T.TEXT_3))
            tw, th = gc.GetTextExtent(label)
            gc.DrawText(label, cx - tw / 2, cy + rad + self.FromDIP(5))


# ----------------------------------------------------------------------------
# Mesaj balonu (kendi kelime kaydırması; sağ tık = kopyala)
# ----------------------------------------------------------------------------
class Bubble(wx.Panel):
    def __init__(self, parent, text, kind="assistant"):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.text, self.kind, self._lines = text, kind, []
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self._font = ui_font(9, mono=(kind == "system"))
        self.Bind(wx.EVT_PAINT, self._paint)
        self.Bind(wx.EVT_CONTEXT_MENU, self._menu)

    def _wrap(self, maxw):
        dc = wx.ClientDC(self)
        dc.SetFont(self._font)
        lines = []
        for para in self.text.split("\n"):
            if not para.strip():
                lines.append("")
                continue
            cur = ""
            for word in para.split(" "):
                t = (cur + " " + word) if cur else word
                if dc.GetTextExtent(t)[0] <= maxw:
                    cur = t
                    continue
                if cur:
                    lines.append(cur)
                while len(word) > 1 and dc.GetTextExtent(word)[0] > maxw:
                    n = len(word)
                    while n > 1 and dc.GetTextExtent(word[:n])[0] > maxw:
                        n -= 1
                    lines.append(word[:n])
                    word = word[n:]
                cur = word
            lines.append(cur)
        return lines, dc

    def rewrap(self, max_outer):
        pad = self.FromDIP(13)
        lines, dc = self._wrap(max(self.FromDIP(120), max_outer - 2 * pad))
        self._lines = lines
        lh = dc.GetCharHeight() + self.FromDIP(3)
        tw = max((dc.GetTextExtent(l)[0] for l in lines), default=0)
        self._lh = lh
        self._head = self.FromDIP(15)
        w = max(tw + 2 * pad, self.FromDIP(120))
        h = len(lines) * lh + self._head + 2 * self.FromDIP(9)
        self.SetMinSize(wx.Size(w, h))
        self.SetSize(wx.Size(w, h))

    def _menu(self, _):
        m = wx.Menu()
        i = m.Append(wx.ID_ANY, "Kopyala")
        self.Bind(wx.EVT_MENU, self._copy, i)
        self.PopupMenu(m)
        m.Destroy()

    def _copy(self, _):
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject(self.text))
            wx.TheClipboard.Close()

    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        r = self.FromDIP(14)
        k = self.kind
        if k == "user":
            gc.SetBrush(gc.CreateLinearGradientBrush(0, 0, w, h, T.USER_A, T.USER_B))
            gc.SetPen(wx.Pen(T.USER_LINE, 1))
            body, tag, tagc = wx.Colour(241, 245, 255), "Sen", wx.Colour(168, 180, 255)
        elif k == "error":
            gc.SetBrush(gc.CreateBrush(wx.Brush(T.ERR_BG)))
            gc.SetPen(wx.Pen(T.ERR_LINE, 1))
            body, tag, tagc = T.ERR_TEXT, "Hata", T.RED
        elif k == "system":
            gc.SetBrush(gc.CreateBrush(wx.Brush(T.SIDE)))
            gc.SetPen(wx.Pen(T.LINE, 1))
            body, tag, tagc = T.TEXT_2, "Sistem", T.AMBER
        else:
            gc.SetBrush(gc.CreateBrush(wx.Brush(T.CARD)))
            gc.SetPen(wx.Pen(T.LINE, 1))
            body, tag, tagc = T.TEXT_BODY, "Asistan", T.CYAN
        gc.DrawRoundedRectangle(0.5, 0.5, w - 1, h - 1, r)
        pad = self.FromDIP(13)
        y = self.FromDIP(9)
        gc.SetFont(ui_font(8, True), tagc)
        gc.DrawText(tag, pad, y)
        y += self._head
        gc.SetFont(self._font, body)
        for line in self._lines:
            gc.DrawText(line, pad, y)
            y += self._lh


class Typing(wx.Panel):
    """Üç noktalı 'yazıyor' göstergesi."""

    def __init__(self, parent):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.SetMinSize(wx.Size(self.FromDIP(236), self.FromDIP(36)))
        self._p = 0
        self._t = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, lambda e: (setattr(self, "_p", (self._p + 1) % 12), self.Refresh()), self._t)
        self.Bind(wx.EVT_PAINT, self._paint)
        self.Bind(wx.EVT_WINDOW_DESTROY, lambda e: (self._t.Stop(), e.Skip()))
        self._t.Start(110)

    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        gc.SetBrush(gc.CreateBrush(wx.Brush(T.CARD)))
        gc.SetPen(wx.Pen(T.LINE, 1))
        gc.DrawRoundedRectangle(0.5, 0.5, w - 1, h - 1, self.FromDIP(14))
        for i in range(3):
            up = 1 if (self._p // 2) % 3 == i else 0
            gc.SetBrush(gc.CreateBrush(wx.Brush(T.VIOLET if up else wx.Colour(88, 82, 160))))
            gc.SetPen(wx.TRANSPARENT_PEN)
            gc.DrawEllipse(self.FromDIP(14 + i * 12), h / 2 - 3 - up * 2, 6, 6)
        gc.SetFont(ui_font(8), T.TEXT_2)
        gc.DrawText("Kart ve gereksinimler analiz ediliyor…", self.FromDIP(54), (h - gc.GetTextExtent("A")[1]) / 2)


# ----------------------------------------------------------------------------
# Mesaj listesi + boş durum
# ----------------------------------------------------------------------------
class MessageList(wx.ScrolledWindow):
    def __init__(self, parent, on_suggest=None):
        super().__init__(parent, style=wx.BORDER_NONE | wx.VSCROLL)
        self.SetBackgroundColour(T.BG)
        self.SetScrollRate(0, self.FromDIP(10))
        self._items, self._typing, self._on_suggest = [], None, on_suggest
        self._sizer = wx.BoxSizer(wx.VERTICAL)
        self.SetSizer(self._sizer)
        self._welcome = self._make_welcome()
        self._sizer.Add(self._welcome, 1, wx.EXPAND)
        self.Bind(wx.EVT_SIZE, self._on_size)

    def _make_welcome(self):
        p = wx.Panel(self)
        p.SetBackgroundColour(T.BG)
        s = wx.BoxSizer(wx.VERTICAL)
        s.AddStretchSpacer(1)
        t = wx.StaticText(p, label="Ne tasarlamak istersiniz?")
        t.SetFont(ui_font(12, True))
        t.SetForegroundColour(T.TEXT)
        d = wx.StaticText(p, label="Gereksinimlerinizi yazın ya da hazır bir devrenin fotoğrafını yükleyin; onayınızla karta çizer, yolları da çekerim.")
        d.SetFont(ui_font(9))
        d.SetForegroundColour(T.TEXT_2)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, prompt in (
            ("Güç kartı", "USB-C girişli, 3.3V üreten bir güç kartı tasarla."),
            ("LED sürücü", "Akım sınırlı bir LED sürücü devresi tasarla."),
            ("Kartı analiz et", "Mevcut kartı gözden geçir ve iyileştirme öner."),
        ):
            b = Pill(p, label, "ghost", size=(-1, 34))
            b.Bind(wx.EVT_BUTTON, lambda e, pr=prompt: self._on_suggest and self._on_suggest(pr))
            row.Add(b, 0, wx.ALL, self.FromDIP(4))
        s.Add(t, 0, wx.ALIGN_CENTER)
        s.Add(d, 0, wx.ALIGN_CENTER | wx.TOP | wx.BOTTOM, self.FromDIP(4))
        s.Add(row, 0, wx.ALIGN_CENTER)
        s.AddStretchSpacer(1)
        p.SetSizer(s)
        return p

    def _outer_w(self):
        return max(self.FromDIP(240), int((self.GetClientSize().width - self.FromDIP(40)) * 0.82))

    def add(self, text, kind="assistant"):
        if self._welcome is not None:
            self._sizer.Detach(self._welcome)
            self._welcome.Destroy()
            self._welcome = None
        self.hide_typing()
        b = Bubble(self, text, kind)
        b.rewrap(self._outer_w())
        self._items.append(b)
        flag = wx.ALIGN_RIGHT if kind == "user" else wx.ALIGN_LEFT
        self._sizer.Add(b, 0, flag | wx.LEFT | wx.RIGHT | wx.TOP, self.FromDIP(20))
        self._relayout(scroll=True)

    def show_typing(self):
        if self._typing is not None:
            return
        if self._welcome is not None:
            self._sizer.Detach(self._welcome)
            self._welcome.Destroy()
            self._welcome = None
        self._typing = Typing(self)
        self._sizer.Add(self._typing, 0, wx.LEFT | wx.RIGHT | wx.TOP, self.FromDIP(20))
        self._relayout(scroll=True)

    def hide_typing(self):
        if self._typing is not None:
            self._sizer.Detach(self._typing)
            self._typing.Destroy()
            self._typing = None
            self._relayout()

    def clear(self):
        self.hide_typing()
        for b in self._items:
            self._sizer.Detach(b)
            b.Destroy()
        self._items = []
        if self._welcome is None:
            self._welcome = self._make_welcome()
            self._sizer.Add(self._welcome, 1, wx.EXPAND)
        self._relayout()

    def _relayout(self, scroll=False):
        self.Layout()
        self.FitInside()
        if scroll:
            self.Scroll(0, self.GetScrollRange(wx.VERTICAL))

    def _on_size(self, e):
        ow = self._outer_w()
        for b in self._items:
            b.rewrap(ow)
        self._relayout()
        e.Skip()


# ----------------------------------------------------------------------------
# Yazı alanı (Enter = gönder, Shift+Enter = yeni satır, 1–3 satır büyür)
# ----------------------------------------------------------------------------
class Composer(wx.Panel):
    def __init__(self, parent, on_submit, hint):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.SetBackgroundColour(T.BG)
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self._on_submit, self._focus, self._lines = on_submit, False, 1
        self.tc = wx.TextCtrl(self, style=wx.TE_MULTILINE | wx.TE_PROCESS_ENTER | wx.BORDER_NONE | wx.TE_NO_VSCROLL | wx.TE_WORDWRAP)
        self.tc.SetBackgroundColour(T.INPUT_BG)
        self.tc.SetForegroundColour(T.TEXT)
        self.tc.SetFont(ui_font(10))
        self.tc.SetHint(hint)
        self.apply_inline = Pill(self, "Uygula", "success", size=(-1, 34), radius=9)
        self.apply_inline.Hide()
        self.photo_btn = Pill(self, "Fotoğraf Yükle", "ghost", size=(-1, 34), radius=9)
        self.photo_btn.SetToolTip("Hazır bir devrenin fotoğrafını / şemasını yükle; JSON'a çevirip çizelim")
        self.send_btn = Pill(self, "Gönder", "primary", size=(84, 36), radius=11)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.tc, 1, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(14))
        row.Add(self.apply_inline, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(8))
        row.Add(self.photo_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, self.FromDIP(8))
        row.Add(self.send_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.ALL, self.FromDIP(7))
        self.SetSizer(row)
        self._fit()
        self.tc.Bind(wx.EVT_KEY_DOWN, self._key)
        self.tc.Bind(wx.EVT_TEXT, lambda e: (self._fit(), e.Skip()))
        self.tc.Bind(wx.EVT_SET_FOCUS, lambda e: self._f(True, e))
        self.tc.Bind(wx.EVT_KILL_FOCUS, lambda e: self._f(False, e))
        self.Bind(wx.EVT_PAINT, self._paint)

    def _f(self, v, e):
        self._focus = v
        self.Refresh()
        e.Skip()

    def _key(self, e):
        if e.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and not e.ShiftDown():
            self._on_submit(None)
            return
        e.Skip()

    def _fit(self):
        n = max(1, min(3, self.tc.GetNumberOfLines()))
        lh = self.tc.GetCharHeight() + self.FromDIP(3)
        self.tc.SetMinSize(wx.Size(-1, n * lh))
        self.SetMinSize(wx.Size(-1, max(self.FromDIP(50), n * lh + self.FromDIP(22))))
        if n != self._lines:
            self._lines = n
            p = self.GetParent()
            if p:
                p.Layout()

    def _paint(self, _):
        dc = wx.AutoBufferedPaintDC(self)
        dc.SetBackground(wx.Brush(self.GetParent().GetBackgroundColour()))
        dc.Clear()
        gc = _gc(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        if self._focus:
            gc.SetBrush(wx.TRANSPARENT_BRUSH)
            gc.SetPen(wx.Pen(wx.Colour(45, 212, 240, 40), 3))
            gc.DrawRoundedRectangle(1.5, 1.5, w - 3, h - 3, self.FromDIP(14))
        gc.SetBrush(gc.CreateBrush(wx.Brush(T.INPUT_BG)))
        gc.SetPen(wx.Pen(T.FOCUS if self._focus else T.LINE, 1))
        gc.DrawRoundedRectangle(1.5, 1.5, w - 3, h - 3, self.FromDIP(14))

    # -- eski API ile uyum
    def GetValue(self):
        return self.tc.GetValue()

    def SetValue(self, v):
        self.tc.SetValue(v)

    def SetFocus(self):
        self.tc.SetFocus()

    def Enable(self, enable=True):
        self.tc.Enable(enable)
        self.tc.SetHint("Mesajınızı yazın veya “Onaylıyorum” deyin…" if enable else "Yanıt bekleniyor…")
        self.send_btn.set_label("Gönder" if enable else "Bekle")
        self.send_btn.Enable(enable)
        self.photo_btn.Enable(enable)
        return True


# ----------------------------------------------------------------------------
# Uyumlu yerleşim — KiCad'de oluşabilecek değişikliklere uyar
# ----------------------------------------------------------------------------
def _alive(w):
    """wx nesnesi hâlâ yaşıyor mu (C++ tarafı silinmemiş mi)?"""
    try:
        return bool(w)
    except RuntimeError:
        return False


def find_aui_manager(frame):
    if aui is None or not _alive(frame):
        return None
    try:
        return aui.AuiManager.GetManager(frame)
    except Exception:
        return None


def purge_stale_panels(frame, panel_name, keep=None):
    """
    Aynı isimli eski panelleri (modül yeniden yüklenmesinden / Refresh Plugins'ten
    kalanlar) AUI'den ayırıp yok eder. Böylece ekranda hep tek panel kalır.
    """
    if not _alive(frame):
        return 0
    mgr = find_aui_manager(frame)
    n = 0
    try:
        children = list(frame.GetChildren())
    except RuntimeError:
        return 0
    for w in children:
        try:
            if w is keep or w.GetName() != panel_name:
                continue
        except RuntimeError:
            continue
        try:
            old_dock = getattr(w, "_dock", None)
            if old_dock is not None:
                old_dock.detach()
        except Exception:
            pass
        if mgr is not None:
            try:
                mgr.DetachPane(w)
            except Exception:
                pass
        try:
            w.Hide()
            w.Destroy()
        except Exception:
            pass
        n += 1
    if mgr is not None:
        # Pencere nesnesi olmayan artık AUI kayıtlarını da temizle
        try:
            pane = mgr.GetPane(PANE_NAME)
            if pane.IsOk() and (keep is None or pane.window is not keep):
                mgr.DetachPane(pane.window) if pane.window else None
        except Exception:
            pass
        try:
            mgr.Update()
        except Exception:
            pass
    return n


class DockController:
    """
    1) KiCad'in wx.aui yöneticisi bulunursa: panel 'alt dock' olarak eklenir.
       Pane, İSİMLE değil PENCERE nesnesiyle aranır (aynı isimli eski panel
       varsa yanlış paneli gizlemesin).
    2) Aksi halde: tuval ve alt panellerin gerçek konumları ölçülüp panel
       aralarına yerleştirilir (zamanlayıcı + EVT_SIZE).
    Kaldırma (detach) tüm olay bağlarını ve zamanlayıcıyı temizler.
    """

    def __init__(self, frame, panel, height_dip=300, min_dip=190):
        self.frame, self.panel = frame, panel
        self.height_dip, self.min_dip = height_dip, min_dip
        self.mode, self.mgr, self._rect = "manual", None, None
        self._bound = False
        self._timer = wx.Timer(panel)
        panel.Bind(wx.EVT_TIMER, self._on_timer, self._timer)
        # Panel yok edilirken kendiliğinden temizle
        panel.Bind(wx.EVT_WINDOW_DESTROY, self._on_panel_destroy)

    def _on_timer(self, e):
        if not _alive(self.panel):
            self._timer.Stop()
            return
        self.sync()

    def _on_panel_destroy(self, e):
        if e.GetEventObject() is self.panel:
            self.detach(destroying=True)
        e.Skip()

    # -- AUI
    def _pane(self):
        if self.mgr is None or not _alive(self.panel):
            return None
        try:
            pane = self.mgr.GetPane(self.panel)
            return pane if pane.IsOk() else None
        except Exception:
            return None

    def _try_aui(self):
        mgr = find_aui_manager(self.frame)
        if mgr is None:
            return False
        try:
            bottoms = [p.dock_layer for p in mgr.GetAllPanes()
                       if p.dock_direction == aui.AUI_DOCK_BOTTOM and p.IsShown()
                       and p.window is not self.panel]
            if bottoms and min(bottoms) < 1:
                return False  # araya girecek kat yok -> manuel
            layer = (min(bottoms) - 1) if bottoms else 0
            h = self.panel.FromDIP(self.height_dip)
            info = (
                aui.AuiPaneInfo().Name(PANE_NAME).Bottom().Layer(layer)
                .CaptionVisible(False).CloseButton(False).MaximizeButton(False)
                .PinButton(False).Gripper(False).PaneBorder(False)
                .Floatable(False).Movable(False).Resizable(True)
                .BestSize(wx.Size(10, h)).MinSize(wx.Size(10, self.panel.FromDIP(self.min_dip)))
            )
            mgr.AddPane(self.panel, info)
            mgr.Update()
            self.mgr = mgr
            return True
        except Exception as ex:  # noqa
            print("[chat_ui] AUI dock başarısız, manuel mod:", ex)
            return False

    def attach(self):
        if self._try_aui():
            self.mode = "aui"
            return
        self.mode = "manual"
        if not self._bound:
            self.frame.Bind(wx.EVT_SIZE, self._on_frame_size)
            self.frame.Bind(wx.EVT_MAXIMIZE, self._on_frame_size)
            self._bound = True
        self._timer.Start(350)
        self.sync(force=True)

    def detach(self, destroying=False):
        try:
            self._timer.Stop()
        except Exception:
            pass
        if self._bound and _alive(self.frame):
            for ev in (wx.EVT_SIZE, wx.EVT_MAXIMIZE):
                try:
                    self.frame.Unbind(ev, handler=self._on_frame_size)
                except Exception:
                    pass
        self._bound = False
        if self.mode == "aui" and self.mgr is not None:
            try:
                if _alive(self.panel):
                    self.mgr.DetachPane(self.panel)
                self.mgr.Update()
            except Exception:
                pass
        self.mgr = None

    def show(self, visible=True):
        if not _alive(self.panel):
            return
        if self.mode == "aui":
            pane = self._pane()
            if pane is not None:
                pane.Show(visible)
                self.mgr.Update()
                if not visible:
                    # pane gizlenince pencere öğesi de gerçekten gizlensin
                    self.panel.Hide()
                return
            self.mode = "manual"  # pane kaydı kaybolmuş -> manuele düş
        self.panel.Show(visible)
        if visible:
            if not self._bound:
                self.attach()
            self.sync(force=True)
        else:
            pass
        if _alive(self.frame):
            try:
                self.frame.Layout()
                self.frame.Refresh()
                self.frame.Update()
            except Exception:
                pass

    def is_shown(self):
        if not _alive(self.panel):
            return False
        if self.mode == "aui":
            pane = self._pane()
            if pane is not None:
                return pane.IsShown()
        return self.panel.IsShown()

    def set_height(self, px):
        """Manuel modda sürükleme tutacağı için."""
        f = self.panel.GetContentScaleFactor() if hasattr(self.panel, "GetContentScaleFactor") else 1.0
        self.height_dip = max(self.min_dip, int(px / max(f, 0.1)))
        self.sync(force=True)

    # -- manuel yerleşim
    def _on_frame_size(self, e):
        e.Skip()
        if _alive(self.panel):
            wx.CallAfter(self.sync)

    def _compute(self):
        f = self.frame
        cw, ch = f.GetClientSize()
        reserved, canvas, best = ch, None, 0
        for w in f.GetChildren():
            if w is self.panel or not w.IsShown() or isinstance(w, (wx.MenuBar, wx.ToolBar)):
                continue
            x, y = w.GetPosition()
            ww, hh = w.GetSize()
            if ww <= 0 or hh <= 0:
                continue
            if ww >= cw * 0.6 and y >= ch * 0.75 and hh <= ch * 0.25:
                reserved = min(reserved, y)  # mesaj paneli / durum çubuğu
            elif ww > cw * 0.4 and hh > ch * 0.3 and ww * hh > best:
                best, canvas = ww * hh, (x, y, ww, hh)
        if canvas:
            x, top, w, hh = canvas
            bottom = min(reserved, top + hh)
        else:
            x, top, w, bottom = 0, 0, cw, reserved
        avail = max(0, bottom - top)
        h = self.panel.FromDIP(self.height_dip)
        h = max(min(h, int(avail * 0.6)), min(self.panel.FromDIP(self.min_dip), avail))
        return (x, bottom - h, w, h)

    def sync(self, force=False):
        if self.mode != "manual" or not _alive(self.panel):
            return
        try:
            if not self.panel.IsShown():
                return
            rect = self._compute()
            if force or rect != self._rect:
                self._rect = rect
                self.panel.SetSize(*rect)
                self.panel.Layout()
                self.panel.Raise()
        except RuntimeError:
            self._timer.Stop()
