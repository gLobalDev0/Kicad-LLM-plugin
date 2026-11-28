# -*- coding: utf-8 -*-
"""
KiCad AI PCB Asistanı Plugin
Groq/Grok LLM ile PCB tasarımı
"""

if __package__:
    # Paket olarak yüklenirken gerçek hata (ör. eksik modül) aynen görünsün; eskiden
    # `except ImportError` asıl hatayı gizleyip yanıltıcı "No module named merhabaa_llm" veriyordu.
    from .merhabaa_llm import MerhabaLLM
else:  # klasör doğrudan sys.path'teyse
    from merhabaa_llm import MerhabaLLM

# Plugin'i KiCad'e kaydet (KiCad "Refresh Plugins" yaptığında kayıt listesini
# kendisi sıfırlar; bu yüzden burada koşullu atlama YAPILMAZ. Pencere tekilliği
# merhabaa_llm._show_ui içinde pencere adıyla sağlanır.)
MerhabaLLM().register()
