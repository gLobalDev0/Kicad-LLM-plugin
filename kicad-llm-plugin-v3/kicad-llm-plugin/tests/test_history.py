# -*- coding: utf-8 -*-
"""Sohbet hafızası mantığı testi — wx/pcbnew SAHTE modüllerle (GUI açılmaz)."""
import json
import os
import sys
import types

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)


class _Any(object):
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return _Any()
    def __getattr__(self, n): return _Any()


def _fake_module(name):
    m = types.ModuleType(name)
    m.__getattr__ = lambda attr: type(attr, (_Any,), {})
    sys.modules[name] = m
    return m


_mods = {}
for n in ("wx", "wx.aui", "wx.lib", "wx.lib.agw", "wx.lib.agw.gradientbutton", "pcbnew"):
    _mods[n] = _fake_module(n)
for n, m in _mods.items():  # alt modülleri üst modülün özniteliği yap (import ... as için)
    if "." in n:
        parent, child = n.rsplit(".", 1)
        setattr(_mods[parent], child, m)

import merhabaa_llm as ml  # noqa: E402
import design_spec  # noqa: E402


def spec_json(tag):
    return "Özet\n```json\n%s\n```" % (json.dumps({
        "schema_version": 1, "board_mm": {"width": 50, "height": 40}, "copper_layers": 2,
        "components": [{"ref": "R1", "value": tag}], "nets": [], "tracks": [], "vias": []}),)


def make(messages):
    p = object.__new__(ml.DockedChatPanel)
    p._messages = messages
    return p


def main():
    msgs = [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "güç kartı"},
        {"role": "assistant", "content": spec_json("ESKI")},
        {"role": "user", "content": "C1'i 22uF yap"},
        {"role": "assistant", "content": spec_json("YENI")},
        {"role": "user", "content": "son soru"},
    ]
    h = make(msgs)._history_for_request()
    roles = [m["role"] for m in h]
    assert roles == ["system", "user", "assistant", "user", "assistant"], roles
    assert "ESKI" not in h[2]["content"] and "```" not in h[2]["content"] and "kısaltıldı" in h[2]["content"], h[2]["content"]
    assert "YENI" in h[4]["content"] and "```json" in h[4]["content"], "son JSON korunmalı"
    assert h[-1]["content"] != "son soru", "son kullanıcı mesajı geçmişe girmemeli"

    # bütçe: çok uzun eski mesajlar atılır, geçmiş 'user' ile başlar
    big = [{"role": "system", "content": "SYS"}]
    for i in range(40):
        big.append({"role": "user", "content": "u%d " % i + "x" * 900})
        big.append({"role": "assistant", "content": "a%d " % i + "y" * 900})
    big.append({"role": "user", "content": "yeni"})
    h2 = make(big)._history_for_request()
    total = sum(len(m["content"]) for m in h2[1:])
    assert h2[0]["role"] == "system" and h2[1]["role"] == "user"
    assert total <= ml.HISTORY_MAX_CHARS and len(h2) - 1 <= ml.HISTORY_MAX_MSGS, (total, len(h2))
    assert "u39" in h2[-2]["content"] or "a39" in h2[-1]["content"], "en yeni mesajlar korunmalı"
    print("HISTORY OK  kept=%d msgs, %d chars" % (len(h2) - 1, total))


if __name__ == "__main__":
    main()
