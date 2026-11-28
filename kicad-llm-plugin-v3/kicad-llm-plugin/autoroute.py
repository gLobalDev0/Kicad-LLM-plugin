# -*- coding: utf-8 -*-
"""
Saf-Python ızgara (grid) tabanlı otomatik yönlendirici.

pcbnew / wx'e BAĞIMLI DEĞİL: yalnızca düz sözlük/liste alır ve verir; böylece KiCad
dışında test edilebilir ve ağır hesap arka plan iş parçacığında çalışabilir.
Çıktı, design_spec şemasındaki `tracks` / `vias` biçimindedir (pcb_apply.add_routes).

Özellikler
  * 8 yönlü A* (yalnızca 0° / 45° / 90° — dik açı yerine 45° kırılma tercih edilir)
  * 2 katman (F.Cu / B.Cu) + via; tek katmanlı kartta via kullanılmaz
  * Ağ başına iz kalınlığı (güç ağları kalın), pad / iz / via / kart kenarı boşlukları
  * Ağ içi çok-pinli bağlantı: sıradaki en yakın pad, o ana kadar çizilen ağaca bağlanır
  * Başarısız ağlar öne alınarak en fazla birkaç kez yeniden denenir (basit rip-up yerine)

Sınırlar (dürüst not): açgözlü (greedy) bir yönlendiricidir; çok sık / ince adımlı
(ör. 0.5 mm QFP) ya da çok yoğun kartlarda bazı bağlantıları bulamayabilir. Bulamadıkları
`failed` listesinde döner.
"""

import heapq
import math
import re
import time

LAYER_NAMES = ("F.Cu", "B.Cu")

# 8 yön, 45° adımlarla ardışık: indeks farkı = dönüş açısı / 45°
_DIRS = (
    (1, 0), (1, 1), (0, 1), (-1, 1),
    (-1, 0), (-1, -1), (0, -1), (1, -1),
)
_TURN_PENALTY = (0.0, 0.5, 1.5, 3.0, 6.0)  # 0,45,90,135,180 derece (hücre birimi)
_NODIR = 8

_POWER_RE = re.compile(
    r"^(\+|-)|GND|VSS|^V(CC|DD|IN|OUT|BUS|BAT|EE|REF)|^\d+V\d*$|^\+?\d+(\.\d+)?V",
    re.IGNORECASE,
)


def is_power_net(name):
    n = (name or "").strip().lstrip("/")
    return bool(n) and bool(_POWER_RE.search(n))


class RouteConfig(object):
    def __init__(self, **kw):
        self.pitch_mm = 0.2
        self.signal_width_mm = 0.3
        self.power_width_mm = 0.6
        self.clearance_mm = 0.2
        self.via_diameter_mm = 0.8
        self.via_drill_mm = 0.4
        self.edge_clearance_mm = 0.5
        self.via_cost = 18.0       # hücre birimi (pitch ile çarpılırsa mm)
        self.layers = 2            # kullanılabilir bakır katman (1 veya 2+)
        self.max_cells = 360000    # katman başına en çok ızgara hücresi (aşılırsa pitch büyür)
        self.max_expand = 150000   # tek bağlantı için en çok A* genişletmesi
        self.conn_time_s = 8.0     # tek bağlantı için en çok süre (ulaşılamaz hedefte takılmasın)
        self.time_limit_s = 40.0   # tüm yönlendirme için toplam süre
        self.attempts = 3
        for k, v in kw.items():
            if not hasattr(self, k):
                raise TypeError("Bilinmeyen RouteConfig alanı: %s" % k)
            setattr(self, k, v)


class _Grid(object):
    """Katman başına düz liste; 0 = boş, -1 = engel (kenar/dış), >0 = ağ no."""

    def __init__(self, bounds, pitch, nlayers, kpad):
        self.x0, self.y0, x1, y1 = bounds
        self.p = float(pitch)
        self.nx = int(math.floor((x1 - self.x0) / self.p + 1e-9)) + 1
        self.ny = int(math.floor((y1 - self.y0) / self.p + 1e-9)) + 1
        self.k = int(kpad)
        self.W = self.nx + 2 * self.k
        self.H = self.ny + 2 * self.k
        self.size = self.W * self.H
        self.layers = nlayers
        self.g = []
        for _ in range(nlayers):
            arr = [0] * self.size
            k, W = self.k, self.W
            for row in range(self.H):
                if row < k or row >= k + self.ny:
                    arr[row * W:(row + 1) * W] = [-1] * W
                else:
                    arr[row * W:row * W + k] = [-1] * k
                    arr[row * W + k + self.nx:(row + 1) * W] = [-1] * k
            self.g.append(arr)

    # -- koordinat dönüşümleri
    def idx(self, ix, iy):
        return (iy + self.k) * self.W + ix + self.k

    def cell_of(self, x, y):
        ix = int(round((x - self.x0) / self.p))
        iy = int(round((y - self.y0) / self.p))
        return min(max(ix, 0), self.nx - 1), min(max(iy, 0), self.ny - 1)

    def xy_of(self, ix, iy):
        return self.x0 + ix * self.p, self.y0 + iy * self.p

    def disc_deltas(self, r_mm):
        rc = r_mm / self.p
        n = int(math.ceil(rc))
        out = []
        for dy in range(-n, n + 1):
            for dx in range(-n, n + 1):
                if dx * dx + dy * dy <= rc * rc + 1e-9:
                    out.append(dy * self.W + dx)
        return out

    # -- boyama
    def mark_edge_band(self, rect, band_mm):
        """Kart dikdörtgeninin DIŞINI ve iç kenar bandını (band_mm) engel yapar."""
        rx0, ry0, rx1, ry1 = rect
        band = max(0.0, band_mm)
        eps = 1e-9
        for arr in self.g:
            for iy in range(self.ny):
                cy = self.y0 + iy * self.p
                row_out = cy < ry0 + band - eps or cy > ry1 - band + eps
                for ix in range(self.nx):
                    cx = self.x0 + ix * self.p
                    if row_out or cx < rx0 + band - eps or cx > rx1 - band + eps:
                        arr[self.idx(ix, iy)] = -1

    def mark_rect(self, layer, rx0, ry0, rx1, ry1, owner):
        p = self.p
        ix0 = int(math.ceil((rx0 - self.x0) / p - 1e-9))
        ix1 = int(math.floor((rx1 - self.x0) / p + 1e-9))
        iy0 = int(math.ceil((ry0 - self.y0) / p - 1e-9))
        iy1 = int(math.floor((ry1 - self.y0) / p + 1e-9))
        if ix0 > ix1:
            ix0 = ix1 = int(round(((rx0 + rx1) / 2.0 - self.x0) / p))
        if iy0 > iy1:
            iy0 = iy1 = int(round(((ry0 + ry1) / 2.0 - self.y0) / p))
        ix0, ix1 = max(ix0, 0), min(ix1, self.nx - 1)
        iy0, iy1 = max(iy0, 0), min(iy1, self.ny - 1)
        arr = self.g[layer]
        for iy in range(iy0, iy1 + 1):
            for ix in range(ix0, ix1 + 1):
                arr[self.idx(ix, iy)] = owner

    def mark_segment(self, layer, a, b, half_w, owner):
        p = self.p
        n = int(math.ceil(half_w / p)) + 1
        ax, ay = a
        bx, by = b
        ix0 = int(math.floor((min(ax, bx) - self.x0) / p)) - n
        ix1 = int(math.ceil((max(ax, bx) - self.x0) / p)) + n
        iy0 = int(math.floor((min(ay, by) - self.y0) / p)) - n
        iy1 = int(math.ceil((max(ay, by) - self.y0) / p)) + n
        ix0, ix1 = max(ix0, 0), min(ix1, self.nx - 1)
        iy0, iy1 = max(iy0, 0), min(iy1, self.ny - 1)
        arr = self.g[layer]
        dx, dy = bx - ax, by - ay
        L2 = dx * dx + dy * dy
        for iy in range(iy0, iy1 + 1):
            for ix in range(ix0, ix1 + 1):
                cx, cy = self.xy_of(ix, iy)
                if L2 <= 1e-12:
                    d = math.hypot(cx - ax, cy - ay)
                else:
                    t = max(0.0, min(1.0, ((cx - ax) * dx + (cy - ay) * dy) / L2))
                    d = math.hypot(cx - (ax + t * dx), cy - (ay + t * dy))
                if d <= half_w + 1e-9:
                    i = self.idx(ix, iy)
                    if arr[i] == 0:
                        arr[i] = owner

    def mark_disc(self, layer, cx, cy, r, owner):
        self.mark_segment(layer, (cx, cy), (cx, cy), r, owner)


class _Pad(object):
    __slots__ = ("net", "ref", "pin", "bbox", "layers", "cx", "cy", "cells", "label")

    def __init__(self, d):
        self.net = (d.get("net") or "").strip()
        self.ref = d.get("ref") or ""
        self.pin = str(d.get("pin") or "")
        x0, y0, x1, y1 = d["bbox"]
        self.bbox = (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        self.layers = tuple(d.get("layers") or (0,))
        self.cx = float(d["x"]) if d.get("x") is not None else (self.bbox[0] + self.bbox[2]) / 2.0
        self.cy = float(d["y"]) if d.get("y") is not None else (self.bbox[1] + self.bbox[3]) / 2.0
        self.cells = []
        self.label = ("%s.%s" % (self.ref, self.pin)).strip(".") or "?"


def _octile(dx, dy):
    dx, dy = abs(dx), abs(dy)
    return (dx + dy) + (1.4142135 - 2.0) * min(dx, dy)


class _Router(object):
    def __init__(self, bounds, board_rect, pads, obstacles, cfg, widths, deadline):
        self.cfg = cfg
        self.deadline = deadline
        clr = cfg.clearance_mm
        max_w = max([cfg.signal_width_mm, cfg.power_width_mm] + list(widths.values()))
        pitch = float(cfg.pitch_mm)
        x0, y0, x1, y1 = bounds
        while ((x1 - x0) / pitch + 1) * ((y1 - y0) / pitch + 1) > cfg.max_cells:
            pitch *= 1.25
        self.pitch = pitch
        r_max = max(max_w / 2.0, cfg.via_diameter_mm / 2.0) + clr + pitch
        kpad = int(math.ceil(r_max / pitch)) + 2
        nl = 2 if int(cfg.layers) >= 2 else 1
        self.nl = nl
        self.grid = _Grid(bounds, pitch, nl, kpad)
        self.widths = widths
        self.slack = 0.5 * pitch

        self.ids = {}
        self._anon = 100000
        self.pads = pads

        grid = self.grid
        band = cfg.edge_clearance_mm - clr
        grid.mark_edge_band(board_rect, band)

        # engeller: mevcut iz / via (ağ adıyla)
        for s in obstacles.get("segments", []):
            lay = int(s.get("layer", 0))
            if lay >= nl:
                continue
            nid = self.net_id(s.get("net"))
            grid.mark_segment(lay, tuple(s["p0"]), tuple(s["p1"]),
                              float(s.get("width", cfg.signal_width_mm)) / 2.0, nid)
        for v in obstacles.get("vias", []):
            nid = self.net_id(v.get("net"))
            r = float(v.get("d", cfg.via_diameter_mm)) / 2.0
            for lay in range(nl):
                grid.mark_disc(lay, float(v["x"]), float(v["y"]), r, nid)

        # padler
        self.anchor = {}
        for pd in pads:
            nid = self.net_id(pd.net) if pd.net else self._new_anon()
            pd_id = nid
            for lay in pd.layers:
                if lay >= nl:
                    lay = 0
                grid.mark_rect(lay, pd.bbox[0], pd.bbox[1], pd.bbox[2], pd.bbox[3], pd_id)
            cx, cy = grid.cell_of(pd.cx, pd.cy)
            cells = []
            for lay in sorted(set(min(l, nl - 1) for l in pd.layers)):
                grid.g[lay][grid.idx(cx, cy)] = pd_id
                cells.append((lay, cx, cy))
                self.anchor[(lay, cx, cy)] = (pd.cx, pd.cy)
            pd.cells = cells

    def net_id(self, name):
        name = (name or "").strip()
        if not name:
            return self._new_anon()
        if name not in self.ids:
            self.ids[name] = len(self.ids) + 1
        return self.ids[name]

    def _new_anon(self):
        self._anon += 1
        return self._anon

    # ------------------------------------------------------------------ geçilebilirlik
    def _make_checks(self, nid, width):
        grid = self.grid
        clr = self.cfg.clearance_mm
        dtrack = grid.disc_deltas(width / 2.0 + clr + self.slack)
        dvia = grid.disc_deltas(self.cfg.via_diameter_mm / 2.0 + clr + self.slack)
        memo, vmemo = {}, {}
        garr = grid.g
        size = grid.size

        def passable(layer, ix, iy):
            base = grid.idx(ix, iy)
            v = garr[layer][base]
            if v == nid:
                return True
            if v != 0:
                return False
            key = layer * size + base
            r = memo.get(key)
            if r is None:
                arr = garr[layer]
                r = True
                for d in dtrack:
                    c = arr[base + d]
                    if c != 0 and c != nid:
                        r = False
                        break
                memo[key] = r
            return r

        def via_ok(ix, iy):
            base = grid.idx(ix, iy)
            r = vmemo.get(base)
            if r is None:
                r = True
                for lay in range(self.nl):
                    arr = garr[lay]
                    v = arr[base]
                    if v != 0 and v != nid:
                        r = False
                        break
                    for d in dvia:
                        c = arr[base + d]
                        if c != 0 and c != nid:
                            r = False
                            break
                    if not r:
                        break
                vmemo[base] = r
            return r

        return passable, via_ok

    # ------------------------------------------------------------------ A*
    def _search(self, passable, via_ok, starts, targets, hint):
        grid = self.grid
        nx, ny = grid.nx, grid.ny
        via_cost = self.cfg.via_cost
        nl = self.nl
        hx, hy = hint

        def enc(layer, ix, iy, d):
            return (((layer * ny + iy) * nx + ix) * 9) + d

        def dec(s):
            d = s % 9
            s //= 9
            ix = s % nx
            s //= nx
            iy = s % ny
            return s // ny, ix, iy, d

        best, parent, heap = {}, {}, []
        cnt = 0
        for (lay, ix, iy) in starts:
            s = enc(lay, ix, iy, _NODIR)
            best[s] = 0.0
            heapq.heappush(heap, (_octile(ix - hx, iy - hy), cnt, 0.0, s))
            cnt += 1
        expansions = 0
        limit = min(self.deadline, time.time() + self.cfg.conn_time_s)
        while heap:
            f, _, g, s = heapq.heappop(heap)
            if g > best.get(s, 1e18) + 1e-9:
                continue
            lay, ix, iy, d = dec(s)
            if (lay, ix, iy) in targets:
                path = []
                cur = s
                while cur is not None:
                    l2, x2, y2, _ = dec(cur)
                    path.append((l2, x2, y2))
                    cur = parent.get(cur)
                path.reverse()
                return path
            expansions += 1
            if expansions > self.cfg.max_expand:
                return None
            if (expansions & 1023) == 0 and time.time() > limit:
                return None
            for nd, (dx, dy) in enumerate(_DIRS):
                x2, y2 = ix + dx, iy + dy
                if x2 < 0 or y2 < 0 or x2 >= nx or y2 >= ny:
                    continue
                if not passable(lay, x2, y2):
                    continue
                if dx and dy and not (passable(lay, ix + dx, iy) and passable(lay, ix, iy + dy)):
                    continue
                step = 1.4142135 if (dx and dy) else 1.0
                if d != _NODIR:
                    diff = abs(nd - d)
                    diff = min(diff, 8 - diff)
                    step += _TURN_PENALTY[diff]
                if lay == 1:
                    step += 0.05  # B.Cu'ya hafif ceza: mümkünse üstte kal
                ng = g + step
                ns = enc(lay, x2, y2, nd)
                if ng < best.get(ns, 1e18) - 1e-9:
                    best[ns] = ng
                    parent[ns] = s
                    heapq.heappush(heap, (ng + _octile(x2 - hx, y2 - hy), cnt, ng, ns))
                    cnt += 1
            if nl > 1:
                ol = 1 - lay
                if via_ok(ix, iy) and passable(ol, ix, iy):
                    ng = g + via_cost
                    ns = enc(ol, ix, iy, _NODIR)
                    if ng < best.get(ns, 1e18) - 1e-9:
                        best[ns] = ng
                        parent[ns] = s
                        heapq.heappush(heap, (ng + _octile(ix - hx, iy - hy), cnt, ng, ns))
                        cnt += 1
        return None

    # ------------------------------------------------------------------ bir ağ
    def route_net(self, name, pads):
        """Dönüş: (tracks, vias, failed[list of (labelA, labelB)])"""
        grid = self.grid
        nid = self.ids[name]
        width = self.widths.get(name) or (
            self.cfg.power_width_mm if is_power_net(name) else self.cfg.signal_width_mm
        )
        passable, via_ok = self._make_checks(nid, width)

        connected = [pads[0]]
        tree = set(pads[0].cells)
        remaining = list(pads[1:])
        paths, failed = [], []
        junction = set(c for c in pads[0].cells)

        while remaining:
            # ağaca en yakın pad
            def dist(pd):
                return min(abs(pd.cx - c.cx) + abs(pd.cy - c.cy) for c in connected)
            remaining.sort(key=dist)
            pd = remaining.pop(0)
            if time.time() > self.deadline:
                failed.append((pd.label, connected[0].label))
                continue
            # ağaçtaki en yakın hücre -> sezgisel hedef
            best_c, best_d = None, 1e18
            for c in tree:
                x, y = grid.xy_of(c[1], c[2])
                dd = abs(x - pd.cx) + abs(y - pd.cy)
                if dd < best_d:
                    best_c, best_d = c, dd
            hint = (best_c[1], best_c[2])
            path = self._search(passable, via_ok, pd.cells, tree, hint)
            if not path:
                failed.append((pd.label, connected[0].label))
                continue
            # kaydet: boya + ağaç
            for i, (lay, ix, iy) in enumerate(path):
                x, y = grid.xy_of(ix, iy)
                if i + 1 < len(path) and path[i + 1][0] == lay:
                    nx_, ny_ = grid.xy_of(path[i + 1][1], path[i + 1][2])
                    grid.mark_segment(lay, (x, y), (nx_, ny_), width / 2.0, nid)
                else:
                    grid.mark_disc(lay, x, y, width / 2.0, nid)
                tree.add((lay, ix, iy))
                if i > 0 and path[i - 1][0] != lay:  # via noktası
                    junction.add((lay, ix, iy))
                    junction.add((path[i - 1][0], ix, iy))
                    r = self.cfg.via_diameter_mm / 2.0
                    for l2 in range(self.nl):
                        grid.mark_disc(l2, x, y, r, nid)
            junction.add(path[0])
            junction.add(path[-1])
            for c in pd.cells:
                tree.add(c)
                junction.add(c)
            paths.append(path)
            connected.append(pd)

        tracks, vias = [], []
        via_seen = set()
        for path in paths:
            self._emit(path, name, width, junction, tracks, vias, via_seen)
        return tracks, vias, failed

    def _emit(self, path, name, width, junction, tracks, vias, via_seen):
        grid = self.grid

        def pt(c):
            a = self.anchor.get(c)
            if a is not None:
                return [round(a[0], 4), round(a[1], 4)]
            x, y = grid.xy_of(c[1], c[2])
            return [round(x, 4), round(y, 4)]

        # katman parçalarına böl
        runs, cur = [], [path[0]]
        for c in path[1:]:
            if c[0] != cur[-1][0]:
                runs.append(cur)
                cur = [c]
            else:
                cur.append(c)
        runs.append(cur)

        for run in runs:
            lay = run[0][0]
            keep = [run[0]]
            for i in range(1, len(run) - 1):
                a, b, c = run[i - 1], run[i], run[i + 1]
                d1 = (b[1] - a[1], b[2] - a[2])
                d2 = (c[1] - b[1], c[2] - b[2])
                if d1 != d2 or b in junction:
                    keep.append(b)
            if len(run) > 1:
                keep.append(run[-1])
            pts = [pt(c) for c in keep]
            # ardışık yinelenenleri at
            clean = [pts[0]]
            for p in pts[1:]:
                if p != clean[-1]:
                    clean.append(p)
            if len(clean) >= 2:
                tracks.append({
                    "net": name,
                    "layer": LAYER_NAMES[lay],
                    "width_mm": round(width, 4),
                    "points_mm": clean,
                })
        # via'lar
        for i in range(1, len(path)):
            if path[i][0] != path[i - 1][0]:
                key = (path[i][1], path[i][2])
                if key in via_seen:
                    continue
                via_seen.add(key)
                x, y = grid.xy_of(path[i][1], path[i][2])
                vias.append({
                    "net": name,
                    "x_mm": round(x, 4),
                    "y_mm": round(y, 4),
                    "diameter_mm": self.cfg.via_diameter_mm,
                    "drill_mm": self.cfg.via_drill_mm,
                })


def _bounds_for(board_rect, pads, margin=1.5):
    x0, y0, x1, y1 = board_rect
    for p in pads:
        x0 = min(x0, p.bbox[0] - margin)
        y0 = min(y0, p.bbox[1] - margin)
        x1 = max(x1, p.bbox[2] + margin)
        y1 = max(y1, p.bbox[3] + margin)
    return (x0, y0, x1, y1)


def route(board_rect, pads, obstacles=None, route_nets=None, net_widths=None,
          config=None, skip_nets=None):
    """
    board_rect : (x0, y0, x1, y1) mm — kart sınırı (içerde kalmak için kenar boşluğu uygulanır)
    pads       : [{"net","ref","pin","bbox":(x0,y0,x1,y1),"layers":(0,)|(0,1),"x","y"}]
                 layers: 0 = F.Cu, 1 = B.Cu; delikli (THT) pad için (0, 1)
    obstacles  : {"segments":[{"net","layer","p0","p1","width"}], "vias":[{"net","x","y","d"}]}
    route_nets : yönlendirilecek ağ adları (None = ≥2 pad'li tüm adlı ağlar)
    net_widths : {ağ: iz genişliği mm}
    Dönüş      : {"tracks","vias","failed","routed","total","attempts","seconds"}
    """
    cfg = config or RouteConfig()
    obstacles = obstacles or {}
    net_widths = dict(net_widths or {})
    skip = set(skip_nets or ())
    t0 = time.time()
    deadline = t0 + float(cfg.time_limit_s)

    pad_objs = [_Pad(d) for d in pads]
    by_net = {}
    for p in pad_objs:
        if p.net:
            by_net.setdefault(p.net, []).append(p)
    wanted = [n for n, lst in by_net.items()
              if len(lst) >= 2 and n not in skip and (route_nets is None or n in route_nets)]

    bounds = _bounds_for(board_rect, pad_objs)

    def hpwl(n):
        xs = [p.cx for p in by_net[n]]
        ys = [p.cy for p in by_net[n]]
        return (max(xs) - min(xs)) + (max(ys) - min(ys))

    def priority(n):
        wide = is_power_net(n) or net_widths.get(n, 0) > cfg.signal_width_mm
        return (0 if wide else 1, hpwl(n))

    # Kalın güç ağları önce (yer ister), sonra sinyaller kısadan uzuna
    order = sorted(wanted, key=priority)
    best = None
    attempts = 0
    for attempts in range(1, max(1, int(cfg.attempts)) + 1):
        # her denemede pad nesneleri taze (cells sıfırlansın)
        pad_objs = [_Pad(d) for d in pads]
        by_net = {}
        for p in pad_objs:
            if p.net:
                by_net.setdefault(p.net, []).append(p)
        rt = _Router(bounds, tuple(board_rect), pad_objs, obstacles, cfg, net_widths, deadline)
        tracks, vias, failed = [], [], []
        failed_nets = []
        for n in order:
            rt.net_id(n)
            t, v, f = rt.route_net(n, by_net[n])
            tracks += t
            vias += v
            if f:
                failed += [{"net": n, "from": a, "to": b} for a, b in f]
                failed_nets.append(n)
        res = {"tracks": tracks, "vias": vias, "failed": failed}
        if best is None or len(failed) < len(best["failed"]):
            best = res
        if not failed or time.time() > deadline:
            break
        order = failed_nets + [n for n in order if n not in failed_nets]

    best["routed"] = len(wanted) - len(set(f["net"] for f in best["failed"]))
    best["total"] = len(wanted)
    best["attempts"] = attempts
    best["seconds"] = round(time.time() - t0, 2)
    return best
