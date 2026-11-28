# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import design_spec as d

YES = ["Onaylıyorum", "onaylıyorum.", "ONAYLIYORUM!", "Onayladım", "Tamam, çiz", "tamam çiz", "uygula",
       "çiz", "Kartı çiz", "json üret", "başla", "devam et", "Onaylıyorum, kartı çiz", "onaylıyorum ama GND'yi kalın yap"]
NO = ["kartı çizmeden önce giriş voltajını 24V yapalım mı?", "kartı çiz ama önce C1'i değiştir",
      "onaylıyor musun?", "Önce 5V çıkışı ekleyelim", "", "   ", "uygulamadan önce kondansatörü büyüt",
      "bu devreyi onaylıyorum diyebilmem için 3.3V da lazım"]
for t in YES:
    assert d.is_approval_message(t), ("onay olmalı:", t)
for t in NO:
    assert not d.is_approval_message(t), ("onay OLMAMALI:", t)
print("APPROVAL OK", len(YES), "evet /", len(NO), "hayır")
