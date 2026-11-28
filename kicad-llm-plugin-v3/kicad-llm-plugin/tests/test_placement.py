# -*- coding: utf-8 -*-
"""Yerleşim testi (çapa sırası, zincir, döngü, çakışma). Sahte pcbnew; KiCad gerekmez."""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import test_pcb_pipeline as stub  # noqa: E402
stub.install_stub()
import design_spec  # noqa: E402
import groq_llm  # noqa: E402
import pcb_apply  # noqa: E402


def pos(spec):
    return {c["ref"]: (c["x_mm"], c["y_mm"]) for c in spec["components"]}


def no_overlap(spec, margin=0.0):
    cs = spec["components"]
    for i in range(len(cs)):
        for j in range(i + 1, len(cs)):
            a = (cs[i]["x_mm"], cs[i]["y_mm"]) + pcb_apply._est_size_mm(cs[i])
            b = (cs[j]["x_mm"], cs[j]["y_mm"]) + pcb_apply._est_size_mm(cs[j])
            assert not pcb_apply._boxes_overlap(a, b, margin), (cs[i]["ref"], cs[j]["ref"])


def main():
    # 1) Prompt'taki KENDİ örnek JSON'u: C1 çapası U2 LİSTEDE SONRA — eskiden yok sayılıyordu
    raw = groq_llm.JSON_GENERATION_PROMPT.split("Örnek iskelet:")[1].strip()
    spec, errs = design_spec.validate_spec(json.loads(raw))
    assert not errs
    warns = pcb_apply.resolve_component_positions(spec)
    p = pos(spec)
    # İstenen konum (26,20); eskiden çapa yok sayılıp (22.5,25)'e düşüyordu (U2'den 7.5 mm uzakta).
    # Şimdi çapa uygulanır; ofset U2 ile çakıştığı için (CP_Elec ~7.9 mm) en yakın boş noktaya kayar.
    want = (p["U2"][0] - 4.0, p["U2"][1] - 5.0)
    dist = ((p["C1"][0] - want[0]) ** 2 + (p["C1"][1] - want[1]) ** 2) ** 0.5
    assert dist <= 4.0 and p["C1"] != (22.5, 25.0), (p, want, dist)
    assert spec["components"][2].get("_nudged") is True
    no_overlap(spec)
    print("anchor-after ok", p["C1"], "istenen", want, "U2", p["U2"], warns)

    # 1b) çakışmayan ofsette çapa TAM uygulanır
    spec = {"board_mm": {"width": 60, "height": 50}, "components": [
        {"ref": "C1", "type": "capacitor", "anchor_ref": "U2", "offset_mm": [-12, -8]},
        {"ref": "U2", "type": "regulator_linear", "x_mm": 30, "y_mm": 25}]}
    pcb_apply.resolve_component_positions(spec)
    assert pos(spec)["C1"] == (18.0, 17.0), pos(spec)
    print("anchor-exact ok")

    # 2) zincir: A -> B -> C(sabit)
    spec = {"board_mm": {"width": 80, "height": 60}, "components": [
        {"ref": "A", "type": "capacitor", "anchor_ref": "B", "offset_mm": [0, -6]},
        {"ref": "B", "type": "capacitor", "anchor_ref": "C", "offset_mm": [8, 0]},
        {"ref": "C", "type": "resistor", "x_mm": 20, "y_mm": 30},
    ]}
    assert pcb_apply.resolve_component_positions(spec) == []
    p = pos(spec)
    assert p["B"] == (28.0, 30.0) and p["A"] == (28.0, 24.0), p
    print("chain ok", p)

    # 3) döngü ve bilinmeyen çapa: istisna yok, uyarı var
    spec = {"board_mm": {"width": 60, "height": 40}, "components": [
        {"ref": "A", "anchor_ref": "B"}, {"ref": "B", "anchor_ref": "A"},
        {"ref": "D", "anchor_ref": "YOK", "x_mm": 10, "y_mm": 10},
    ]}
    warns = pcb_apply.resolve_component_positions(spec)
    assert any("döngü" in w for w in warns) and any("YOK" in w for w in warns), warns
    assert all(c.get("x_mm") is not None for c in spec["components"])
    no_overlap(spec)
    print("cycle/unknown ok", warns)

    # 4) 3 koordinatsız direnç aynı noktaya biniyordu (30,20)x3 -> artık çakışmaz
    spec = {"board_mm": {"width": 50, "height": 40}, "components": [
        {"ref": "R1", "type": "resistor"}, {"ref": "R2", "type": "resistor"}, {"ref": "R3", "type": "resistor"}]}
    pcb_apply.resolve_component_positions(spec)
    assert len(set(pos(spec).values())) == 3, pos(spec)
    no_overlap(spec, margin=0.9)
    for c in spec["components"]:
        assert 0 < c["x_mm"] < 50 and 0 < c["y_mm"] < 40
    print("overlap ok", pos(spec))

    # 5) LLM'in AÇIK koordinatlarına dokunulmaz (çakışsalar bile)
    spec = {"board_mm": {"width": 50, "height": 40}, "components": [
        {"ref": "R1", "type": "resistor", "x_mm": 10, "y_mm": 10},
        {"ref": "R2", "type": "resistor", "x_mm": 10, "y_mm": 10}]}
    pcb_apply.resolve_component_positions(spec)
    assert pos(spec) == {"R1": (10.0, 10.0), "R2": (10.0, 10.0)}, pos(spec)
    print("explicit untouched ok")

    # 6) dolu kart: çökmez, uyarır
    spec = {"board_mm": {"width": 8, "height": 6}, "components": [
        {"ref": "U%d" % i, "type": "regulator_linear"} for i in range(1, 4)]}
    warns = pcb_apply.resolve_component_positions(spec)
    assert warns and all(c.get("x_mm") is not None for c in spec["components"]), warns
    print("tiny board ok", warns[:1])
    print("PLACEMENT OK")


if __name__ == "__main__":
    main()
