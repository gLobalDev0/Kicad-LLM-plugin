# -*- coding: utf-8 -*-
"""
KiCad Action Plugin: PCB bileşen özeti + Groq/Grok LLM sohbeti.
Modern, estetik UI tasarımı.
"""

import base64
import os
import tempfile
import threading

import pcbnew
import wx

if __package__:  # KiCad eklentiyi paket olarak yükler (kicad-llm-plugin/__init__.py)
    # Gerçek ImportError'ı (ör. eksik wx modülü) gizlememek için try/except YOK.
    from . import autoroute, chat_ui, design_spec, groq_llm, pcb_apply, pcb_snapshot, power_rails
else:  # dosyalar düz klasörden çalıştırılıyorsa (testler)
    import autoroute
    import chat_ui
    import design_spec
    import groq_llm
    import pcb_apply
    import pcb_snapshot
    import power_rails

# KiCad kaynakları: #define PCB_EDIT_FRAME_NAME wxT("PcbFrame")
PCB_FRAME_NAME = "PcbFrame"

PANEL_NAME = "MerhabaLLMPanel"
FRAME_NAME = "MerhabaLLMFrame"

# Oturum içi sohbet hafızası: modele gönderilen geçmişin üst sınırı
HISTORY_MAX_CHARS = 14000   # system hariç toplam karakter bütçesi
HISTORY_MAX_MSGS = 24
IMAGE_MAX_SIDES = (1280, 1024, 800, 640)  # base64 sınırı aşılırsa küçülterek denenir

_docked_panel = None
_fallback_frame = None
_show_pending = False  # Run() art arda tetiklenirse tek _show_ui çalışsın


# =============================================================================
# RENK PALETİ - Modern Gradient Tema
# =============================================================================
class Theme:
    """Modern renk paleti"""
    # Ana renkler
    BG_DARK = wx.Colour(18, 18, 24)
    BG_PANEL = wx.Colour(28, 28, 36)
    BG_CARD = wx.Colour(38, 38, 48)
    BG_INPUT = wx.Colour(45, 45, 58)
    
    # Gradient renkleri
    GRADIENT_START = wx.Colour(88, 86, 214)    # Mor
    GRADIENT_END = wx.Colour(136, 58, 234)     # Mor-mavi
    GRADIENT_GREEN_START = wx.Colour(34, 139, 87)
    GRADIENT_GREEN_END = wx.Colour(45, 180, 100)
    GRADIENT_RED_START = wx.Colour(214, 86, 86)
    GRADIENT_RED_END = wx.Colour(234, 100, 100)
    GRADIENT_BLUE_START = wx.Colour(58, 130, 214)
    GRADIENT_BLUE_END = wx.Colour(86, 156, 234)
    
    # Metin renkleri
    TEXT_PRIMARY = wx.Colour(245, 245, 250)
    TEXT_SECONDARY = wx.Colour(170, 170, 185)
    TEXT_MUTED = wx.Colour(120, 120, 140)
    TEXT_ACCENT = wx.Colour(168, 130, 255)
    
    # Mesaj renkleri
    USER_BG = wx.Colour(58, 58, 88)
    USER_BORDER = wx.Colour(98, 86, 214)
    ASSISTANT_BG = wx.Colour(38, 48, 58)
    ASSISTANT_BORDER = wx.Colour(58, 130, 214)
    SYSTEM_BG = wx.Colour(48, 38, 38)
    SYSTEM_BORDER = wx.Colour(214, 86, 86)


# =============================================================================
# ÖZEL WIDGET'LAR
# =============================================================================

class GradientPanel(wx.Panel):
    """Gradient arkaplanlı panel"""
    
    def __init__(self, parent, color1, color2, direction="vertical"):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.color1 = color1
        self.color2 = color2
        self.direction = direction
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_SIZE, self._on_size)
        
    def _on_size(self, event):
        self.Refresh()
        event.Skip()
        
    def _on_paint(self, event):
        dc = wx.PaintDC(self)
        w, h = self.GetClientSize()
        
        # Gradient çiz
        if self.direction == "vertical":
            for y in range(h):
                ratio = y / max(h, 1)
                r = int(self.color1.Red() + (self.color2.Red() - self.color1.Red()) * ratio)
                g = int(self.color1.Green() + (self.color2.Green() - self.color1.Green()) * ratio)
                b = int(self.color1.Blue() + (self.color2.Blue() - self.color1.Blue()) * ratio)
                dc.SetPen(wx.Pen(wx.Colour(r, g, b)))
                dc.DrawLine(0, y, w, y)
        else:
            for x in range(w):
                ratio = x / max(w, 1)
                r = int(self.color1.Red() + (self.color2.Red() - self.color1.Red()) * ratio)
                g = int(self.color1.Green() + (self.color2.Green() - self.color1.Green()) * ratio)
                b = int(self.color1.Blue() + (self.color2.Blue() - self.color1.Blue()) * ratio)
                dc.SetPen(wx.Pen(wx.Colour(r, g, b)))
                dc.DrawLine(x, 0, x, h)


class MessageBubble(wx.Panel):
    """Modern mesaj balonu - gradient kenarlık ve gölge"""
    
    def __init__(self, parent, text, msg_type="user"):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.text = text
        self.msg_type = msg_type
        
        # Renkleri belirle
        if msg_type == "user":
            self.bg_color = Theme.USER_BG
            self.border_color = Theme.USER_BORDER
            self.text_color = Theme.TEXT_PRIMARY
            self.prefix = "👤 Sen"
        elif msg_type == "assistant":
            self.bg_color = Theme.ASSISTANT_BG
            self.border_color = Theme.ASSISTANT_BORDER
            self.text_color = Theme.TEXT_PRIMARY
            self.prefix = "🤖 Asistan"
        else:
            self.bg_color = Theme.SYSTEM_BG
            self.border_color = Theme.SYSTEM_BORDER
            self.text_color = Theme.TEXT_SECONDARY
            self.prefix = "⚠️ Sistem"
        
        self._init_ui()
        self.Bind(wx.EVT_PAINT, self._on_paint)
        
    def _init_ui(self):
        sizer = wx.BoxSizer(wx.VERTICAL)
        
        # Başlık
        title = wx.StaticText(self, label=self.prefix)
        title.SetForegroundColour(self.border_color)
        title_font = wx.Font(9, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD)
        title.SetFont(title_font)
        sizer.Add(title, 0, wx.LEFT | wx.TOP, 8)
        
        # Mesaj içeriği
        self.content = wx.TextCtrl(
            self,
            value=self.text,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP | wx.BORDER_NONE | wx.TE_RICH
        )
        self.content.SetBackgroundColour(self.bg_color)
        self.content.SetForegroundColour(self.text_color)
        self.content.SetMinSize((-1, 40))
        
        # Font ayarı
        msg_font = wx.Font(10, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        self.content.SetFont(msg_font)
        
        sizer.Add(self.content, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        self.SetSizer(sizer)
        self.SetMinSize((-1, 50))
        
    def _on_paint(self, event):
        dc = wx.PaintDC(self)
        w, h = self.GetClientSize()
        
        # Gölge
        dc.SetPen(wx.Pen(wx.Colour(0, 0, 0, 30)))
        dc.SetBrush(wx.Brush(wx.Colour(0, 0, 0, 30)))
        dc.DrawRoundedRectangle(4, 4, w-4, h-4, 10)
        
        # Arkaplan
        dc.SetPen(wx.Pen(self.bg_color))
        dc.SetBrush(wx.Brush(self.bg_color))
        dc.DrawRoundedRectangle(0, 0, w-2, h-2, 10)
        
        # Gradient kenarlık
        for i in range(3):
            alpha = 200 - i * 60
            r, g, b = self.border_color.Red(), self.border_color.Green(), self.border_color.Blue()
            pen_color = wx.Colour(r, g, b, alpha)
            dc.SetPen(wx.Pen(pen_color, 1))
            dc.SetBrush(wx.Brush(wx.TRANSPARENT_BRUSH))
            dc.DrawRoundedRectangle(i, i, w-2-i*2, h-2-i*2, 10-i)


class AnimatedButton(wx.Panel):
    """Animasyonlu gradient buton"""
    
    def __init__(self, parent, label, color1, color2, icon=""):
        super().__init__(parent, style=wx.BORDER_NONE)
        self.label = label
        self.icon = icon
        self.color1 = color1
        self.color2 = color2
        self.hover = False
        self.pressed = False
        self.enabled = True
        
        self._update_size()
        self.Bind(wx.EVT_PAINT, self._on_paint)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_LEFT_DOWN, self._on_down)
        self.Bind(wx.EVT_LEFT_UP, self._on_up)
        
    def _update_size(self):
        self.SetMinSize((120, 42))
        
    def _on_enter(self, event):
        self.hover = True
        self.Refresh()
        event.Skip()
        
    def _on_leave(self, event):
        self.hover = False
        self.pressed = False
        self.Refresh()
        event.Skip()
        
    def _on_down(self, event):
        self.pressed = True
        self.Refresh()
        event.Skip()
        
    def _on_up(self, event):
        self.pressed = False
        self.Refresh()
        # Click event'i tetikle
        click_event = wx.CommandEvent(wx.EVT_BUTTON.typeId, self.GetId())
        wx.PostEvent(self, click_event)
        event.Skip()
        
    def Enable(self, enable=True):
        self.enabled = enable
        self.Refresh()
        
    def Disable(self):
        self.Enable(False)
        
    def _on_paint(self, event):
        dc = wx.PaintDC(self)
        w, h = self.GetClientSize()
        
        # Renkleri ayarla
        if not self.enabled:
            c1, c2 = wx.Colour(60, 60, 70), wx.Colour(50, 50, 60)
        elif self.pressed:
            c1 = wx.Colour(
                max(0, self.color1.Red() - 30),
                max(0, self.color1.Green() - 30),
                max(0, self.color1.Blue() - 30)
            )
            c2 = wx.Colour(
                max(0, self.color2.Red() - 30),
                max(0, self.color2.Green() - 30),
                max(0, self.color2.Blue() - 30)
            )
        elif self.hover:
            c1 = wx.Colour(
                min(255, self.color1.Red() + 20),
                min(255, self.color1.Green() + 20),
                min(255, self.color1.Blue() + 20)
            )
            c2 = wx.Colour(
                min(255, self.color2.Red() + 20),
                min(255, self.color2.Green() + 20),
                min(255, self.color2.Blue() + 20)
            )
        else:
            c1, c2 = self.color1, self.color2
        
        # Gölge
        if self.enabled:
            dc.SetPen(wx.Pen(wx.Colour(0, 0, 0, 40)))
            dc.SetBrush(wx.Brush(wx.Colour(0, 0, 0, 40)))
            dc.DrawRoundedRectangle(3, 3, w-2, h-2, 8)
        
        # Gradient arkaplan
        for y in range(h):
            ratio = y / max(h, 1)
            r = int(c1.Red() + (c2.Red() - c1.Red()) * ratio)
            g = int(c1.Green() + (c2.Green() - c1.Green()) * ratio)
            b = int(c1.Blue() + (c2.Blue() - c1.Blue()) * ratio)
            dc.SetPen(wx.Pen(wx.Colour(r, g, b)))
            dc.DrawLine(0, y, w, y)
        
        # Kenarlık
        dc.SetPen(wx.Pen(wx.Colour(255, 255, 255, 50)))
        dc.SetBrush(wx.Brush(wx.TRANSPARENT_BRUSH))
        dc.DrawRoundedRectangle(0, 0, w-1, h-1, 8)
        
        # Metin
        text_color = Theme.TEXT_PRIMARY if self.enabled else Theme.TEXT_MUTED
        dc.SetTextForeground(text_color)
        font = wx.Font(10, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD)
        dc.SetFont(font)
        
        text = f"{self.icon} {self.label}" if self.icon else self.label
        tw, th = dc.GetTextExtent(text)
        dc.DrawText(text, (w - tw) // 2, (h - th) // 2)


class ModernInput(wx.TextCtrl):
    """Modern metin giriş alanı"""
    
    def __init__(self, parent, hint="", **kwargs):
        super().__init__(parent, style=wx.TE_PROCESS_ENTER | wx.TE_MULTILINE | wx.BORDER_NONE, **kwargs)
        self.hint = hint
        self.hover = False
        self.focused = False
        
        self.SetBackgroundColour(Theme.BG_INPUT)
        self.SetForegroundColour(Theme.TEXT_PRIMARY)
        
        # Font
        font = wx.Font(10, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL)
        self.SetFont(font)
        
        # Placeholder
        if hasattr(self, "SetHint"):
            self.SetHint(hint)
        
        self.Bind(wx.EVT_SET_FOCUS, self._on_focus)
        self.Bind(wx.EVT_KILL_FOCUS, self._on_blur)
        self.Bind(wx.EVT_ENTER_WINDOW, self._on_enter)
        self.Bind(wx.EVT_LEAVE_WINDOW, self._on_leave)
        self.Bind(wx.EVT_PAINT, self._on_paint)
        
    def _on_focus(self, event):
        self.focused = True
        self.Refresh()
        event.Skip()
        
    def _on_blur(self, event):
        self.focused = False
        self.Refresh()
        event.Skip()
        
    def _on_enter(self, event):
        self.hover = True
        self.Refresh()
        event.Skip()
        
    def _on_leave(self, event):
        self.hover = False
        self.Refresh()
        event.Skip()
        
    def _on_paint(self, event):
        # Önce normal çizim
        event.Skip()
        
        # Kenarlık çiz
        dc = wx.PaintDC(self)
        w, h = self.GetClientSize()
        
        if self.focused:
            border_color = Theme.GRADIENT_START
        elif self.hover:
            border_color = wx.Colour(100, 100, 120)
        else:
            border_color = wx.Colour(60, 60, 75)
            
        dc.SetPen(wx.Pen(border_color, 2))
        dc.SetBrush(wx.Brush(wx.TRANSPARENT_BRUSH))
        dc.DrawRoundedRectangle(1, 1, w-3, h-3, 6)


# =============================================================================
# ANA PANEL
# =============================================================================

def _iter_footprints(board):
    if board is None:
        return []
    fn = getattr(board, "GetFootprints", None)
    if callable(fn):
        return list(fn())
    return []


def format_pcb_component_report(board):
    """Footprint listesini çok satırlı metin olarak üretir."""
    footprints = _iter_footprints(board)
    lines = [
        "--- PCB bileşen listesi ---",
        "Adet: %d" % len(footprints),
    ]
    for fp in footprints:
        ref = fp.GetReference()
        val = fp.GetValue()
        try:
            pos = fp.GetPosition()
            x_mm = pcbnew.ToMM(pos.x)
            y_mm = pcbnew.ToMM(pos.y)
            loc = "%.2f, %.2f mm" % (x_mm, y_mm)
        except Exception:
            loc = "?"
        lines.append("  %s\t%s\t%s" % (ref, val, loc))
    lines.append("--- liste sonu ---")
    return "\n".join(lines) + "\n"


def list_pcb_components(board):
    report = format_pcb_component_report(board)
    print(report, end="")
    return report


def get_pcb_edit_frame():
    w = wx.FindWindowByName(PCB_FRAME_NAME)
    if isinstance(w, wx.Frame):
        return w
    for tlw in wx.GetTopLevelWindows():
        if not isinstance(tlw, wx.Frame) or not tlw.IsShown():
            continue
        title = tlw.GetTitle()
        if "PCB" in title and (
            "Editor" in title or "Düzenleyici" in title or "éditeur" in title.lower()
        ):
            return tlw
    return None


class VoltageIntentDialog(wx.Dialog):
    """Giriş/çıkış voltajları ve topo modu için yerel kural kontrolü."""

    def __init__(self, parent, chat_panel):
        super().__init__(
            parent,
            title="⚡ Voltaj Kontrolü",
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self._chat = chat_panel
        self.SetBackgroundColour(Theme.BG_PANEL)
        
        root = wx.BoxSizer(wx.VERTICAL)
        
        # Başlık
        title = wx.StaticText(self, label="Güç Kaynağı Parametreleri")
        title.SetForegroundColour(Theme.TEXT_ACCENT)
        title_font = wx.Font(12, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD)
        title.SetFont(title_font)
        root.Add(title, 0, wx.ALL, 15)
        
        # Form
        g = wx.FlexGridSizer(0, 2, 8, 15)
        g.AddGrowableCol(1, 1)

        label_style = wx.ALIGN_CENTER_VERTICAL
        
        vin_label = wx.StaticText(self, label="Giriş Voltajı (V):")
        vin_label.SetForegroundColour(Theme.TEXT_SECONDARY)
        g.Add(vin_label, 0, label_style)
        self.vin_tc = ModernInput(self, hint="12")
        self.vin_tc.SetMinSize((150, 30))
        g.Add(self.vin_tc, 1, wx.EXPAND)

        vout_label = wx.StaticText(self, label="Çıkış Voltajları (V):")
        vout_label.SetForegroundColour(Theme.TEXT_SECONDARY)
        g.Add(vout_label, 0, label_style)
        self.vouts_tc = ModernInput(self, hint="5, 3.3")
        self.vouts_tc.SetMinSize((150, 30))
        g.Add(self.vouts_tc, 1, wx.EXPAND)

        mode_label = wx.StaticText(self, label="Topoloji:")
        mode_label.SetForegroundColour(Theme.TEXT_SECONDARY)
        g.Add(mode_label, 0, label_style)
        modes = [
            "Seri bölme (Kirchhoff)",
            "DC-DC Buck",
            "Ortak bara",
        ]
        self.mode_ch = wx.Choice(self, choices=modes)
        self.mode_ch.SetBackgroundColour(Theme.BG_INPUT)
        self.mode_ch.SetForegroundColour(Theme.TEXT_PRIMARY)
        self.mode_ch.SetSelection(1)
        g.Add(self.mode_ch, 1, wx.EXPAND)

        root.Add(g, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 15)
        
        # Checkbox
        self.stamp_cb = wx.CheckBox(self, label="Hataları kart üzerine yaz")
        self.stamp_cb.SetValue(True)
        self.stamp_cb.SetForegroundColour(Theme.TEXT_SECONDARY)
        root.Add(self.stamp_cb, 0, wx.LEFT | wx.RIGHT | wx.TOP, 15)

        # Butonlar
        btn_sizer = wx.BoxSizer(wx.HORIZONTAL)
        ok_btn = AnimatedButton(self, "Kontrol Et", Theme.GRADIENT_GREEN_START, Theme.GRADIENT_GREEN_END, "⚡")
        ca_btn = AnimatedButton(self, "İptal", Theme.BG_CARD, Theme.BG_PANEL, "✕")
        btn_sizer.AddStretchSpacer()
        btn_sizer.Add(ok_btn, 0, wx.RIGHT, 8)
        btn_sizer.Add(ca_btn)
        root.Add(btn_sizer, 0, wx.EXPAND | wx.ALL, 15)

        ok_btn.Bind(wx.EVT_BUTTON, self.on_ok)
        ca_btn.Bind(wx.EVT_BUTTON, lambda e: self.EndModal(wx.ID_CANCEL))
        
        self.SetSizer(root)
        self.Fit()

    def on_ok(self, event):
        try:
            vin = float(self.vin_tc.GetValue().replace(",", ".").strip())
        except ValueError:
            wx.MessageBox("Giriş voltajı geçerli bir sayı olmalı.", "Hata", wx.OK | wx.ICON_WARNING)
            return
        vouts = power_rails.parse_voltage_list(self.vouts_tc.GetValue())
        mode = self.mode_ch.GetSelection()
        errs, warns = power_rails.validate_power_intent(vin, vouts, mode)

        lines = [
            "=== Voltaj / topo kontrolü ===",
            "Giriş: %.2f V" % vin,
            "Çıkışlar: %s" % (vouts if vouts else "(boş)"),
            "Model: #%d" % mode,
        ]
        if errs:
            lines.append("[HATALAR]")
            lines.extend("  • " + e for e in errs)
        if warns:
            lines.append("[UYARILAR]")
            lines.extend("  • " + w for w in warns)
        if not errs and not warns:
            lines.append("Tutarlı görünüyor.")

        self._chat._add_message("\n".join(lines), "system")

        if self.stamp_cb.GetValue() and (errs or warns):
            board = pcbnew.GetBoard()
            stamp_lines = errs + warns
            added = power_rails.stamp_warnings_on_pcb(board, stamp_lines)
            if added:
                self._chat._add_message("[Kart] %d satır Cmts.User üzerine yazıldı." % len(added), "system")

        self.EndModal(wx.ID_OK)


class _StatusProxy:
    """Eski `status_lbl.SetLabel(...)` çağrılarını yeni arayüze yönlendirir."""

    def __init__(self, panel):
        self._p = panel

    def SetLabel(self, text):
        self._p._status(text)


class DockedChatPanel(wx.Panel):
    """KiCad alt dock'unda çalışan modern AI sohbet paneli (chat_ui)."""

    WIDE = 980   # DIP: bunun altında yan sütun gizlenir
    COMPACT = 150  # DIP: bunun altında yalnız yazı alanı kalır

    def __init__(self, parent, dock_at_bottom=True):
        super().__init__(parent, style=wx.BORDER_NONE, name=PANEL_NAME)
        self.SetBackgroundColour(chat_ui.T.BG)
        self._parent = parent
        self._dock_at_bottom = dock_at_bottom
        self._messages = [{"role": "system", "content": groq_llm.SYSTEM_PROMPT}]
        self._pending_spec = None
        self._last_assistant_text = ""
        self._design_ready = False
        self._busy = False
        self._routing = False
        self._chat_gen = 0  # "Yeni sohbet" her basıldığında artar; eski yanıtlar çöpe gider
        self._mode = None
        self.status_lbl = _StatusProxy(self)
        self._init_ui()
        self._dock = None
        if dock_at_bottom:
            self._dock = chat_ui.DockController(parent, self)
            self._dock.attach()
        self.Bind(wx.EVT_SIZE, self._on_self_size)
        wx.CallAfter(self._adapt)

    # ------------------------------------------------------------------ UI
    def _init_ui(self):
        T = chat_ui.T
        d = self.FromDIP
        root = wx.BoxSizer(wx.VERTICAL)

        accent = chat_ui.GradientLine(self, 2) if hasattr(chat_ui, "GradientLine") else None
        if accent:
            root.Add(accent, 0, wx.EXPAND)

        # --- üst çubuk
        bar = wx.Panel(self)
        bar.SetBackgroundColour(T.BAR)
        bs = wx.BoxSizer(wx.HORIZONTAL)
        title = wx.StaticText(bar, label="AI PCB Asistanı")
        title.SetFont(chat_ui.ui_font(10, True))
        title.SetForegroundColour(T.TEXT)
        self.pill = chat_ui.StatusPill(bar)
        try:
            _model = groq_llm.load_groq_model()
        except Exception:
            _model = "Groq"
        self.model_label = wx.StaticText(bar, label=_model.split("/")[-1][:28])
        self.model_label.SetFont(chat_ui.ui_font(9, True))
        self.model_label.SetForegroundColour(T.TEXT_2)
        self.mem_label = wx.StaticText(bar, label="Bağlam: 0 mesaj")
        self.mem_label.SetFont(chat_ui.ui_font(8))
        self.mem_label.SetForegroundColour(T.TEXT_3)
        self.hide_btn = chat_ui.Pill(bar, "Gizle", "ghost", size=(64, 26), radius=8)
        bs.Add(title, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, d(16))
        bs.Add(self.pill, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, d(12))
        bs.AddStretchSpacer(1)
        bs.Add(self.mem_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(14))
        bs.Add(self.model_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(14))
        bs.Add(self.hide_btn, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, d(12))
        bar.SetSizer(bs)
        bar.SetMinSize(wx.Size(-1, d(40)))
        self.bar = bar
        root.Add(bar, 0, wx.EXPAND)

        # --- gövde: [sohbet | yan sütun]
        body = wx.BoxSizer(wx.HORIZONTAL)
        main = wx.Panel(self)
        main.SetBackgroundColour(T.BG)
        ms = wx.BoxSizer(wx.VERTICAL)
        self.output = chat_ui.MessageList(main, on_suggest=self._suggest)
        ms.Add(self.output, 1, wx.EXPAND)

        self.chips = wx.Panel(main)
        self.chips.SetBackgroundColour(T.BG)
        cs = wx.BoxSizer(wx.HORIZONTAL)
        self.scan_btn = chat_ui.Pill(self.chips, "Tara", "ghost", size=(-1, 26), radius=13, bold=False)
        self.volt_btn = chat_ui.Pill(self.chips, "Voltaj", "ghost", size=(-1, 26), radius=13, bold=False)
        self.clear_btn = chat_ui.Pill(self.chips, "Yeni sohbet", "ghost", size=(-1, 26), radius=13, bold=False)
        self.route_btn = chat_ui.Pill(self.chips, "Yolları çiz", "ghost", size=(-1, 26), radius=13, bold=False)
        self.dsn_btn = chat_ui.Pill(self.chips, "DSN", "ghost", size=(-1, 26), radius=13, bold=False)
        self.quick = [self.scan_btn, self.volt_btn, self.clear_btn, self.route_btn, self.dsn_btn]
        for b in self.quick:
            cs.Add(b, 0, wx.RIGHT, d(8))
        cs.AddStretchSpacer(1)
        self.hint = wx.StaticText(self.chips, label="Enter gönderir · Shift+Enter yeni satır")
        self.hint.SetFont(chat_ui.ui_font(8))
        self.hint.SetForegroundColour(T.TEXT_3)
        cs.Add(self.hint, 0, wx.ALIGN_CENTER_VERTICAL)
        self.chips.SetSizer(cs)
        ms.Add(self.chips, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, d(20))

        self.input = chat_ui.Composer(main, self.on_send, "Mesajınızı yazın veya “Onaylıyorum” deyin…")
        self.send_btn = self.input.send_btn
        self.apply_inline = self.input.apply_inline
        ms.Add(self.input, 0, wx.EXPAND | wx.ALL, d(14))
        main.SetSizer(ms)
        self.main = main
        body.Add(main, 1, wx.EXPAND)

        # --- yan sütun (geniş pencerede)
        side = wx.Panel(self)
        side.SetBackgroundColour(T.SIDE)
        ss = wx.BoxSizer(wx.VERTICAL)
        cap = wx.StaticText(side, label="TASARIM AKIŞI")
        cap.SetFont(chat_ui.ui_font(8, True))
        cap.SetForegroundColour(T.TEXT_3)
        self.steps = chat_ui.StepBar(side)
        ss.Add(cap, 0, wx.LEFT | wx.RIGHT | wx.TOP, d(16))
        ss.Add(self.steps, 0, wx.EXPAND | wx.ALL, d(12))
        qrow = wx.BoxSizer(wx.HORIZONTAL)
        self.side_scan = chat_ui.Pill(side, "Tara", "ghost", size=(-1, 32), radius=9)
        self.side_volt = chat_ui.Pill(side, "Voltaj", "ghost", size=(-1, 32), radius=9)
        self.side_clear = chat_ui.Pill(side, "Yeni sohbet", "ghost", size=(-1, 32), radius=9)
        for b in (self.side_scan, self.side_volt, self.side_clear):
            qrow.Add(b, 1, wx.RIGHT, d(6))
        ss.Add(qrow, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, d(16))
        qrow2 = wx.BoxSizer(wx.HORIZONTAL)
        self.side_route = chat_ui.Pill(side, "Yolları çiz", "ghost", size=(-1, 32), radius=9)
        self.side_dsn = chat_ui.Pill(side, "DSN aktar", "ghost", size=(-1, 32), radius=9)
        for b in (self.side_route, self.side_dsn):
            qrow2.Add(b, 1, wx.RIGHT, d(6))
        ss.Add(qrow2, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, d(8))
        ss.AddStretchSpacer(1)
        self.apply_btn = chat_ui.Pill(side, "Uygula", "success", sub="Önce tasarımı onaylayın", radius=12, size=(-1, 56))
        self.apply_btn.Disable()
        ss.Add(self.apply_btn, 0, wx.EXPAND | wx.ALL, d(16))
        side.SetSizer(ss)
        side.SetMinSize(wx.Size(d(292), -1))
        self.side = side
        body.Add(side, 0, wx.EXPAND)
        root.Add(body, 1, wx.EXPAND)
        self.SetSizer(root)

        # --- olaylar
        for b in (self.send_btn,):
            b.Bind(wx.EVT_BUTTON, self.on_send)
        for b in (self.scan_btn, self.side_scan):
            b.Bind(wx.EVT_BUTTON, self.on_scan)
        for b in (self.volt_btn, self.side_volt):
            b.Bind(wx.EVT_BUTTON, self.on_voltage_dialog)
        for b in (self.clear_btn, self.side_clear):
            b.Bind(wx.EVT_BUTTON, self.on_new_chat)
        for b in (self.route_btn, self.side_route):
            b.Bind(wx.EVT_BUTTON, self.on_route_board)
        for b in (self.dsn_btn, self.side_dsn):
            b.Bind(wx.EVT_BUTTON, self.on_dsn)
        self.input.photo_btn.Bind(wx.EVT_BUTTON, self.on_photo)
        for b in (self.apply_btn, self.apply_inline):
            b.Bind(wx.EVT_BUTTON, self.on_apply)
        self.hide_btn.Bind(wx.EVT_BUTTON, self.on_hide)

    # ------------------------------------------------------------ uyum
    def _on_self_size(self, event):
        event.Skip()
        wx.CallAfter(self._adapt)

    def _adapt(self):
        """Panel boyutuna göre bileşenleri aç/kapat (geniş · dar · kompakt)."""
        try:
            w, h = self.GetClientSize()
        except RuntimeError:
            return
        wide = w >= self.FromDIP(self.WIDE)
        compact = h < self.FromDIP(self.COMPACT) + self.FromDIP(40)
        mode = (wide, compact)
        if mode == self._mode:
            return
        self._mode = mode
        self.side.Show(wide and not compact)
        self.apply_inline.Show(not wide and not compact)
        self.output.Show(not compact)
        self.chips.Show(not compact)
        for b in self.quick:
            b.Show(not wide)
        self.hint.Show(wide)
        self.Layout()

    def _suggest(self, prompt):
        self.input.SetValue(prompt)
        self.input.SetFocus()

    def _status(self, text):
        """Eski durum metnini: başlıktaki hap + yazı alanı üstündeki ipucuna böl."""
        raw = text or ""
        clean = chat_ui._clean_status(raw)
        if raw.startswith("\u23f3") or "bekleniyor" in raw:
            state = "busy"
        elif raw.startswith("\u274c") or raw.startswith("\u26a0"):
            state = "error"
        else:
            state = "ready"
        self.pill.set_state(state)
        self.hint.SetLabel(clean or "Enter gönderir · Shift+Enter yeni satır")
        self.chips.Layout()

    # --------------------------------------------------------- dock / gizle
    def sync_layout(self):
        if self._dock:
            self._dock.sync(force=True)

    def show_dock(self):
        if self._dock:
            self._dock.show(True)
        else:
            self.Show()

    def on_hide(self, event):
        """Dock'taysa dock'u, yüzen pencerede ise pencerenin kendisini gizler."""
        try:
            if self._dock:
                self._dock.show(False)
            else:
                top = wx.GetTopLevelParent(self)
                if isinstance(top, ChatFrame):
                    top.Hide()
                else:
                    self.Hide()
        except RuntimeError:
            pass

    def on_new_chat(self, event=None):
        """Yeni sohbet: konuşmayı, bağlamı ve bekleyen tasarımı sıfırlar; uçuştaki yanıtı yok sayar."""
        self._chat_gen += 1  # o an dönen bir API yanıtı yeni sohbete sızmasın
        self.output.clear()
        self._messages = [{"role": "system", "content": groq_llm.SYSTEM_PROMPT}]
        self._pending_spec = None
        self._last_assistant_text = ""
        self._design_ready = False
        self._set_busy(False)  # düğmeleri/giriş alanını geri aç (varsa yazıyor göstergesini kaldırır)
        self.input.SetValue("")
        self._update_memory_label()
        self.pill.set_state("ready")
        self.status_lbl.SetLabel("Yeni sohbet başlatıldı. Gereksinimlerinizi yazın veya fotoğraf yükleyin.")
        self.input.SetFocus()

    on_clear = on_new_chat  # eski ad uyumluluğu

    def _update_memory_label(self):
        n = max(0, len(self._messages) - 1)
        try:
            self.mem_label.SetLabel("Bağlam: %d mesaj" % n)
            self.bar.Layout()
        except RuntimeError:
            pass

    def _add_message(self, text, msg_type):
        self.output.add(text, msg_type)

    def _set_busy(self, busy, routing=False):
        self._busy = busy
        for b in (self.scan_btn, self.volt_btn, self.side_scan, self.side_volt,
                  self.route_btn, self.side_route, self.dsn_btn, self.side_dsn):
            b.Enable(not busy)
        self.input.Enable(not busy)
        if busy:
            self.apply_btn.Disable()
            self.apply_inline.Disable()
            if routing:
                self.steps.set_step(3)
                self.status_lbl.SetLabel("\u23f3 Yollar yönlendiriliyor (arka planda)...")
            else:
                self.output.show_typing()
                self.steps.set_step(1)
                self.status_lbl.SetLabel("\u23f3 API yanıt bekleniyor...")
        else:
            self.output.hide_typing()
            self._update_apply_button()

    def _update_apply_button(self):
        spec = self._pending_spec
        proposed = design_spec.assistant_proposed_design(self._last_assistant_text)
        self._design_ready = proposed or spec is not None
        if spec is not None:
            title = spec.get("title") or "tasarım"
            n = len(spec.get("components") or [])
            self.apply_btn.set_label("Tasarımı uygula", "%s · %d parça" % (title[:22], n))
            step, hint = 3, "JSON hazır! Uygula ile kartı çizin."
        elif self._design_ready:
            self.apply_btn.set_label("Onayla ve uygula", "Onaylıyorum yazın veya buraya basın")
            step, hint = 2, "Tasarım hazır. Onaylamak için “Onaylıyorum” yazın veya Uygula'ya basın."
        else:
            self.apply_btn.set_label("Uygula", "Önce tasarımı onaylayın")
            step, hint = 0, "Önce gereksinimlerinizi yazın..."
        ready = self._design_ready
        self.apply_btn.Enable(ready and not self._busy)
        self.apply_inline.Enable(ready and not self._busy)
        self.steps.set_step(step)
        self.status_lbl.SetLabel(hint)

    def on_voltage_dialog(self, event):
        dlg = VoltageIntentDialog(self, self)
        dlg.ShowModal()
        dlg.Destroy()

    def on_scan(self, event):
        board = pcbnew.GetBoard()
        snap = pcb_snapshot.build_expert_snapshot(board)
        self._add_message(snap, "system")

    # ------------------------------------------------------------ sohbet hafızası
    def _history_for_request(self):
        """
        Modele gidecek GEÇMİŞ (son kullanıcı mesajı hariç): system + önceki konuşma.
        * Geçmişte yalnız temiz metin tutulur (kart anlık görüntüsü her seferinde yeniden eklenir).
        * Son olandan önceki JSON'lu asistan yanıtları kısaltılır (token tasarrufu).
        * Toplam karakter bütçesini aşınca en eski mesajlar atılır.
        """
        msgs = self._messages[:-1] if self._messages and self._messages[-1].get("role") == "user" else list(self._messages)
        system, rest = msgs[:1], msgs[1:]
        last_json_idx = None
        for i in range(len(rest) - 1, -1, -1):
            if rest[i].get("role") == "assistant" and design_spec.extract_json_block(rest[i].get("content", "")):
                last_json_idx = i
                break
        out = []
        for i, m in enumerate(rest):
            content = m.get("content", "")
            if m.get("role") == "assistant" and i != last_json_idx and "```" in content:
                prose = design_spec.strip_json_block(content)
                content = (prose + "\n" if prose else "") + "[önceki JSON tasarım bloğu kısaltıldı]"
            out.append({"role": m.get("role"), "content": content})
        out = out[-HISTORY_MAX_MSGS:]
        total = sum(len(m["content"]) for m in out)
        while out and total > HISTORY_MAX_CHARS:
            total -= len(out[0]["content"])
            out.pop(0)
        while out and out[0]["role"] != "user":  # geçmiş bir kullanıcı mesajıyla başlasın
            out.pop(0)
        return system + out

    def _run_llm(self, user_block, display_user_text, json_mode=False, after_ok=None, vision=None):
        """
        user_block: modele GİDEN tam metin (kart anlık görüntüsü dahil) — geçmişe yazılmaz.
        display_user_text: geçmişe yazılan temiz kullanıcı metni.
        vision: {"b64": str, "prompt": str} verilirse görsel model çağrılır.
        """
        self._set_busy(True)
        self._messages.append({"role": "user", "content": display_user_text})
        gen = self._chat_gen
        history = self._history_for_request()
        self._update_memory_label()

        def worker():
            reply, err = None, None
            try:
                if vision:
                    msgs = [
                        {"role": "system", "content": "Sen elektronik devre analizi yapan, KiCad 8 bilen bir mühendissin. Türkçe yanıtla."},
                        groq_llm.image_user_message(vision["prompt"], vision["b64"], vision.get("mime", "image/jpeg")),
                    ]
                    reply, err = groq_llm.chat_completion(
                        msgs, json_mode=True, models=groq_llm.load_vision_models()
                    )
                else:
                    msgs = history + [{"role": "user", "content": user_block}]
                    extra = groq_llm.JSON_GENERATION_PROMPT if json_mode else None
                    reply, err = groq_llm.chat_completion(
                        msgs, extra_system=extra, json_mode=json_mode
                    )
            except Exception as ex:
                err = "Beklenmeyen hata: %s" % ex

            def finish():
                if not chat_ui._alive(self):  # panel bu arada yok edildiyse
                    return
                if gen != self._chat_gen:  # kullanıcı "Yeni sohbet" başlattı: bu yanıt eskide kaldı
                    return
                self._set_busy(False)
                if err:
                    self._add_message(err, "error")
                    self.pill.set_state("error")
                    if self._messages and self._messages[-1].get("role") == "user":
                        self._messages.pop()
                else:
                    self._messages.append({"role": "assistant", "content": reply})
                    self._last_assistant_text = reply
                    # Durumu BALONDAN ÖNCE güncelle: JSON geldiyse spec hazır olsun
                    spec = None
                    if json_mode or design_spec.extract_json_block(reply):
                        spec, _errs = design_spec.parse_from_assistant(reply)
                    self._pending_spec = spec  # JSON yoksa eski spec bayat kalmasın
                    shown = reply
                    if spec is not None:
                        prose = design_spec.strip_json_block(reply)
                        shown = (prose + "\n\n" if prose else "") + (
                            "✔ JSON hazır: %d bileşen, %d ağ, %d bölge."
                            % (
                                len(spec.get("components") or []),
                                len(spec.get("nets") or []),
                                len(spec.get("zones") or []),
                            )
                        )
                        for w in (spec.get("_warnings") or [])[:6]:
                            shown += "\n⚠ " + w
                        if not spec.get("nets"):
                            shown += "\n⚠ Ağ (nets) listesi yok: yollar otomatik çizilemez; yalnızca bileşenler yerleşir."
                    self._add_message(shown, "assistant")
                    self._update_apply_button()
                    if after_ok:
                        try:
                            after_ok(reply)
                        except Exception as ex:
                            import traceback
                            traceback.print_exc()
                            self._add_message("İşlem hatası: %s" % ex, "error")
                self._update_memory_label()
                if chat_ui._alive(self):
                    self.input.SetFocus()

            wx.CallAfter(finish)

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------ fotoğraftan devre
    def _prepare_image(self, path):
        """Görseli yükler, gerekirse küçültür, JPEG+base64 yapar. Dönüş: (b64, (w, h), mime, hata)."""
        ext = os.path.splitext(path)[1].lower()
        noisy = wx.LogNull()  # okunamayan görselde wx'in açılır uyarılarını bastır
        try:
            img = wx.Image(path)
            ok = img.IsOk()
        except Exception:
            img, ok = None, False
        del noisy
        if not ok:
            # wx okuyamadı (ör. webp): küçükse ham dosyayı gönder
            try:
                raw = open(path, "rb").read()
            except OSError as ex:
                return None, None, None, "Dosya okunamadı: %s" % ex
            mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                    ".webp": "image/webp", ".gif": "image/gif"}.get(ext)
            b64 = base64.b64encode(raw).decode("ascii")
            if mime is None or len(b64) > groq_llm.MAX_IMAGE_B64_BYTES:
                return None, None, None, (
                    "Görsel biçimi okunamadı veya çok büyük. PNG/JPG olarak kaydedip tekrar deneyin."
                )
            return b64, (0, 0), mime, None

        if img.HasAlpha():  # saydam PNG'yi beyaz zemine koy (JPEG alfa tutmaz)
            bmp = wx.Bitmap(img)
            flat = wx.Bitmap(img.GetWidth(), img.GetHeight())
            dc = wx.MemoryDC(flat)
            dc.SetBackground(wx.WHITE_BRUSH)
            dc.Clear()
            dc.DrawBitmap(bmp, 0, 0, True)
            dc.SelectObject(wx.NullBitmap)
            img = flat.ConvertToImage()

        w0, h0 = img.GetWidth(), img.GetHeight()
        for side in IMAGE_MAX_SIDES:
            cur = img.Copy()
            scale = min(1.0, float(side) / max(w0, h0))
            if scale < 1.0:
                cur.Rescale(max(1, int(w0 * scale)), max(1, int(h0 * scale)), wx.IMAGE_QUALITY_HIGH)
            cur.SetOption(wx.IMAGE_OPTION_QUALITY, 85)
            fd, tmp = tempfile.mkstemp(suffix=".jpg")
            os.close(fd)
            try:
                if not cur.SaveFile(tmp, wx.BITMAP_TYPE_JPEG):
                    continue
                with open(tmp, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
            finally:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            if len(b64) <= groq_llm.MAX_IMAGE_B64_BYTES:
                return b64, (cur.GetWidth(), cur.GetHeight()), "image/jpeg", None
        return None, None, None, "Görsel küçültülse bile çok büyük kaldı; daha küçük bir görsel deneyin."

    def on_photo(self, event=None):
        if self._busy or self._routing:
            return
        wildcard = (
            "Görseller|*.png;*.jpg;*.jpeg;*.bmp;*.gif;*.webp|Tüm dosyalar|*.*"
        )
        dlg = wx.FileDialog(
            self, "Devre fotoğrafı / şeması seç", wildcard=wildcard,
            style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
        )
        try:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = dlg.GetPath()
        finally:
            dlg.Destroy()

        b64, size, mime, err = self._prepare_image(path)
        if err:
            self._add_message(err, "error")
            return
        note = self.input.GetValue().strip()  # yazı alanındaki metin görsele not olur
        self.input.SetValue("")
        name = os.path.basename(path)
        dim = " (%d×%d)" % size if size and size[0] else ""
        shown = "Fotoğraf: %s%s" % (name, dim) + ("\nNot: %s" % note if note else "")
        self._add_message(shown, "user")
        prompt = groq_llm.VISION_PROMPT + ("\n\nKullanıcı notu: " + note if note else "")
        # Geçmişe yalnız METİN yazılır (görsel yok): sonraki sohbet metin modeliyle sürer.
        hist_text = "[Devre fotoğrafı yüklendi: %s]%s" % (name, (" " + note) if note else "")
        self._run_llm(
            None, hist_text, json_mode=True, after_ok=self._after_json,
            vision={"b64": b64, "prompt": prompt, "mime": mime},
        )

    def _request_json_from_llm(self, after_ok=None):
        board = pcbnew.GetBoard()
        ctx = pcb_snapshot.build_expert_snapshot(board, max_chars=3500)
        user_text = "Onaylıyorum. Tartıştığımız tasarımı uygulanabilir JSON olarak üret."
        user_block = "[Güncel PCB]\n%s\n\n[Kullanıcı — ONAY]\n%s" % (ctx, user_text)
        self._add_message(user_text, "user")
        self._run_llm(user_block, user_text, json_mode=True, after_ok=after_ok)

    def _after_json(self, reply):
        """JSON yanıtı geldikten sonra: çözümle -> durum -> çizim onayı."""
        sp, errs = design_spec.parse_from_assistant(reply)
        if sp is None:
            self._pending_spec = None
            self._add_message(
                (errs[0] if errs else "JSON çözümlenemedi.")
                + "\n«Uygula»ya basarak JSON'u yeniden isteyebilirsiniz.",
                "error",
            )
            self.pill.set_state("error")
            return
        self._pending_spec = sp
        self._update_apply_button()
        if wx.MessageBox(
            "JSON hazır. Karta şimdi çizilsin mi?",
            "Çizim",
            wx.YES_NO | wx.ICON_QUESTION,
        ) == wx.YES:
            self._apply_spec_to_board(sp)

    def _apply_spec_to_board(self, spec):
        board = pcbnew.GetBoard()
        if board is None:
            wx.MessageBox("Açık bir PCB kartı gerekli.", "Uygula", wx.OK | wx.ICON_WARNING)
            return
        bm = spec.get("board_mm") or {}
        n_nets = len(spec.get("nets") or [])
        repl = pcb_apply.existing_refs_in_spec(board, spec)
        warn = ""
        if repl:
            warn += "\n⚠ Kartta zaten olan %d parça SİLİNİP yeniden yerleştirilecek: %s%s" % (
                len(repl), ", ".join(repl[:8]), " …" if len(repl) > 8 else "")
        warn += "\n⚠ Eklenti değişiklikleri Geri Al ile tam geri alınamayabilir; önce kartı kaydedin."
        msg = (
            "Karta çizilecek:\n"
            "• Kenar: %.0f×%.0f mm, %d katman\n"
            "• %d bileşen\n"
            "• %s\n%s\n\n"
            "Devam?"
        ) % (
            float(bm.get("width", 50)),
            float(bm.get("height", 50)),
            int(spec.get("copper_layers", 2)),
            len(spec.get("components") or []),
            ("%d ağ — yollar (iz/via) otomatik yönlendirilecek" % n_nets) if n_nets
            else "iz/via/zone (ağ listesi yok: yol yönlendirme yapılmayacak)",
            warn,
        )
        if wx.MessageBox(msg, "🎨 Tasarımı Uygula", wx.YES_NO | wx.ICON_QUESTION) != wx.YES:
            return
        self._set_busy(True)
        logs, errors = [], []
        try:
            logs, errors = pcb_apply.apply_design(board, spec)
        except Exception as ex:  # tek bir hatalı alan tüm arayüzü kilitlemesin
            import traceback
            traceback.print_exc()
            errors.append("Çizim sırasında hata: %s" % ex)
        finally:
            self._set_busy(False)
        if logs:
            self._add_message("\n".join(l for l in logs if l), "system")
        if errors:
            self._add_message("\n".join(errors), "error")
        self._update_apply_button()
        try:
            frame = get_pcb_edit_frame()
            if frame:
                frame.Refresh()
                frame.Update()
        except Exception:
            pass
        if spec.get("nets"):
            self._start_routing(spec)

    # ------------------------------------------------------------ yol (PCB routing)
    def _start_routing(self, spec=None, skip_routed=False):
        """
        spec verilirse: spec['nets'] ağlarını yönlendirir (az önce yerleşen tasarım).
        spec yoksa: karttaki, henüz izi olmayan ağları yönlendirir (skip_routed=True).
        Hesap arka plan iş parçacığında; karta yazma ana iş parçacığında yapılır.
        """
        if self._routing or self._busy:
            return
        board = pcbnew.GetBoard()
        if board is None:
            wx.MessageBox("Açık bir PCB kartı gerekli.", "Yolları çiz", wx.OK | wx.ICON_WARNING)
            return
        try:
            data = pcb_apply.collect_routing_input(board, spec, skip_routed=skip_routed)
        except Exception as ex:
            import traceback
            traceback.print_exc()
            self._add_message("Yönlendirme girdisi okunamadı: %s" % ex, "error")
            return
        if not data["pads"]:
            self._add_message("Kartta pad bulunamadı; yönlendirilecek bir şey yok.", "system")
            return
        if data["route_nets"] is not None and not data["route_nets"]:
            extra = ""
            if data["skipped"]:
                extra = "\n(İzi olduğu için atlananlar: %s)" % ", ".join(sorted(data["skipped"])[:10])
            self._add_message(
                "Yönlendirilecek ağ yok: pad'lere ağ atanmamış ya da tüm ağlarda iz var." + extra,
                "system",
            )
            return

        cfg = autoroute.RouteConfig(**data["config_kwargs"])
        n_nets = len(data["route_nets"]) if data["route_nets"] is not None else "tüm"
        self._add_message(
            "Yollar yönlendiriliyor (%s ağ, %d katman). Büyük kartlarda birkaç on saniye sürebilir…"
            % (n_nets, cfg.layers),
            "system",
        )
        self._routing = True
        self._set_busy(True, routing=True)

        def worker():
            res, err = None, None
            try:
                res = autoroute.route(
                    data["board_rect"], data["pads"], data["obstacles"],
                    route_nets=data["route_nets"], net_widths=data["net_widths"], config=cfg,
                )
            except Exception as ex:
                import traceback
                traceback.print_exc()
                err = "Yönlendirme hatası: %s" % ex
            wx.CallAfter(finish, res, err)

        def finish(res, err):
            self._routing = False
            if not chat_ui._alive(self):
                return
            self._set_busy(False)
            if err:
                self._add_message(err, "error")
                self.pill.set_state("error")
                return
            try:
                logs = pcb_apply.add_routes(pcbnew.GetBoard(), res, cfg.signal_width_mm)
            except Exception as ex:
                import traceback
                traceback.print_exc()
                self._add_message("İzler karta eklenemedi: %s" % ex, "error")
                return
            lines = list(logs)
            lines.append(
                "Ağlar: %d/%d tam yönlendirildi (%d deneme, %.1f sn)."
                % (res["routed"], res["total"], res["attempts"], res["seconds"])
            )
            if data["skipped"]:
                lines.append("İzi olduğu için atlanan ağlar: %s" % ", ".join(sorted(data["skipped"])[:10]))
            self._add_message("\n".join(lines), "system")
            if res["failed"]:
                fl = ["Bağlanamayan %d bağlantı:" % len(res["failed"])]
                for f in res["failed"][:10]:
                    fl.append("  • %s: %s ↔ %s" % (f["net"], f["from"], f["to"]))
                if len(res["failed"]) > 10:
                    fl.append("  … (+%d)" % (len(res["failed"]) - 10))
                fl.append(
                    "Öneri: kartı büyütün / bileşenleri aralayın, 2 katman kullanın veya «DSN» ile "
                    "Freerouting'e aktarın."
                )
                self._add_message("\n".join(fl), "error")
            try:
                frame = get_pcb_edit_frame()
                if frame:
                    frame.Refresh()
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def on_route_board(self, event=None):
        """Karttaki henüz izi olmayan ağları yönlendirir."""
        self._start_routing(None, skip_routed=True)

    def on_dsn(self, event=None):
        """Specctra DSN dışa aktar (Freerouting vb.). Sonuç .ses dosyası KiCad'e geri alınabilir."""
        board = pcbnew.GetBoard()
        path, err = pcb_apply.export_specctra_dsn(board)
        if err:
            self._add_message(err, "error")
            return
        self._add_message(
            "DSN dosyası yazıldı:\n%s\n\n"
            "Freerouting ile yönlendirip çıkan .ses dosyasını KiCad'de "
            "Dosya → İçe Aktar → Specctra Oturumu ile geri alabilirsiniz." % path,
            "system",
        )

    def on_apply(self, event):
        if self._busy or self._routing:
            return
        spec = self._pending_spec
        if spec is None:
            spec, errs = design_spec.parse_from_assistant(self._last_assistant_text)

        if spec is not None:
            self._apply_spec_to_board(spec)
            return

        if not self._design_ready:
            wx.MessageBox(
                "Henüz onaylanacak bir tasarım yok.\n\n"
                "Önce gereksinimlerinizi yazın, sonra 'Onaylıyorum' deyin.",
                "Uygula",
                wx.OK | wx.ICON_INFORMATION,
            )
            return

        if wx.MessageBox(
            "Tasarımı onaylayıp JSON üretmek istiyor musunuz?",
            "JSON Üret",
            wx.YES_NO | wx.ICON_QUESTION,
        ) != wx.YES:
            return

        self._request_json_from_llm(after_ok=self._after_json)

    def on_send(self, event=None):
        text = self.input.GetValue().strip()
        if not text or self._busy:
            return

        board = pcbnew.GetBoard()
        ctx = pcb_snapshot.build_expert_snapshot(board)
        json_mode = design_spec.is_approval_message(text)

        if json_mode:
            ctx = pcb_snapshot.build_expert_snapshot(board, max_chars=3500)
            user_block = "[Güncel PCB]\n%s\n\n[Kullanıcı — TASARIM ONAYI]\n%s" % (ctx, text)
        else:
            user_block = "[Güncel PCB]\n%s\n\n[Kullanıcı]\n%s" % (ctx, text)

        self._add_message(text, "user")
        self.input.SetValue("")

        if json_mode:
            self._run_llm(user_block, text, json_mode=True, after_ok=self._after_json)
        else:
            self._run_llm(user_block, text, json_mode=False)


class ChatFrame(wx.Frame):
    """Yedek pencere - modern başlık çubuğu."""

    def __init__(self):
        style = wx.DEFAULT_FRAME_STYLE | wx.STAY_ON_TOP
        super().__init__(None, title="AI PCB Asistanı", style=style, size=(520, 450), name=FRAME_NAME)
        self.SetBackgroundColour(Theme.BG_DARK)
        
        # Gradient panel
        self.panel = DockedChatPanel(self, dock_at_bottom=False)
        _sz = wx.BoxSizer(wx.VERTICAL)
        _sz.Add(self.panel, 1, wx.EXPAND)
        self.SetSizer(_sz)
        self.SetMinSize(wx.Size(560, 360))

        self.Bind(wx.EVT_CLOSE, self.on_close)

    def on_close(self, event):
        self.Hide()
        event.Veto()


def _find_live_fallback_frames():
    """Modül yeniden yüklense bile ekranda kalan yüzen pencereleri bulur."""
    out = []
    for tlw in wx.GetTopLevelWindows():
        try:
            if tlw.GetName() == FRAME_NAME:
                out.append(tlw)
        except RuntimeError:
            continue
    return out


def _show_ui(pcb_report):
    """Tekil (singleton) gösterim: en fazla BİR panel / BİR yüzen pencere."""
    global _docked_panel, _fallback_frame, _show_pending
    _show_pending = False
    parent = get_pcb_edit_frame()

    if parent is not None:
        # Yüzen yedek pencere kaldıysa kapat (dock varken gerekmez)
        for fr in _find_live_fallback_frames():
            try:
                fr.Destroy()
            except Exception:
                pass
        _fallback_frame = None

        # Modül global'i yeniden yüklemede sıfırlanır; asıl kaynak = pencere adı
        existing = [
            w for w in parent.GetChildren()
            if chat_ui._alive(w) and w.GetName() == PANEL_NAME
        ]
        keep = None
        if (
            _docked_panel is not None
            and chat_ui._alive(_docked_panel)
            and _docked_panel in existing
        ):
            keep = _docked_panel
        elif existing and isinstance(existing[-1], DockedChatPanel):
            keep = existing[-1]  # aynı sınıf: yeniden kullan
        # keep dışındaki tüm eski/duplike panelleri temizle
        chat_ui.purge_stale_panels(parent, PANEL_NAME, keep=keep)
        if keep is None:
            keep = DockedChatPanel(parent, dock_at_bottom=True)
        _docked_panel = keep
        if pcb_report:
            _docked_panel._add_message(pcb_report, "system")
        _docked_panel.show_dock()
        return

    # --- Yüzen pencere (PCB çerçevesi bulunamadı)
    frames = _find_live_fallback_frames()
    if _fallback_frame is not None and chat_ui._alive(_fallback_frame):
        keep = _fallback_frame
    elif frames:
        keep = frames[0]
    else:
        keep = None
    for fr in frames:
        if fr is not keep:
            try:
                fr.Destroy()
            except Exception:
                pass
    if keep is None or not isinstance(keep, ChatFrame):
        keep = ChatFrame()
    _fallback_frame = keep
    if pcb_report:
        _fallback_frame.panel._add_message(pcb_report, "system")
    _fallback_frame.Show()
    _fallback_frame.Raise()


class MerhabaLLM(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = "🤖 AI PCB Asistanı"
        self.category = "AITools"
        self.description = "Modern AI asistan - Grok/Groq ile PCB tasarımı"
        self.show_toolbar_button = True
        self.icon_file_name = ""

    def Run(self):
        board = pcbnew.GetBoard()
        report = list_pcb_components(board)
        k = groq_llm.load_groq_api_key()
        if k:
            print("[merhabaa_llm] Grok API anahtarı yüklendi (%d karakter)." % len(k))
        else:
            print(
                "[merhabaa_llm] Grok anahtarı YOK. Beklenen dosya:\n  %s"
                % groq_llm.expected_key_file_path()
            )
        global _show_pending
        if _show_pending:  # hızlı çift tıklama / çift tetik -> tek pencere
            return
        _show_pending = True
        wx.CallAfter(_show_ui, report)


# Not: Kayıt işlemi __init__.py içinde yapılıyor
# MerhabaLLM().register()
