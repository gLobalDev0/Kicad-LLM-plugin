# Bakım turu (hata düzeltmeleri) — 28 Kas 2026

Her madde ayrı, küçük bir yama ve kendi testiyle doğrulandı.

## 1) Groq modelleri (kritik)
- `meta-llama/llama-4-scout-17b-16e-instruct` Groq'ta **17 Tem 2026'da kapatıldı** → fotoğraf özelliği hata veriyordu.
  Varsayılan görsel model `qwen/qwen3.8-27b` oldu. (`qwen3.6-27b` için de 14 Eyl 2026 kapanış duyurulmuştu.)
- «Yedek model» zinciri aslında yoktu (yedek = birincil, tekrarlar elendiği için). Şimdi `openai/gpt-oss-120b`
  gerçek yedek; kota (429)/hata olursa otomatik denenir. 401'de model değiştirilmez.
- `groq_model.txt` / `groq_vision_model.txt` artık çok satırlı: her satır bir model, sırayla denenir.
- Kaldırılmış model hatasında kullanıcıya hangi dosyayı düzenleyeceği söylenir. Eski 403 ipucu
  (`llama-3.1-8b-instant`, 16 Ağu 2026'da kapandı) düzeltildi. `groq_api_key.txt.example` eklendi.
- Testler: `tests/test_groq_llm.py`

## 2) Yerleşim
- `anchor_ref` çapa LİSTEDE SONRA gelirse **sessizce yok sayılıyordu** (projenin kendi örnek JSON'unda bile).
  İki geçişli çözümleme: ileri başvuru + zincir çalışır; döngü/bilinmeyen çapa uyarıyla ele alınır.
- Koordinatsız parçalar aynı noktaya biniyordu (3 direnç → hepsi 30,20). Çakışma çözücü: kaba kaplama
  tahminiyle en yakın boş noktaya kaydırır. LLM'in AÇIK verdiği koordinatlara dokunulmaz.
- Testler: `tests/test_placement.py`

## 3) Onay algılama
- «kartı çizmeden önce voltajı 24V yapalım mı?» gibi cümleler onay sayılıp JSON üretimini tetikliyordu.
  Soru (?) artık onay değil; cümle onay kelimesiyle başlamalı veya tam eşleşmeli. Test: `tests/test_approval.py`

## 4) Sağlamlaştırma
- Footprint kökü: `KICAD<sürüm>_FOOTPRINT_DIR` taranır (KiCad 10 dahil, en yeni önce); kök yoksa açık hata.
- Bakır bölge (zone): kapanış noktası tekrarlanıyordu (sıfır uzunluklu kenar) → 4 köşe. Bölgeler artık
  `ZONE_FILLER` ile doldurulur (uygulama sonunda ve yönlendirme sonunda); başarısızsa «B tuşu» uyarısı.
- Kullanılmayan `wx.lib.agw.gradientbutton` / `time` içe aktarmaları kaldırıldı (eksik wx modülü eklentiyi düşürürdü).
- `__init__.py` / `merhabaa_llm.py`: `except ImportError` asıl hatayı gizleyip yanıltıcı «No module named» veriyordu → kaldırıldı.
- Uygula onayı: kartta zaten olan ve SİLİNİP yenilenecek parçalar listelenir; «Geri Al ile tam geri alınamayabilir,
  önce kaydedin» uyarısı eklendi. Testler: `tests/test_apply_helpers.py`, `tests/test_plugin_load.py`

## Test (KiCad/wx gerekmez; sahte pcbnew/wx kullanır)
    for t in tests/test_*.py; do python3 $t || break; done

## Bilinen sınırlar (dürüst not)
**Testler gerçek KiCad'i ÇALIŞTIRMAZ.** Sahte `pcbnew`/`wx` yalnızca veri akışını doğrular; footprint yükleme,
`ZONE_FILLER`, AUI dock ve çizim gerçek KiCad'de elle denenmelidir.

Yönlendirici (`autoroute.py`):
- Açgözlü A*; rip-up & reroute YOK → sıkışık kartta bazı bağlantılar bulunamaz (listelenir, DSN yolu önerilir).
- Yalnız F.Cu/B.Cu; 4+ katmanlı kartta iç katmanlar kullanılmaz.
- Sabit ızgara (0.2 mm; büyük kartta otomatik irileşir) → ince adımlı (≤0.5 mm) QFP gibi parçalar güvenilir değil.
- Yalnız `m_MinClearance` (en az 0.2 mm) okunur; net class / özel kural (.kicad_dru) okunmaz → daha sıkı
  kurallarda DRC ihlali olabilir. Çıktıyı mutlaka KiCad DRC ile denetleyin.
- Mevcut zone'lar engel sayılmaz; diferansiyel çift, uzunluk eşitleme, empedans yok.
- Yönlendirme arka planda koşarken karta elle müdahale etmeyin (sonuç, başlangıçtaki anlık görüntüye göre eklenir).

KiCad API:
- Eklenti SWIG tabanlı `pcbnew.ActionPlugin` kullanır. KiCad 9'dan beri «deprecated»; geliştirici listesindeki
  Ocak 2026 yanıtına göre KiCad 10'da KALDIRILMADI (üçüncü taraf kaynaklar 11'i işaret ediyor). Uzun vadeli yol:
  IPC API (`kicad-python`) — çalışan KiCad'e bağlanan ayrı süreç; ciddi yeniden yazım gerektirir.
- Python'dan eklenen öğeler Geri Al yığınına güvenilir girmez → uygulamadan önce kaydedin.

---

# Bu sürümde eklenenler

## 1) Yeni sohbet
- «Yeni sohbet» düğmesi (eski «Temizle»): konuşmayı, bağlamı ve bekleyen tasarımı sıfırlar.
- Yanıt beklerken basılırsa, geç gelen yanıt yeni sohbete **sızmaz** (nesil sayacı).

## 2) Oturum içi sohbet hafızası
- Geçmişte yalnız temiz metin tutulur; kart anlık görüntüsü her istekte yalnız son mesaja eklenir.
- En son JSON tasarım tam kalır, eskileri kısaltılır; karakter/mesaj bütçesi aşılınca en eskiler atılır
  (`merhabaa_llm.HISTORY_MAX_CHARS`, `HISTORY_MAX_MSGS`).
- Üst çubukta «Bağlam: N mesaj» sayacı. Hafıza yalnız oturum içindir (KiCad kapanınca silinir).

## 3) Fotoğraftan devre → JSON → çizim
- Yazı alanının yanında «Fotoğraf Yükle». Yazı alanındaki metin görsele not olarak eklenir.
- Görsel 1280 px'e küçültülür, JPEG/base64 yapılır; Groq görsel modeline gider
  (varsayılan `qwen/qwen3.8-27b`; `groq_vision_model.txt` ile değişir — bkz. «Bakım turu» 1).
- Sonuç şema JSON'una çevrilir; «Karta şimdi çizilsin mi?» onayıyla çizilir.

## 4) PCB yolları (routing)
- JSON'a `nets` eklendi: `{"name":"+5V","pins":["U1.3","C1.1"]}` (pin = KiCad pad numarası).
  Pad'ler bu listeden ağlara atanır; LLM'in uydurduğu iz koordinatları artık kullanılmaz.
- `autoroute.py`: saf Python ızgara yönlendirici (A*, 45° kırılma, 2 katman + via, ağ başına genişlik,
  pad/iz/via/kart kenarı boşlukları). Arka plan iş parçacığında çalışır, KiCad donmaz.
- «Yolları çiz»: karttaki henüz izi olmayan ağları yönlendirir.
- «DSN / DSN aktar»: Freerouting gibi harici yönlendirici için Specctra DSN yazar;
  çıkan `.ses` dosyası KiCad'de Dosya → İçe Aktar → Specctra Oturumu ile geri alınır.
- Sınırlar: açgözlü yönlendirici (rip-up yok); ince adımlı (≤0.5 mm) QFP gibi çok yoğun kartlarda
  bağlayamadığı bağlantıları sohbette listeler; bunlar için DSN yolunu kullanın.

## Testler (KiCad/wx gerektirmez)
    python3 tests/test_autoroute.py
    python3 tests/test_pcb_pipeline.py   # sahte pcbnew ile
    python3 tests/test_history.py        # sahte wx ile
