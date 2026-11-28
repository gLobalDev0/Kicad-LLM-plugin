# -*- coding: utf-8 -*-
"""design_spec JSON'unu açık KiCad PCB kartına uygular."""

import glob
import os
import platform
import re

import pcbnew


def _find_fp_root():
    """KiCad footprint kütüphane kökünü bulur (sürüm/işletim sistemi bağımsız)."""
    cands = []
    # KICAD<sürüm>_FOOTPRINT_DIR: en yeni sürüm önce. Sabit (9, 8, 7) listesi KiCad 10'u kaçırıyordu.
    versioned = []
    for k, v in os.environ.items():
        m = re.match(r"^KICAD(\d+)_FOOTPRINT_DIR$", k)
        if m and v:
            versioned.append((int(m.group(1)), v))
    cands += [v for _, v in sorted(versioned, reverse=True)]
    sysname = platform.system()
    if sysname == "Windows":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            cands += sorted(glob.glob(os.path.join(base, "KiCad", "*", "share", "kicad", "footprints")), reverse=True)
    elif sysname == "Darwin":
        cands.append("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
    else:
        cands += ["/usr/share/kicad/footprints", "/usr/local/share/kicad/footprints",
                  "/var/lib/flatpak/app/org.kicad.KiCad/current/active/files/share/kicad/footprints",
                  "/snap/kicad/current/usr/share/kicad/footprints"]
    for c in cands:
        if c and os.path.isdir(c):
            return c
    return cands[0] if cands else ""


KICAD_FP_ROOT = _find_fp_root()

# type -> (pretty klasörü, footprint adı) — KiCad 8 standart kütüphaneler
FOOTPRINT_MAP = {
    "resistor": ("Resistor_SMD.pretty", "R_0805_2012Metric"),
    "inductor": ("Inductor_SMD.pretty", "L_0805_2012Metric"),
    "diode": ("Diode_SMD.pretty", "D_SOD-123"),
    "capacitor": ("Capacitor_SMD.pretty", "C_0805_2012Metric"),
    "capacitor_electrolytic": ("Capacitor_SMD.pretty", "CP_Elec_6.3x7.7"),
    "regulator_linear": ("Package_TO_SOT_THT.pretty", "TO-220-3_Vertical"),
    "regulator_smd": ("Package_TO_SOT_SMD.pretty", "SOT-223-3_TabPin2"),
    "dc_dc": ("Package_TO_SOT_SMD.pretty", "SOT-223-3_TabPin2"),
    "connector": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical"),
    "connector_in": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical"),
    "connector_out": ("Connector_PinHeader_2.54mm.pretty", "PinHeader_1x02_P2.54mm_Vertical"),
    "generic": ("Resistor_SMD.pretty", "R_0805_2012Metric"),
}

# LibNick:FootprintName -> (pretty, name)
FOOTPRINT_ALIASES = {
    "package_to_sot_tht:to-220-3_vertical": ("Package_TO_SOT_THT.pretty", "TO-220-3_Vertical"),
    "package_to_sot_smd:sot-223-3_tabpin2": ("Package_TO_SOT_SMD.pretty", "SOT-223-3_TabPin2"),
    "capacitor_smd:c_0805_2012metric": ("Capacitor_SMD.pretty", "C_0805_2012Metric"),
    "resistor_smd:r_0805_2012metric": ("Resistor_SMD.pretty", "R_0805_2012Metric"),
    "inductor_smd:l_0805_2012metric": ("Inductor_SMD.pretty", "L_0805_2012Metric"),
    "diode_smd:d_sod-123": ("Diode_SMD.pretty", "D_SOD-123"),
}

LAYER_ALIASES = {
    "f.cu": pcbnew.F_Cu,
    "fcu": pcbnew.F_Cu,
    "top": pcbnew.F_Cu,
    "b.cu": pcbnew.B_Cu,
    "bcu": pcbnew.B_Cu,
    "bottom": pcbnew.B_Cu,
    "in1.cu": getattr(pcbnew, "In1_Cu", pcbnew.F_Cu),
    "in2.cu": getattr(pcbnew, "In2_Cu", pcbnew.B_Cu),
}

# Güç akışı yerleşimi (tahta genişliğine göre x oranı)
_FLOW_X = {
    "connector_in": 0.08,
    "dc_dc": 0.28,
    "regulator_linear": 0.52,
    "regulator_smd": 0.52,
    "connector_out": 0.88,
    "capacitor": 0.45,
    "capacitor_electrolytic": 0.45,
    "resistor": 0.60,
}


def _mm_pos(x_mm, y_mm):
    return pcbnew.VECTOR2I(pcbnew.FromMM(float(x_mm)), pcbnew.FromMM(float(y_mm)))


def _layer_id(name, default=pcbnew.F_Cu):
    if name is None:
        return default
    return LAYER_ALIASES.get(str(name).strip().lower().replace(" ", ""), default)


def _get_or_create_net(board, netname):
    netname = (netname or "").strip()
    if not netname or netname == "(boş)":
        return None
    net = board.FindNet(netname)
    if net is not None:
        return net
    try:
        net = pcbnew.NETINFO_ITEM(board, netname)
        board.Add(net)
        return net
    except Exception:
        return None


def _pretty_folder(lib_nick):
    """Connector_PinHeader_2.54mm -> Connector_PinHeader_2.54mm.pretty"""
    nick = lib_nick.strip()
    if nick.endswith(".pretty"):
        return nick
    if ":" in nick:
        nick = nick.split(":", 1)[0]
    return nick + ".pretty"


def _parse_footprint_field(fp_str):
    """
    Package_TO_SOT_THT:TO-220-3_Vertical
    veya Package_TO_SOT_THT.pretty/TO-220-3_Vertical
    """
    if not fp_str:
        return None, None
    s = str(fp_str).strip()
    key = s.lower().replace(".pretty", "").replace("/", ":")
    if key in FOOTPRINT_ALIASES:
        return FOOTPRINT_ALIASES[key]
    if ":" in s:
        lib, name = s.split(":", 1)
        return _pretty_folder(lib), name.strip()
    if "/" in s:
        lib, name = s.rsplit("/", 1)
        return _pretty_folder(lib), name.replace(".kicad_mod", "").strip()
    return None, None


def _try_load(lib, name):
    if not KICAD_FP_ROOT or not os.path.isdir(KICAD_FP_ROOT):
        return None, (
            "Footprint kütüphane klasörü bulunamadı (%r). KICAD<SÜRÜM>_FOOTPRINT_DIR ortam "
            "değişkenini (ör. KICAD9_FOOTPRINT_DIR) KiCad'in footprints klasörüne ayarlayın." % KICAD_FP_ROOT
        )
    path = os.path.join(KICAD_FP_ROOT, lib)
    if not os.path.isdir(path):
        return None, "Kütüphane yok: %s" % path
    try:
        fp = pcbnew.FootprintLoad(path, name)
    except Exception as ex:
        return None, "Footprint yüklenemedi: %s:%s (%s)" % (lib, name, ex)
    if fp is None:
        return None, "Footprint yüklenemedi: %s:%s" % (lib, name)
    return fp, None


def _load_footprint(comp):
    """Önce LLM'in verdiği footprint; olmazsa type'a göre güvenli varsayılan."""
    fp_field = comp.get("footprint") or comp.get("fp")
    lib, name = _parse_footprint_field(fp_field)
    first_err = None
    if lib and name:
        fp, err = _try_load(lib, name)
        if fp is not None:
            return fp, None
        first_err = err
    ctype = (comp.get("type") or "generic").lower().replace("-", "_")
    dlib, dname = FOOTPRINT_MAP.get(ctype, FOOTPRINT_MAP["generic"])
    fp, err = _try_load(dlib, dname)
    if fp is not None:
        if first_err:
            print("[pcb_apply] %s -> varsayılan %s:%s kullanıldı" % (first_err, dlib, dname))
        comp["_fallback_note"] = "yedek footprint %s" % dname
        return fp, None
    return None, first_err or err


def _set_rotation(footprint, rot_deg):
    try:
        deg = float(rot_deg or 0)
    except (TypeError, ValueError):
        deg = 0.0
    if hasattr(pcbnew, "EDA_ANGLE"):
        footprint.SetOrientation(pcbnew.EDA_ANGLE(deg, pcbnew.DEGREES_T))
    else:
        footprint.SetOrientation(int(deg * 10))


def _enable_render_layers(board):
    """F.Mask / B.Mask / Silk — 3D ve editörde gerçekçi kart görünümü."""
    lines = []
    try:
        enabled = board.GetEnabledLayers()
        vis = board.GetVisibleLayers()
        for attr in ("FrontMask", "BackMask", "FrontSilk", "BackSilk", "FrontPaste", "BackPaste"):
            fn = getattr(pcbnew.LSET, attr, None)
            if callable(fn):
                mask = fn()
                enabled = enabled.AddLayerSet(mask)
                vis = vis.AddLayerSet(mask)
        board.SetEnabledLayers(enabled)
        board.SetVisibleLayers(vis)
        lines.append("Mask/Silk/Paste katmanları etkinleştirildi.")
    except Exception as e:
        lines.append("Katman etkinleştirme: %s" % e)

    try:
        if hasattr(board, "SetSolderMaskMinWidth"):
            board.SetSolderMaskMinWidth(pcbnew.FromMM(0.0))
    except Exception:
        pass
    return lines


_DEFAULT_SIZE_MM = {  # type -> kaba kaplama (w, h) mm; footprint adı bilinmiyorsa kullanılır
    "resistor": (3.6, 2.2), "capacitor": (3.6, 2.2), "inductor": (3.6, 2.2),
    "diode": (4.6, 2.4), "capacitor_electrolytic": (8.0, 8.0),
    "regulator_linear": (10.6, 5.2), "regulator_smd": (7.6, 7.2), "dc_dc": (7.6, 7.2),
    "connector": (3.8, 6.2), "connector_in": (3.8, 6.2), "connector_out": (3.8, 6.2),
    "generic": (4.0, 3.0),
}


def _est_size_mm(comp):
    """
    Footprint yüklenmeden ÖNCE çakışmayı ölçmek için kaba (biraz geniş) kaplama alanı.
    Gerçek courtyard değildir; yalnızca parçaların üst üste binmesini önlemek içindir.
    """
    name = str(comp.get("footprint") or comp.get("fp") or "")
    m = re.search(r"PinHeader_(\d+)x(\d+)", name)
    if m:
        cols, rows = int(m.group(1)), int(m.group(2))
        return cols * 2.54 + 1.2, rows * 2.54 + 1.2
    m = re.search(r"CP_Elec_(\d+(?:\.\d+)?)x", name)
    if m:
        d = float(m.group(1)) + 1.6
        return d, d
    if "TO-220" in name:
        return 10.6, 5.2
    if "SOT-223" in name:
        return 7.6, 7.2
    ctype = str(comp.get("type") or "generic").lower().replace("-", "_")
    return _DEFAULT_SIZE_MM.get(ctype, _DEFAULT_SIZE_MM["generic"])


def _boxes_overlap(a, b, margin):
    """a, b: (cx, cy, w, h)"""
    return (abs(a[0] - b[0]) < (a[2] + b[2]) / 2.0 + margin
            and abs(a[1] - b[1]) < (a[3] + b[3]) / 2.0 + margin)


def _nudge_free(comp, obstacles, board_w, board_h, margin, step=1.0, max_r=60):
    """comp'u en yakın boş noktaya kaydırır (halka halka arama). Bulamazsa None."""
    w, h = _est_size_mm(comp)
    x0, y0 = float(comp["x_mm"]), float(comp["y_mm"])

    def inside(x, y):
        return (w / 2.0 <= x <= board_w - w / 2.0) and (h / 2.0 <= y <= board_h - h / 2.0)

    def free(x, y):
        return all(not _boxes_overlap((x, y, w, h), o, margin) for o in obstacles)

    if free(x0, y0):
        return x0, y0
    for r in range(1, max_r + 1):
        ring = []
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if max(abs(dx), abs(dy)) == r:
                    ring.append(((dx * step) ** 2 + (dy * step) ** 2, dx * step, dy * step))
        ring.sort()
        for _, dx, dy in ring:
            x, y = x0 + dx, y0 + dy
            if inside(x, y) and free(x, y):
                return x, y
    return None


def resolve_component_positions(spec, margin_mm=1.0):
    """
    Bileşen koordinatlarını çözer; spec'i yerinde günceller. Dönüş: uyarı satırları (list[str]).

    1) Çapasız bileşenler: verilen x/y korunur; eksikse güç akışı oranıyla yerleşir.
    2) Çapalı (anchor_ref + offset_mm) bileşenler: çapa LİSTEDE SONRA gelse de, zincirleme olsa da çözülür
       (eski sürüm yalnız önceden tanımlı çapayı görüyor, aksi halde çapayı SESSİZCE yok sayıyordu).
    3) Çakışma: açık x/y VERİLMEMİŞ (güç akışı) ve çapalı bileşenler, çakışırsa en yakın boş noktaya kayar.
       LLM'in açıkça verdiği koordinatlara dokunulmaz (sabit engel sayılır).
    """
    warns = []
    board_mm = spec.get("board_mm") or {}
    w = float(board_mm.get("width", 50))
    h = float(board_mm.get("height", 50))
    y_rail = h * 0.5
    comps = [c for c in (spec.get("components") or []) if isinstance(c, dict)]
    by_ref = {}
    for c in comps:
        ref = c.get("ref")
        if ref and ref not in by_ref:
            by_ref[ref] = c

    def flow_default(c):
        ctype = (c.get("type") or "generic").lower().replace("-", "_")
        c["x_mm"] = w * _FLOW_X.get(ctype, 0.5)
        c["y_mm"] = y_rail

    fixed, movable, anchored = [], [], []
    for c in comps:
        anchor = c.get("anchor_ref")
        if anchor and anchor == c.get("ref"):
            warns.append("%s: anchor_ref kendisi olamaz — yok sayıldı." % anchor)
            anchor = None
        if anchor and anchor in by_ref:
            anchored.append(c)
            continue
        if anchor:
            warns.append("%s: anchor_ref '%s' listede yok — normal yerleşim kullanıldı." % (c.get("ref", "?"), anchor))
        has_x, has_y = c.get("x_mm") is not None, c.get("y_mm") is not None
        if not has_x and not has_y:
            flow_default(c)
            movable.append(c)
        else:
            if not has_x:
                c["x_mm"] = w * 0.5
            if not has_y:
                c["y_mm"] = y_rail
            fixed.append(c)

    resolved = set(id(c) for c in fixed + movable)
    pending = list(anchored)
    while pending:
        progressed = False
        for c in list(pending):
            a = by_ref[c["anchor_ref"]]
            if id(a) not in resolved:
                continue
            off = c.get("offset_mm") or [-3.0, -4.0]
            try:
                ox, oy = float(off[0]), float(off[1])
            except (TypeError, IndexError, ValueError):
                ox, oy = -3.0, -4.0
            c["x_mm"] = float(a.get("x_mm", w * 0.5)) + ox
            c["y_mm"] = float(a.get("y_mm", y_rail)) + oy
            resolved.add(id(c))
            movable.append(c)
            pending.remove(c)
            progressed = True
        if not progressed:  # döngüsel çapa (A->B->A): kır
            for c in pending:
                warns.append("%s: anchor_ref döngüsü — normal yerleşim kullanıldı." % c.get("ref", "?"))
                flow_default(c)
                resolved.add(id(c))
                movable.append(c)
            break

    obstacles = [(float(c["x_mm"]), float(c["y_mm"])) + _est_size_mm(c) for c in fixed]
    for c in movable:
        spot = _nudge_free(c, obstacles, w, h, margin_mm)
        if spot is None:
            warns.append("%s: boş yer bulunamadı (kart çok dar) — çakışabilir; kartı büyütün." % c.get("ref", "?"))
            spot = (float(c["x_mm"]), float(c["y_mm"]))
        else:
            if abs(spot[0] - float(c["x_mm"])) > 1e-9 or abs(spot[1] - float(c["y_mm"])) > 1e-9:
                c["_nudged"] = True
            c["x_mm"], c["y_mm"] = spot
        obstacles.append((spot[0], spot[1]) + _est_size_mm(c))
    return warns


def _edge_cut_count(board):
    n = 0
    try:
        for d in board.GetDrawings():
            try:
                if d.GetLayer() == pcbnew.Edge_Cuts:
                    n += 1
            except Exception:
                pass
    except Exception:
        pass
    return n


def _add_board_outline(board, w_mm, h_mm):
    if _edge_cut_count(board) > 0:
        return "Kenar çizgisi zaten var; yeni dikdörtgen eklenmedi."
    w_mm, h_mm = float(w_mm), float(h_mm)
    corners = [(0, 0), (w_mm, 0), (w_mm, h_mm), (0, h_mm), (0, 0)]
    for i in range(len(corners) - 1):
        x1, y1 = corners[i]
        x2, y2 = corners[i + 1]
        seg = pcbnew.PCB_SHAPE(board)
        seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
        seg.SetLayer(pcbnew.Edge_Cuts)
        seg.SetStart(_mm_pos(x1, y1))
        seg.SetEnd(_mm_pos(x2, y2))
        seg.SetWidth(pcbnew.FromMM(0.12))
        board.Add(seg)
    return "Tahta kenarı %.1f x %.1f mm (Edge.Cuts)" % (w_mm, h_mm)


def _set_copper_layer_count(board, n):
    n = int(n)
    fn = getattr(board, "SetCopperLayerCount", None)
    if not callable(fn):
        return "Katman sayısı API yok; hedef: %d katman." % n
    try:
        fn(n)
        return "Bakır katman sayısı: %d" % n
    except Exception as e:
        return "Katman ayarı başarısız: %s" % e


def _remove_footprints_by_ref(board, refs):
    refs = set(refs)
    removed = 0
    fn = getattr(board, "GetFootprints", None)
    if not callable(fn):
        return 0
    for fp in list(fn()):
        try:
            if fp.GetReference() in refs:
                board.Remove(fp)
                removed += 1
        except Exception:
            pass
    return removed


def _place_component(board, comp, assign_comp_net=True):
    ref = (comp.get("ref") or "U?").strip()
    val = comp.get("value") or ref
    x = float(comp.get("x_mm", 5))
    y = float(comp.get("y_mm", 5))
    rot = comp.get("rot_deg", 0)
    fp_field = comp.get("footprint") or comp.get("type")

    fp, err = _load_footprint(comp)
    if err:
        return None, err

    board.Add(fp)
    fp.SetReference(ref)
    fp.SetValue(str(val)[:80])
    fp.SetPosition(_mm_pos(x, y))
    _set_rotation(fp, rot)

    lib_id = comp.get("footprint") or ""
    if lib_id and ":" in lib_id and not comp.get("_fallback_note") and hasattr(fp, "SetFPID"):
        try:
            fp.SetFPID(pcbnew.LIB_ID(lib_id.split(":")[0], lib_id.split(":")[-1]))
        except Exception:
            pass

    net = comp.get("net") if assign_comp_net else None
    if net:
        ni = _get_or_create_net(board, net)
        if ni:
            for pad in fp.Pads():
                try:
                    pad.SetNet(ni)
                except Exception:
                    pass

    fp_name = comp.get("footprint") or comp.get("type", "?")
    note = " (%s)" % comp["_fallback_note"] if comp.get("_fallback_note") else ""
    return fp, "%s @ %.1f,%.1f mm [%s]%s" % (ref, x, y, fp_name, note)


def _add_track(board, tr, default_width_mm):
    pts = tr.get("points_mm") or tr.get("points") or []
    norm = []
    for p in pts:
        if isinstance(p, dict):
            p = (p.get("x_mm", p.get("x")), p.get("y_mm", p.get("y")))
        try:
            norm.append((float(p[0]), float(p[1])))
        except (TypeError, ValueError, IndexError):
            continue
    pts = norm
    if len(pts) < 2:
        return "İz atlandı (en az 2 geçerli nokta gerekir)."
    width = float(tr.get("width_mm", default_width_mm))
    layer = _layer_id(tr.get("layer"))
    net = _get_or_create_net(board, tr.get("net"))
    added = 0
    for i in range(len(pts) - 1):
        p0, p1 = pts[i], pts[i + 1]
        seg = pcbnew.PCB_TRACK(board)
        seg.SetStart(_mm_pos(p0[0], p0[1]))
        seg.SetEnd(_mm_pos(p1[0], p1[1]))
        seg.SetWidth(pcbnew.FromMM(width))
        seg.SetLayer(layer)
        if net:
            seg.SetNet(net)
        board.Add(seg)
        added += 1
    return "%d iz (%s)" % (added, tr.get("net") or "-")


def _add_via(board, via, defaults):
    x = float(via.get("x_mm", 0))
    y = float(via.get("y_mm", 0))
    d = float(via.get("diameter_mm", defaults.get("diameter_mm", 0.5)))
    drill = float(via.get("drill_mm", defaults.get("drill_mm", 0.3)))
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(_mm_pos(x, y))
    v.SetWidth(pcbnew.FromMM(d))
    v.SetDrill(pcbnew.FromMM(drill))
    net = _get_or_create_net(board, via.get("net"))
    if net:
        v.SetNet(net)
    board.Add(v)
    return "Via %.1f,%.1f" % (x, y)


def _apply_silk_labels(board, spec):
    """Referans yazılarını (F.SilkS) çakışmayacak koordinatlara taşır."""
    labels = spec.get("silk_labels") or []
    if not labels:
        return []
    fn = getattr(board, "GetFootprints", None)
    if not callable(fn):
        return []
    by_ref = {fp.GetReference(): fp for fp in fn()}
    lines = []
    for item in labels:
        ref = (item.get("ref") or "").strip()
        fp = by_ref.get(ref)
        if fp is None:
            continue
        try:
            x = float(item.get("x_mm", 0))
            y = float(item.get("y_mm", 0))
        except (TypeError, ValueError):
            continue
        for getter in ("Reference", "Value"):
            fn_txt = getattr(fp, getter, None)
            if not callable(fn_txt):
                continue
            try:
                txt = fn_txt()
                if txt is not None:
                    txt.SetPosition(_mm_pos(x, y))
                    if hasattr(txt, "SetLayer"):
                        txt.SetLayer(pcbnew.F_SilkS)
            except Exception:
                pass
        val_y = item.get("value_y_mm")
        if val_y is not None and callable(getattr(fp, "Value", None)):
            try:
                vy = float(val_y)
                fp.Value().SetPosition(_mm_pos(x + float(item.get("value_dx_mm", 0)), vy))
            except Exception:
                pass
        lines.append("Silk %s -> %.1f,%.1f mm" % (ref, x, y))
    return lines


def _zone_corners(x, y, w, h):
    """Dikdörtgen bölgenin 4 köşesi. (Eskiden ilk köşe sona tekrar ekleniyor, sıfır uzunluklu kenar oluşuyordu.)"""
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def refill_zones(board):
    """
    Bakır bölgeleri (GND pour vb.) gerçekten doldurur; yoksa bölge KiCad'de 'boş' görünür.
    Yönlendirmeden SONRA çağrılmalı (iz çevresi boşlukları dolguya yansısın). Dönüş: log satırı | None.
    """
    zones_fn = getattr(board, "Zones", None)
    if not callable(zones_fn):
        return None
    try:
        n = len(list(zones_fn()))
    except Exception:
        return None
    if not n:
        return None
    try:
        pcbnew.ZONE_FILLER(board).Fill(board.Zones())
        return "Bakır bölgeleri dolduruldu (%d)." % n
    except Exception as ex:
        return "Bölge dolgusu yapılamadı (%s): KiCad'de B tuşuyla bölgeleri doldurun." % ex


def existing_refs_in_spec(board, spec):
    """Kartta ZATEN bulunan ve tasarım uygulanırken silinip yeniden yerleştirilecek referanslar."""
    refs = set(c.get("ref") for c in (spec.get("components") or []) if isinstance(c, dict) and c.get("ref"))
    return sorted(refs & set(_fp_by_ref(board).keys()))


def _add_zone(board, zone):
    rect = zone.get("rect_mm") or zone.get("rect") or {}
    x = float(rect.get("x", rect.get("x_mm", 0)))
    y = float(rect.get("y", rect.get("y_mm", 0)))
    w = float(rect.get("w", rect.get("width_mm", 10)))
    h = float(rect.get("h", rect.get("height_mm", 10)))
    layer = _layer_id(zone.get("layer"))
    chain = pcbnew.SHAPE_LINE_CHAIN()
    for px, py in _zone_corners(x, y, w, h):  # 4 köşe; kapanışı SetClosed yapar
        chain.Append(_mm_pos(px, py))
    if hasattr(chain, "SetClosed"):
        chain.SetClosed(True)
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.AddPolygon(chain)
    z.SetIsFilled(True)
    net = _get_or_create_net(board, zone.get("net"))
    if net:
        z.SetNet(net)
    board.Add(z)
    return "Zone %s %.0fx%.0f" % (zone.get("net") or "?", w, h)


def _pad_number(pad):
    for attr in ("GetNumber", "GetName"):
        fn = getattr(pad, attr, None)
        if callable(fn):
            try:
                v = fn()
                if v is not None and str(v) != "":
                    return str(v)
            except Exception:
                pass
    return ""


def _fp_by_ref(board):
    out = {}
    fn = getattr(board, "GetFootprints", None)
    if callable(fn):
        for fp in fn():
            try:
                out[fp.GetReference()] = fp
            except Exception:
                pass
    return out


def assign_nets(board, spec):
    """spec['nets'] ([{name, pins:[(ref, pad_no)]}]) -> ilgili pad'lerin ağını ayarlar."""
    logs, errors = [], []
    by_ref = _fp_by_ref(board)
    assigned = 0
    for net in spec.get("nets") or []:
        name = net.get("name")
        ni = _get_or_create_net(board, name)
        if ni is None:
            errors.append("Ağ oluşturulamadı: %s" % name)
            continue
        for pin in net.get("pins") or []:
            ref, num = pin[0], str(pin[1])
            fp = by_ref.get(ref)
            if fp is None:
                errors.append("Ağ %s: %s kartta yok." % (name, ref))
                continue
            hit = False
            for pad in fp.Pads():
                if _pad_number(pad).lower() == num.lower():
                    try:
                        pad.SetNet(ni)
                        hit = True
                        assigned += 1
                    except Exception as ex:  # noqa
                        errors.append("%s.%s ağa atanamadı: %s" % (ref, num, ex))
            if not hit:
                errors.append("Ağ %s: %s.%s pad'i bulunamadı (footprint pad numaralarını kontrol edin)." % (name, ref, num))
    logs.append("%d pad ağlara atandı." % assigned)
    return logs, errors


def _mm_of(v):
    try:
        return pcbnew.ToMM(int(v))
    except Exception:
        return pcbnew.ToMM(v)


def collect_routing_input(board, spec=None, only_nets=None, skip_routed=False):
    """
    Kartı yönlendirici girdisine çevirir (ANA İŞ PARÇACIĞINDA çağır: pcbnew nesneleri okunur).
    Dönüş: dict(board_rect, pads, obstacles, net_widths, route_nets, config_kwargs, skipped)
    """
    pads, segments, vias = [], [], []
    for fp in board.GetFootprints():
        try:
            ref = fp.GetReference()
        except Exception:
            ref = "?"
        for pad in fp.Pads():
            try:
                on_f = bool(pad.IsOnLayer(pcbnew.F_Cu))
                on_b = bool(pad.IsOnLayer(pcbnew.B_Cu))
                if not (on_f or on_b):
                    continue
                bb = pad.GetBoundingBox()
                x0, y0 = _mm_of(bb.GetX()), _mm_of(bb.GetY())
                x1, y1 = x0 + _mm_of(bb.GetWidth()), y0 + _mm_of(bb.GetHeight())
                pos = pad.GetPosition()
                net = ""
                try:
                    net = pad.GetNetname() or ""
                except Exception:
                    pass
                layers = tuple(l for l, on in ((0, on_f), (1, on_b)) if on)
                pads.append({
                    "net": net, "ref": ref, "pin": _pad_number(pad),
                    "bbox": (x0, y0, x1, y1), "layers": layers,
                    "x": _mm_of(pos.x), "y": _mm_of(pos.y),
                })
            except Exception as ex:  # tek pad hatası tüm yönlendirmeyi durdurmasın
                print("[pcb_apply] pad okunamadı (%s): %s" % (ref, ex))

    nets_with_copper = set()
    try:
        tracks = list(board.GetTracks())
    except Exception:
        tracks = []
    for t in tracks:
        try:
            cls = t.GetClass()
            net = t.GetNetname() or ""
            if net:
                nets_with_copper.add(net)
            if cls == "PCB_VIA":
                pos = t.GetPosition()
                vias.append({"net": net, "x": _mm_of(pos.x), "y": _mm_of(pos.y), "d": _mm_of(t.GetWidth())})
                continue
            lid = t.GetLayer()
            lay = 0 if lid == pcbnew.F_Cu else (1 if lid == pcbnew.B_Cu else None)
            if lay is None:
                continue
            w = _mm_of(t.GetWidth())
            a, b = t.GetStart(), t.GetEnd()
            pa, pb = (_mm_of(a.x), _mm_of(a.y)), (_mm_of(b.x), _mm_of(b.y))
            if cls == "PCB_ARC" and hasattr(t, "GetMid"):
                m = t.GetMid()
                pm = (_mm_of(m.x), _mm_of(m.y))
                segments.append({"net": net, "layer": lay, "p0": pa, "p1": pm, "width": w})
                segments.append({"net": net, "layer": lay, "p0": pm, "p1": pb, "width": w})
            else:
                segments.append({"net": net, "layer": lay, "p0": pa, "p1": pb, "width": w})
        except Exception:
            continue

    # kart dikdörtgeni
    rect = None
    if spec and isinstance(spec.get("board_mm"), dict):
        bm = spec["board_mm"]
        rect = (0.0, 0.0, float(bm.get("width", 50)), float(bm.get("height", 50)))
    if rect is None or _edge_cut_count(board) > 0:
        try:
            bb = board.GetBoardEdgesBoundingBox()
            if bb.GetWidth() > 0 and bb.GetHeight() > 0:
                x0, y0 = _mm_of(bb.GetX()), _mm_of(bb.GetY())
                rect = (x0, y0, x0 + _mm_of(bb.GetWidth()), y0 + _mm_of(bb.GetHeight()))
        except Exception:
            pass
    if rect is None and pads:
        rect = (min(p["bbox"][0] for p in pads) - 3, min(p["bbox"][1] for p in pads) - 3,
                max(p["bbox"][2] for p in pads) + 3, max(p["bbox"][3] for p in pads) + 3)
    if rect is None:
        rect = (0.0, 0.0, 50.0, 50.0)

    # hangi ağlar
    route_nets, widths, skipped = None, {}, []
    if spec and spec.get("nets"):
        route_nets = set(n["name"] for n in spec["nets"])
        for n in spec["nets"]:
            if n.get("width_mm"):
                widths[n["name"]] = float(n["width_mm"])
    elif only_nets is not None:
        route_nets = set(only_nets)
    if skip_routed:
        keep = set()
        pad_nets = set(p["net"] for p in pads if p["net"])
        for n in (route_nets if route_nets is not None else pad_nets):
            if n in nets_with_copper:
                skipped.append(n)
            else:
                keep.add(n)
        route_nets = keep

    cfg = {"layers": 2}
    try:
        cfg["layers"] = int(board.GetCopperLayerCount())
    except Exception:
        pass
    try:
        mc = _mm_of(board.GetDesignSettings().m_MinClearance)
        if mc and mc > 0:
            cfg["clearance_mm"] = max(0.2, float(mc))
    except Exception:
        pass
    if spec:
        try:
            cfg["power_width_mm"] = min(1.0, max(0.3, float(spec.get("track_width_mm", 0.6))))
        except (TypeError, ValueError):
            pass
        v = spec.get("via") if isinstance(spec.get("via"), dict) else {}
        try:
            if v.get("diameter_mm"):
                cfg["via_diameter_mm"] = float(v["diameter_mm"])
            if v.get("drill_mm"):
                cfg["via_drill_mm"] = float(v["drill_mm"])
        except (TypeError, ValueError):
            pass
    return {
        "board_rect": rect, "pads": pads,
        "obstacles": {"segments": segments, "vias": vias},
        "net_widths": widths, "route_nets": route_nets,
        "config_kwargs": cfg, "skipped": skipped,
    }


def add_routes(board, result, default_width_mm=0.3):
    """autoroute.route() sonucunu karta ekler (ANA İŞ PARÇACIĞINDA). Dönüş: log satırları."""
    logs = []
    n_tr = n_via = 0
    for tr in result.get("tracks") or []:
        try:
            _add_track(board, tr, default_width_mm)
            n_tr += max(0, len(tr.get("points_mm") or []) - 1)
        except Exception as ex:
            logs.append("İz eklenemedi (%s): %s" % (tr.get("net"), ex))
    for v in result.get("vias") or []:
        try:
            _add_via(board, v, {})
            n_via += 1
        except Exception as ex:
            logs.append("Via eklenemedi (%s): %s" % (v.get("net"), ex))
    try:
        board.BuildConnectivity()
    except Exception:
        pass
    try:
        pcbnew.Refresh()
    except Exception:
        pass
    logs.insert(0, "Yönlendirme: %d iz segmenti, %d via eklendi." % (n_tr, n_via))
    zl = refill_zones(board)
    if zl:
        logs.append(zl)
    return logs


def _dsn_default_path(board):
    import tempfile
    name = "llm_board"
    folder = tempfile.gettempdir()
    try:
        fn = board.GetFileName()
        if fn:
            folder = os.path.dirname(fn) or folder
            name = os.path.splitext(os.path.basename(fn))[0] or name
    except Exception:
        pass
    return os.path.join(folder, name + ".dsn")


def export_specctra_dsn(board, path=None):
    """Freerouting gibi harici yönlendiriciler için Specctra DSN. Dönüş: (yol|None, hata|None)."""
    path = path or _dsn_default_path(board)
    try:
        try:
            ok = pcbnew.ExportSpecctraDSN(board, path)
        except TypeError:
            ok = pcbnew.ExportSpecctraDSN(path)
    except Exception as ex:
        return None, "DSN dışa aktarılamadı: %s" % ex
    if ok is False:
        return None, "DSN dışa aktarma başarısız (kartta ağ/pad var mı?)."
    return path, None


def import_specctra_ses(board, path):
    """Harici yönlendiricinin ürettiği .ses dosyasını karta içe aktarır. Dönüş: hata|None."""
    try:
        try:
            ok = pcbnew.ImportSpecctraSES(board, path)
        except TypeError:
            ok = pcbnew.ImportSpecctraSES(path)
    except Exception as ex:
        return "SES içe aktarılamadı: %s" % ex
    return None if ok is not False else "SES içe aktarma başarısız."


def apply_design(board, spec, replace_refs=True):
    logs = []
    errors = []
    if board is None:
        return logs, ["Açık PCB kartı yok."]

    for wmsg in resolve_component_positions(spec):
        logs.append("Yerleşim uyarısı: " + wmsg)

    board_mm = spec.get("board_mm") or {}
    w = float(board_mm.get("width", 50))
    h = float(board_mm.get("height", 50))
    default_w = float(spec.get("track_width_mm", 0.5))
    via_def = spec.get("via") if isinstance(spec.get("via"), dict) else {}

    for line in _enable_render_layers(board):
        logs.append(line)

    logs.append(_set_copper_layer_count(board, spec.get("copper_layers", 2)))
    logs.append(_add_board_outline(board, w, h))

    comps = spec.get("components") or []
    refs = [c.get("ref") for c in comps if c.get("ref")]
    if replace_refs and refs:
        n = _remove_footprints_by_ref(board, refs)
        if n:
            logs.append("%d footprint yenilendi." % n)

    has_nets = bool(spec.get("nets"))
    for comp in comps:
        fp, msg = _place_component(board, comp, assign_comp_net=not has_nets)
        if fp is None:
            errors.append(msg)
        else:
            logs.append(msg)

    if has_nets:
        # Pin -> ağ ataması; iz/via'yı LLM'den değil otomatik yönlendiriciden alırız
        net_logs, net_errs = assign_nets(board, spec)
        logs.extend(net_logs)
        errors.extend(net_errs)
        if spec.get("tracks") or spec.get("vias"):
            logs.append("LLM'in verdiği iz/via koordinatları atlandı (otomatik yönlendirme kullanılacak).")
    else:
        for tr in spec.get("tracks") or []:
            logs.append(_add_track(board, tr, default_w))
        for via in spec.get("vias") or []:
            logs.append(_add_via(board, via, via_def))

    for zone in spec.get("zones") or []:
        logs.append(_add_zone(board, zone))

    for line in _apply_silk_labels(board, spec):
        logs.append(line)

    zl = refill_zones(board)
    if zl:
        logs.append(zl)

    title = (spec.get("title") or "LLM")[:50]
    try:
        t = pcbnew.PCB_TEXT(board)
        t.SetText("[%s]" % title)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetPosition(_mm_pos(2, 2))
        board.Add(t)
    except Exception:
        pass

    try:
        board.BuildConnectivity()
    except Exception:
        pass
    try:
        pcbnew.Refresh()
    except Exception:
        pass
    try:
        pcbnew.UpdateUserInterface()
    except Exception:
        pass

    return logs, errors
