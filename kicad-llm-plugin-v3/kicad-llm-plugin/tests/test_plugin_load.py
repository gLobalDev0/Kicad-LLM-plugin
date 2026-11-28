# -*- coding: utf-8 -*-
"""
KiCad'in eklentiyi yükleme biçimini taklit eder: klasör adı TİRELİ ("kicad-llm-plugin"),
`__import__(klasör_adı)` ile PAKET olarak içe aktarılır (göreli import dalı) ve ActionPlugin kaydolmalıdır.
wx / pcbnew SAHTEDİR; gerçek KiCad'de ayrıca denenmelidir.
"""
import os
import shutil
import sys
import tempfile
import types

SRC = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


class _Any(object):
    def __init__(self, *a, **k): pass
    def __call__(self, *a, **k): return _Any()
    def __getattr__(self, n): return _Any()


def fake(name):
    m = types.ModuleType(name)
    m.__getattr__ = lambda attr: type(attr, (_Any,), {})
    sys.modules[name] = m
    return m


def main():
    mods = {n: fake(n) for n in ("wx", "wx.aui", "wx.lib", "wx.lib.agw", "pcbnew")}
    for n, m in mods.items():
        if "." in n:
            parent, child = n.rsplit(".", 1)
            setattr(mods[parent], child, m)
    # wx.lib.agw.gradientbutton ARTIK içe aktarılmamalı (kullanılmıyordu; bazı wx kurulumlarında yok)
    assert "wx.lib.agw.gradientbutton" not in sys.modules

    registered = []

    class ActionPlugin(object):
        def register(self):
            self.defaults()
            registered.append(self)
    mods["pcbnew"].ActionPlugin = ActionPlugin

    tmp = tempfile.mkdtemp()
    dst = os.path.join(tmp, "kicad-llm-plugin")
    shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns("__pycache__", "tests", ".git"))
    sys.path.insert(0, tmp)
    sys.path = [p for p in sys.path if os.path.abspath(p) != SRC]  # düz-klasör dalına kaçmasın

    pkg = __import__("kicad-llm-plugin")
    assert pkg.__package__ == "kicad-llm-plugin"
    assert len(registered) == 1, registered
    plug = registered[0]
    assert plug.name and plug.category == "AITools", (plug.name, plug.category)
    assert "gradientbutton" not in " ".join(sys.modules), "agw.gradientbutton yüklenmemeli"
    print("PLUGIN LOAD OK  ->", plug.name)

    # Gerçek bir ImportError artık MASKELENMEZ: tek modülü bozup asıl hatanın göründüğünü doğrula
    for k in [k for k in sys.modules if k.startswith("kicad-llm-plugin")]:
        del sys.modules[k]
    with open(os.path.join(dst, "power_rails.py"), "w", encoding="utf-8") as f:
        f.write("import modul_yok_xyz\n")
    try:
        __import__("kicad-llm-plugin")
    except ImportError as ex:
        assert "modul_yok_xyz" in str(ex), ex
        print("real ImportError visible ok ->", ex)
    else:
        raise AssertionError("ImportError beklenirdi")
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
