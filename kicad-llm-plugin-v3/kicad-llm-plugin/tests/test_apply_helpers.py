# -*- coding: utf-8 -*-
"""pcb_apply yardımcıları: footprint kökü (KiCad 10), zone köşeleri/dolgu, mevcut referans uyarısı."""
import importlib
import os
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import test_pcb_pipeline as stub  # noqa: E402
stub.install_stub()
import pcb_apply  # noqa: E402


def main():
    # 1) KICAD10_FOOTPRINT_DIR tanınır; birden çok sürüm varsa EN YENİSİ seçilir
    d9, d10 = tempfile.mkdtemp(), tempfile.mkdtemp()
    for k in list(os.environ):
        if k.startswith("KICAD") and k.endswith("_FOOTPRINT_DIR"):
            del os.environ[k]
    os.environ["KICAD10_FOOTPRINT_DIR"] = d10
    assert pcb_apply._find_fp_root() == d10
    os.environ["KICAD9_FOOTPRINT_DIR"] = d9
    assert pcb_apply._find_fp_root() == d10, "10 > 9 olmalı"
    del os.environ["KICAD10_FOOTPRINT_DIR"]
    assert pcb_apply._find_fp_root() == d9
    print("fp root ok")

    # 2) kök yoksa açıklayıcı hata (eskiden yanıltıcı 'Kütüphane yok: <yol>')
    pcb_apply.KICAD_FP_ROOT = "/yok/boyle/bir/yer"
    fp, err = pcb_apply._try_load("Resistor_SMD.pretty", "R_0805_2012Metric")
    assert fp is None and "KICAD<SÜRÜM>_FOOTPRINT_DIR" in err, err
    print("fp-root-missing message ok")

    # 3) zone: 4 benzersiz köşe (kapanış noktası tekrarlanmaz)
    pts = pcb_apply._zone_corners(5, 5, 40, 8)
    assert pts == [(5, 5), (45, 5), (45, 13), (5, 13)] and len(set(pts)) == 4
    print("zone corners ok")

    # 4) refill_zones: Zones yoksa sessiz; varsa doldurur; hata olursa yönlendirir
    class B0(object): pass
    assert pcb_apply.refill_zones(B0()) is None

    class B1(object):
        def Zones(self): return [object(), object()]
    calls = []

    class Filler(object):
        def __init__(self, board): pass
        def Fill(self, z): calls.append(len(list(z)))
    sys.modules["pcbnew"].ZONE_FILLER = Filler
    assert "dolduruldu (2)" in pcb_apply.refill_zones(B1()) and calls == [2]

    class BadFiller(Filler):
        def Fill(self, z): raise RuntimeError("boom")
    sys.modules["pcbnew"].ZONE_FILLER = BadFiller
    assert "B tuşuyla" in pcb_apply.refill_zones(B1())

    class B2(object):
        def Zones(self): return []
    assert pcb_apply.refill_zones(B2()) is None
    print("refill ok")

    # 5) silinecek mevcut referanslar
    fps = [stub.FP("R1", []), stub.FP("C9", []), stub.FP("U1", [])]
    board = stub.Board(fps)
    spec = {"components": [{"ref": "R1"}, {"ref": "U1"}, {"ref": "J1"}]}
    assert pcb_apply.existing_refs_in_spec(board, spec) == ["R1", "U1"]
    print("existing refs ok")
    print("HELPERS OK")


if __name__ == "__main__":
    main()
