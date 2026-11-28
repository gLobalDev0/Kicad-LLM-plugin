# -*- coding: utf-8 -*-
"""
pcb_apply + autoroute entegrasyon testi — SAHTE (stub) pcbnew ile, KiCad gerekmez.
Gerçek pcbnew API'siyle bire bir aynı DEĞİLDİR; yalnızca veri akışını (net atama ->
toplama -> yönlendirme -> iz ekleme) doğrular. Gerçek KiCad'de ayrıca elle denenmelidir.
"""
import os
import sys
import types

NM = 1000000


class V2:
    def __init__(self, x, y):
        self.x, self.y = int(x), int(y)


class Box:
    def __init__(self, x, y, w, h):
        self._v = (int(x), int(y), int(w), int(h))

    def GetX(self): return self._v[0]
    def GetY(self): return self._v[1]
    def GetWidth(self): return self._v[2]
    def GetHeight(self): return self._v[3]


class NetItem:
    def __init__(self, board, name):
        self.name = name

    def GetNetname(self): return self.name


class Pad:
    def __init__(self, number, x, y, w, h, th):
        self.number, self.pos, self.size, self.th, self.net = number, (x, y), (w, h), th, None

    def GetNumber(self): return self.number
    def GetPosition(self): return V2(self.pos[0] * NM, self.pos[1] * NM)
    def IsOnLayer(self, l): return l == 0 or (self.th and l == 31)
    def GetNetname(self): return self.net.name if self.net else ""
    def SetNet(self, n): self.net = n
    def GetBoundingBox(self):
        return Box((self.pos[0] - self.size[0] / 2) * NM, (self.pos[1] - self.size[1] / 2) * NM,
                   self.size[0] * NM, self.size[1] * NM)


class FP:
    def __init__(self, ref, pads):
        self.ref, self.pads = ref, pads

    def GetReference(self): return self.ref
    def Pads(self): return self.pads


class Track:
    def __init__(self, board): self.n = None; self.layer = 0; self.w = 0; self.s = self.e = None
    def SetStart(self, p): self.s = p
    def SetEnd(self, p): self.e = p
    def SetWidth(self, w): self.w = w
    def SetLayer(self, l): self.layer = l
    def SetNet(self, n): self.n = n
    def GetClass(self): return "PCB_TRACK"
    def GetNetname(self): return self.n.name if self.n else ""
    def GetLayer(self): return self.layer
    def GetStart(self): return self.s
    def GetEnd(self): return self.e
    def GetWidth(self): return self.w


class Via(Track):
    def GetClass(self): return "PCB_VIA"
    def SetPosition(self, p): self.s = p
    def GetPosition(self): return self.s
    def SetDrill(self, d): self.drill = d


class Settings:
    m_MinClearance = int(0.2 * NM)


class Board:
    def __init__(self, fps):
        self.fps, self.tracks, self.nets = fps, [], {}

    def FindNet(self, n): return self.nets.get(n)
    def GetFootprints(self): return self.fps
    def GetTracks(self): return list(self.tracks)
    def GetCopperLayerCount(self): return 2
    def GetDesignSettings(self): return Settings()
    def GetDrawings(self): return []
    def BuildConnectivity(self): pass
    def GetBoardEdgesBoundingBox(self): return Box(0, 0, 0, 0)

    def Add(self, item):
        if isinstance(item, NetItem):
            self.nets[item.name] = item
        else:
            self.tracks.append(item)


def install_stub():
    m = types.ModuleType("pcbnew")
    m.F_Cu, m.B_Cu, m.Edge_Cuts, m.F_SilkS, m.B_SilkS = 0, 31, 44, 35, 34
    m.FromMM = lambda v: int(round(float(v) * NM))
    m.ToMM = lambda v: float(v) / NM
    m.VECTOR2I = V2
    m.NETINFO_ITEM = NetItem
    m.PCB_TRACK = Track
    m.PCB_VIA = Via
    m.Refresh = lambda: None
    sys.modules["pcbnew"] = m


def main():
    install_stub()
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import autoroute
    import design_spec
    import pcb_apply

    fps = [
        FP("J1", [Pad("1", 4, 20, 1.7, 1.7, True), Pad("2", 4, 24, 1.7, 1.7, True)]),
        FP("U1", [Pad("1", 20, 20, 1.7, 1.7, True), Pad("2", 22.54, 20, 1.7, 1.7, True),
                  Pad("3", 25.08, 20, 1.7, 1.7, True)]),
        FP("C1", [Pad("1", 30, 22, 1.0, 1.4, False), Pad("2", 32, 22, 1.0, 1.4, False)]),
    ]
    board = Board(fps)
    spec, errs = design_spec.validate_spec({
        "schema_version": 1, "board_mm": {"width": 40, "height": 40}, "copper_layers": 2,
        "track_width_mm": 0.6,
        "components": [{"ref": "J1"}, {"ref": "U1"}, {"ref": "C1"}],
        "nets": [{"name": "+12V", "pins": ["J1.1", "U1.1"]},
                 {"name": "GND", "pins": ["J1.2", "U1.2", "C1.2"]},
                 {"name": "+5V", "pins": ["U1.3", "C1.1", "U9.9"]}],
    })
    assert not errs, errs
    logs, nerr = pcb_apply.assign_nets(board, spec)
    assert not nerr, nerr
    data = pcb_apply.collect_routing_input(board, spec)
    assert len(data["pads"]) == 7
    cfg = autoroute.RouteConfig(**data["config_kwargs"])
    res = autoroute.route(data["board_rect"], data["pads"], data["obstacles"],
                          route_nets=data["route_nets"], net_widths=data["net_widths"], config=cfg)
    print("route:", res["routed"], "/", res["total"], "failed:", res["failed"], "t=%.2fs" % res["seconds"])
    assert not res["failed"]
    out = pcb_apply.add_routes(board, res)
    print(out)
    assert len(board.tracks) >= 4

    # ikinci geçiş: ağlar zaten izli -> skip_routed ile atlanmalı
    data2 = pcb_apply.collect_routing_input(board, None, skip_routed=True)
    print("skipped on 2nd pass:", sorted(data2["skipped"]))
    assert set(data2["skipped"]) == {"+12V", "GND", "+5V"}
    print("PIPELINE OK  tracks+vias on board:", len(board.tracks))


if __name__ == "__main__":
    main()
