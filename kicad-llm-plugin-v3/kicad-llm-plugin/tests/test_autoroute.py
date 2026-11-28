# -*- coding: utf-8 -*-
"""autoroute.py testleri — KiCad/wx gerektirmez:  python3 tests/test_autoroute.py"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import autoroute  # noqa: E402


def pad(net, ref, pin, x, y, w=1.0, h=1.0, th=False):
    return {"net": net, "ref": ref, "pin": pin, "x": x, "y": y,
            "bbox": (x - w / 2, y - h / 2, x + w / 2, y + h / 2),
            "layers": (0, 1) if th else (0,)}


def seg_pt_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def seg_seg_dist(a, b, c, d):
    # örnekleme ile (test için yeterli)
    best = 1e9
    n = 60
    for i in range(n + 1):
        t = i / n
        p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        best = min(best, seg_pt_dist(p, c, d))
    for i in range(n + 1):
        t = i / n
        p = (c[0] + t * (d[0] - c[0]), c[1] + t * (d[1] - c[1]))
        best = min(best, seg_pt_dist(p, a, b))
    return best


def pt_rect_dist(p, r):
    dx = max(r[0] - p[0], 0, p[0] - r[2])
    dy = max(r[1] - p[1], 0, p[1] - r[3])
    return math.hypot(dx, dy)


def seg_rect_dist(a, b, r):
    best = 1e9
    n = 200
    for i in range(n + 1):
        t = i / n
        p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        best = min(best, pt_rect_dist(p, r))
    return best


def check_clearance(pads, res, clr, tol=0.02):
    """Farklı ağlara ait bakır parçalar arası boşluk >= clr - tol mu? İhlal listesi döner."""
    bad = []
    segs = []
    for t in res["tracks"]:
        pts = t["points_mm"]
        for i in range(len(pts) - 1):
            segs.append((t["net"], t["layer"], pts[i], pts[i + 1], t["width_mm"]))
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            a, b = segs[i], segs[j]
            if a[0] == b[0] or a[1] != b[1]:
                continue
            gap = seg_seg_dist(a[2], a[3], b[2], b[3]) - a[4] / 2 - b[4] / 2
            if gap < clr - tol:
                bad.append(("iz-iz", a[0], b[0], round(gap, 3)))
    for s in segs:
        for p in pads:
            if p["net"] == s[0]:
                continue
            lay = 0 if s[1] == "F.Cu" else 1
            if lay not in p["layers"]:
                continue
            gap = seg_rect_dist(s[2], s[3], p["bbox"]) - s[4] / 2
            if gap < clr - tol:
                bad.append(("iz-pad", s[0], p["net"], p["ref"], round(gap, 3)))
    return bad


def check_connected(pads, res, net):
    """Aynı ağ pad'leri iz/via grafiği ile birbirine bağlı mı?"""
    nodes = []  # (kind, id, layer, geometry)
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    items = []
    for i, p in enumerate(pads):
        if p["net"] == net:
            items.append(("pad", i, p))
    segs = []
    for ti, t in enumerate(res["tracks"]):
        if t["net"] != net:
            continue
        for k in range(len(t["points_mm"]) - 1):
            segs.append((ti, k, t["layer"], t["points_mm"][k], t["points_mm"][k + 1], t["width_mm"]))
    for s in segs:
        union(("seg", s[0], s[1]), ("seg", s[0], s[1]))
    # seg-seg (aynı katman, dokunuyor)
    for a in range(len(segs)):
        for b in range(a + 1, len(segs)):
            if segs[a][2] == segs[b][2] and seg_seg_dist(segs[a][3], segs[a][4], segs[b][3], segs[b][4]) < 0.01:
                union(("seg", segs[a][0], segs[a][1]), ("seg", segs[b][0], segs[b][1]))
    for _, i, p in items:
        for s in segs:
            lay = 0 if s[2] == "F.Cu" else 1
            if lay in p["layers"] and seg_rect_dist(s[3], s[4], p["bbox"]) < 0.01:
                union(("pad", i), ("seg", s[0], s[1]))
    for v in res["vias"]:
        if v["net"] != net:
            continue
        vid = ("via", v["x_mm"], v["y_mm"])
        for s in segs:
            if seg_pt_dist((v["x_mm"], v["y_mm"]), s[3], s[4]) < 0.01:
                union(vid, ("seg", s[0], s[1]))
        for _, i, p in items:
            if pt_rect_dist((v["x_mm"], v["y_mm"]), p["bbox"]) < 0.01:
                union(vid, ("pad", i))
    roots = set(find(("pad", i)) for _, i, _ in items)
    return len(roots) == 1


def test_simple_chain():
    pads = [pad("+12V", "J1", "1", 4, 25, 1.7, 1.7, th=True),
            pad("+12V", "U1", "1", 20, 25, 1.7, 1.7, th=True),
            pad("GND", "J1", "2", 4, 29.5, 1.7, 1.7, th=True),
            pad("GND", "U1", "2", 20, 27.5, 1.7, 1.7, th=True)]
    res = autoroute.route((0, 0, 50, 50), pads)
    assert not res["failed"], res["failed"]
    assert not check_clearance(pads, res, 0.2), check_clearance(pads, res, 0.2)
    assert check_connected(pads, res, "+12V") and check_connected(pads, res, "GND")
    print("simple_chain ok  tracks=%d vias=%d t=%.2fs" % (len(res["tracks"]), len(res["vias"]), res["seconds"]))


def test_wall_needs_via():
    # F.Cu'da kesintisiz SMD duvarı: tek katmanda geçilemez, 2 katmanda via ile B.Cu altından geçilir
    pads = [pad("A", "P1", "1", 8, 20), pad("A", "P2", "1", 32, 20)]
    for i, y in enumerate(range(1, 40, 1)):
        pads.append(pad("W%d" % i, "WALL", str(i), 20, float(y), 0.9, 0.9))
    r1 = autoroute.route((0, 0, 40, 40), pads, config=autoroute.RouteConfig(layers=1, attempts=1))
    assert r1["failed"], "tek katmanda duvar geçilememeli"
    r2 = autoroute.route((0, 0, 40, 40), pads, config=autoroute.RouteConfig(layers=2))
    assert not r2["failed"], r2["failed"]
    assert len(r2["vias"]) >= 2, r2["vias"]
    assert any(t["layer"] == "B.Cu" for t in r2["tracks"])
    assert not check_clearance(pads, r2, 0.2), check_clearance(pads, r2, 0.2)
    assert check_connected(pads, r2, "A")
    print("wall ok  1-layer failed=%d, 2-layer vias=%d" % (len(r1["failed"]), len(r2["vias"])))


def test_multipin_net_and_diagonals():
    pads = [pad("N", "R%d" % i, "1", 8 + 10 * i, 10 + 6 * (i % 2)) for i in range(4)]
    res = autoroute.route((0, 0, 50, 30), pads)
    assert not res["failed"]
    assert check_connected(pads, res, "N")
    for t in res["tracks"]:
        for a, b in zip(t["points_mm"], t["points_mm"][1:]):
            dx, dy = abs(b[0] - a[0]), abs(b[1] - a[1])
            if dx > 0.5 and dy > 0.5:  # kısa pad bağlantı kuyruklarını yoksay
                assert abs(dx - dy) < 0.05, "45° dışı eğim: %s -> %s" % (a, b)
    print("multipin ok  segments=%d" % sum(len(t["points_mm"]) - 1 for t in res["tracks"]))


def test_stress_random():
    rnd = random.Random(7)
    pads, used = [], []
    nets = ["+5V", "GND", "SIG1", "SIG2", "SIG3", "SIG4", "SIG5", "SIG6", "SIG7", "SIG8"]
    for n in nets:
        for k in range(rnd.choice((2, 3, 3, 4))):
            for _ in range(200):
                x, y = rnd.uniform(5, 55), rnd.uniform(5, 35)
                if all(abs(x - ux) > 3.2 or abs(y - uy) > 3.2 for ux, uy in used):
                    used.append((x, y))
                    pads.append(pad(n, "X%d" % len(pads), str(k + 1), round(x, 2), round(y, 2), 1.0, 1.4))
                    break
    res = autoroute.route((0, 0, 60, 40), pads, config=autoroute.RouteConfig(time_limit_s=60))
    bad = check_clearance(pads, res, 0.2)
    ok_nets = [n for n in nets if n not in set(f["net"] for f in res["failed"])]
    for n in ok_nets:
        assert check_connected(pads, res, n), "bağlı değil: %s" % n
    print("stress: routed %d/%d nets, failed=%d, vias=%d, attempts=%d, t=%.1fs, clearance violations=%d"
          % (res["routed"], res["total"], len(res["failed"]), len(res["vias"]), res["attempts"],
             res["seconds"], len(bad)))
    assert not bad, bad[:5]
    assert res["routed"] >= int(res["total"] * 0.8)


if __name__ == "__main__":
    test_simple_chain()
    test_wall_needs_via()
    test_multipin_net_and_diagonals()
    test_stress_random()
    print("TAMAM")
