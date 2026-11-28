# -*- coding: utf-8 -*-
"""Groq OpenAI-uyumlu sohbet API (urllib, ek paket yok). Anahtar dosyaları: groq_llm ile aynı klasör."""

import json
import os
import re
import urllib.error
import urllib.request

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"
# 70b günlük TPD kotası sık dolar — varsayılan yalnızca 8b (Groq ücretsiz planda güvenli)
DEFAULT_MODEL = "openai/gpt-oss-20b"
# Görsel (fotoğraf) analizi için çok-kipli model; groq_vision_model.txt ile değiştirilebilir.
# NOT: meta-llama/llama-4-scout-17b-16e-instruct Groq'ta 17 Temmuz 2026'da kapatıldı,
# qwen/qwen3.6-27b de kapatılmak üzere duyurulmuştu (14 Eylül 2026). Güncel liste:
# https://console.groq.com/docs/vision
DEFAULT_VISION_MODEL = "qwen/qwen3.8-27b"
MAX_IMAGE_B64_BYTES = 3_800_000  # Groq: base64 görsel ~4 MB sınırı
# Birincil model kota/hata verirse sıradaki denenir. (Eskiden bu liste birincil modelle AYNIydı:
# tekrarlar elendiği için yedek mekanizması fiilen devre dışıydı.)
FALLBACK_MODELS = ("openai/gpt-oss-120b",)
# Bu modeller kota dolduğunda JSON üretimini kilitler; otomatik 8b'ye düşürülür
_HEAVY_MODEL_MARKERS = ("70b", "405b", "mixtral")

# gpt-oss gibi akıl yürütme modelleri düşünme token'larını max_tokens'tan harcar;
# bütçe düşükse "content" boş / yarım kalır (JSON kesilir). Bu yüzden geniş bütçe.
MAX_TOKENS_CHAT = 3000
MAX_TOKENS_JSON = 8000
MAX_TOKENS_JSON_RETRY = 12000

# Aşama 1 — tartışma: JSON YASAK
SYSTEM_PROMPT = """Sen KiCad 8 kullanan profesyonel bir PCB tasarım mühendisisin.

İŞ AKIŞI:
1) Kullanıcı bir kart istediğinde hemen JSON üretme, önce onay bekle.
2) Kullanıcının verdiği gereksinimleri incele. Eğer kullanıcı "kalanını sen belirle", "sen seç" veya kısa bir istek girerse eksik parametreleri (boyut, bileşenler, footprint vs.) kendin en ideal şekilde belirle. Kullanıcıyı soru yağmuruna tutma.
3) Mantıklı varsayımlarla oluşturduğun tasarımı ve bileşen listesini (KiCad kütüphane adlarıyla) kısaca özetle.
4) Tasarım özeti bitince kullanıcıya şunu söyle:
   «Tasarımı kartta çizmek için "Onaylıyorum" yazın veya Uygula düğmesine basın.»
5) JSON yalnızca kullanıcı açıkça onayladığında üretilir; o zamana kadar ```json``` bloğu YAZMA.

Kullanıcı Türkçe yazarsa Türkçe yanıt ver.
Kart anlık görüntüsü verilirse tutarlılık için kullan."""

# Aşama 2 — onay sonrası: yalnızca JSON + kısa onay
JSON_GENERATION_PROMPT = """Kullanıcı tasarımı ONAYLADI. Tartışma bitti.

Şimdi:
1) En fazla 3 cümle Türkçe onay özeti.
2) Hemen ardından TEK bir ```json ... ``` bloğu (başka kod bloğu yok).

JSON kuralları (schema_version = 1):
• board_mm, copper_layers, track_width_mm (güç yolu genişliği), via, components, nets, tracks, vias, zones
• Her bileşende mümkünse "footprint": "KütüphaneAdı:FootprintAdı" (KiCad 8 standart)
  Örnekler:
  - Package_TO_SOT_THT:TO-220-3_Vertical (7805 THT)
  - Package_TO_SOT_SMD:SOT-223-3_TabPin2
  - Capacitor_SMD:C_0805_2012Metric, Capacitor_SMD:CP_Elec_6.3x7.7
  - Resistor_SMD:R_0805_2012Metric
  - Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical
• Filtre kapasitörleri regülatör/buck yanına: "anchor_ref":"U2", "offset_mm":[-3,-4]
• type alanı da ver: connector_in, dc_dc, regulator_linear, resistor, capacitor, ...
• Bileşenleri güç akışına göre soldan sağa yerleştir; y_offset ile filtreleri grupla.
• copper_layers kullanıcı isteğine uygun (1/2/4/6).
• nets (ZORUNLU): bağlantı listesi. Her ağ için pin listesi "REF.PIN" biçiminde, PIN = KiCad pad numarası.
  Eklenti bu listeden pad'leri ağlara atar ve yolları (tracks/vias) KENDİ otomatik yönlendirir.
  Bu yüzden "tracks" ve "vias" alanlarını BOŞ dizi bırak ([]); iz koordinatı uydurma.
  Pad numarası ipuçları: 2 uçlu pasifler 1,2 · polarize kondansatör CP_Elec 1=(+) 2=(−) ·
  diyot D_SOD-123 1=K(katot) 2=A(anot) · TO-220-3 / 7805: 1=IN 2=GND 3=OUT ·
  SOT-223-3_TabPin2: 1,2,3 (+ tab=2) · PinHeader_1x02: 1,2.
  Güç/GND ağlarına gerçek ad ver ("+12V", "+5V", "GND"); sinyallere "N1", "SIG_OUT" gibi adlar ver.
• zones: GND pour.
• Geçerli JSON; yorum, "..." / "[...]" yer tutucuları ve sondaki virgül YOK. Sayılar birimsiz sayı olmalı (50, "50mm" değil).
• JSON bloğunu kısa tut (en fazla ~25 bileşen); açıklamayı JSON'dan ÖNCE yaz, bloktan sonra metin yazma.

Örnek iskelet:
{
  "schema_version": 1,
  "title": "Guc dagitim",
  "board_mm": {"width": 50, "height": 50},
  "copper_layers": 2,
  "track_width_mm": 0.5,
  "via": {"diameter_mm": 0.5, "drill_mm": 0.3},
  "components": [
    {"ref":"J1","value":"12V","type":"connector_in","footprint":"Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical","x_mm":4,"y_mm":25},
    {"ref":"U1","value":"LM2596","type":"dc_dc","footprint":"Converter_DCDC:Converter_DCDC_RECOM_R-78E-0.5","x_mm":16,"y_mm":25},
    {"ref":"C1","value":"10uF","type":"capacitor_electrolytic","footprint":"Capacitor_SMD:CP_Elec_6.3x7.7","anchor_ref":"U2","offset_mm":[-4,-5],"net":"+5V"},
    {"ref":"U2","value":"7805","type":"regulator_linear","footprint":"Package_TO_SOT_THT:TO-220-3_Vertical","x_mm":30,"y_mm":25}
  ],
  "nets": [
    {"name":"+12V","pins":["J1.1","U1.1"]},
    {"name":"+5V","pins":["U1.3","U2.1","C1.1"]},
    {"name":"GND","pins":["J1.2","U1.2","U2.2","C1.2"]}
  ],
  "tracks": [],
  "vias": [],
  "zones": [{"net":"GND","layer":"F.Cu","rect_mm":{"x":5,"y":5,"w":40,"h":8}}]
}"""


# Fotoğraftan devre çıkarımı (görsel modeli). Yanıt: kısa özet + TEK ```json bloğu.
VISION_PROMPT = """Sana hazır bir elektronik devrenin fotoğrafı / şeması / ekran görüntüsü verildi.
GÖREV: Görseldeki devreyi analiz et ve KiCad 8 için uygulanabilir tasarım JSON'u üret.

ADIMLAR
1) Görselde NET okuyabildiğin bileşenleri belirle (referans, değer, tür). Okuyamadığını UYDURMA;
   emin olmadığın bileşeni JSON'a koyma; özet metninde belirsizlik olarak yaz.
2) Bileşenler arası bağlantıları (hangi pin hangi pine / hangi ağa) çıkar.
3) En fazla 3-5 cümle Türkçe özet yaz (bileşen sayısı, devrenin amacı, belirsiz kısımlar).
4) Hemen ardından TEK bir ```json ... ``` bloğu ver; bloktan sonra metin yazma.

JSON KURALLARI (schema_version = 1)
• Alanlar: schema_version, title, board_mm{width,height}, copper_layers, track_width_mm, via, components, nets, tracks, vias, zones
• Her bileşen: ref, value, type, footprint (KiCad 8 standart \"Kütüphane:Ad\"), x_mm, y_mm
  type: resistor, capacitor, capacitor_electrolytic, inductor, diode, regulator_linear, regulator_smd, dc_dc, connector_in, connector_out, connector, generic
  Gerçek yerleşimi görselden orantıyla koy; belirsizse sinyal akışına göre soldan sağa yerleştir.
• nets (ZORUNLU): [{\"name\":\"+5V\",\"pins\":[\"U1.3\",\"C1.1\"]}, ...]  pin = \"REF.PADNO\".
  Pad numaraları: 2 uçlu pasifler 1,2 · polarize kondansatör 1=(+) 2=(−) · diyot SOD-123 1=K 2=A · TO-220-3 1,2,3.
• tracks ve vias: BOŞ dizi ([]). Eklenti yolları nets listesinden otomatik yönlendirir.
• Geçerli JSON: yorum, \"...\" yer tutucusu, sondaki virgül YOK; sayılar birimsiz.
• En fazla ~25 bileşen."""


def _plugin_dir():
    return os.path.dirname(os.path.abspath(__file__))


def expected_key_file_path():
    return os.path.join(_plugin_dir(), "groq_api_key.txt")


def expected_model_file_path():
    return os.path.join(_plugin_dir(), "groq_model.txt")


def expected_vision_model_file_path():
    return os.path.join(_plugin_dir(), "groq_vision_model.txt")


def _read_model_lines(path):
    """Dosyadaki model adları (sırayla). '#' sonrası yorum; boş satırlar atlanır; 'groq/' öneki silinir."""
    out = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.split("#", 1)[0].strip()
                if line:
                    out.append(line.replace("groq/", "").strip())
    except OSError:
        pass
    return out


def load_vision_models():
    """groq_vision_model.txt (satırlar sırayla denenir) > DEFAULT_VISION_MODEL."""
    return _read_model_lines(expected_vision_model_file_path()) or [DEFAULT_VISION_MODEL]


def load_vision_model():
    """Geriye dönük uyumluluk: zincirin ilk modeli."""
    return load_vision_models()[0]


def image_user_message(text, b64_data, mime="image/jpeg"):
    """OpenAI uyumlu çok-kipli kullanıcı mesajı (metin + base64 görsel)."""
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": text},
            {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, b64_data)}},
        ],
    }


def load_groq_models():
    """
    Model zinciri: groq_model.txt (satırlar sırayla) > (GROQ_MODEL env, 70b hariç) > DEFAULT_MODEL.
    KiCad'i yeniden başlatmadan model değiştirmek için groq_model.txt düzenleyin.
    """
    from_file = _read_model_lines(expected_model_file_path())
    if from_file:
        return from_file
    env_m = os.environ.get("GROQ_MODEL", "").strip()
    if env_m:
        low = env_m.lower()
        if any(x in low for x in _HEAVY_MODEL_MARKERS):
            print(
                "[groq_llm] GROQ_MODEL=%s atlandı (kota riski). "
                "Kalıcı: groq_model.txt içine openai/gpt-oss-20b yazın." % env_m
            )
        else:
            return [env_m.replace("groq/", "").strip()]
    return [DEFAULT_MODEL]


def load_groq_model():
    """Geriye dönük uyumluluk: zincirin ilk modeli."""
    return load_groq_models()[0]


_UUID_KEY = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _normalize_key_line(line):
    line = line.strip()
    if not line or line.startswith("#"):
        return ""
    if "GROQ_API_KEY" in line.upper() and "=" in line:
        line = line.split("=", 1)[1].strip().strip('"').strip("'")
    return line.strip()


def _is_plausible_secret(s):
    s = (s or "").strip()
    if not s or len(s) < 15:
        return False
    if " " in s or "\t" in s:
        return False
    low = s.lower()
    if "your" in low or "replace" in low or "buraya" in low or "örnek" in low:
        return False
    if s.startswith("gsk_") and len(s) >= 20:
        return True
    if _UUID_KEY.match(s):
        return True
    if len(s) >= 48 and re.match(r"^[A-Za-z0-9_\-./]+$", s):
        return True
    return False


def _extract_key_from_file(path):
    if not os.path.isfile(path):
        return ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw in f:
                line = _normalize_key_line(raw)
                if not line:
                    continue
                if _is_plausible_secret(line):
                    return line.strip().strip("\ufeff")
    except OSError:
        pass
    return ""


def _maybe_migrate_example_to_txt(key, source_path):
    txt = expected_key_file_path()
    ex = os.path.join(_plugin_dir(), "groq_api_key.txt.example")
    try:
        if not key or os.path.abspath(source_path) != os.path.abspath(ex):
            return
        if os.path.isfile(txt):
            st = os.stat(txt)
            if st.st_size > 0:
                return
    except OSError:
        return
    try:
        with open(txt, "w", encoding="utf-8") as out:
            out.write(key.strip() + "\n")
        print("[groq_llm] Anahtar groq_api_key.txt dosyasına kopyalandı (otomatik).")
    except OSError as e:
        print("[groq_llm] groq_api_key.txt yazılamadı: %s" % e)


def load_groq_api_key():
    k = os.environ.get("GROQ_API_KEY", "").strip()
    if k:
        k = k.strip().strip("\ufeff")
        if _is_plausible_secret(k) or (len(k) >= 16 and " " not in k and "\n" not in k):
            return k
    base = _plugin_dir()
    ordered = (
        ("groq_api_key.txt", os.path.join(base, "groq_api_key.txt")),
        ("groq_api_key.local", os.path.join(base, "groq_api_key.local")),
        ("groq_api_key.txt.example", os.path.join(base, "groq_api_key.txt.example")),
    )
    for label, path in ordered:
        key = _extract_key_from_file(path)
        if key:
            key = key.strip().strip("\ufeff")
            print("[groq_llm] API anahtarı kaynak: %s (%s)" % (label, path))
            _maybe_migrate_example_to_txt(key, path)
            return key
    print("[groq_llm] API anahtarı bulunamadı. Klasör: %s" % base)
    return ""


def _format_http_error(code, detail, model_used):
    snippet = detail[:900] if detail else ""
    try:
        j = json.loads(detail)
        inner = j.get("error") or {}
        if isinstance(inner, dict) and inner.get("message"):
            snippet = inner.get("message", snippet)
    except Exception:
        pass
    msg = "HTTP %s (model=%s)\n%s" % (code, model_used, snippet)
    low = (detail or "").lower()
    if code in (400, 404) and "model" in low and any(
        k in low for k in ("decommission", "does not exist", "not found", "no longer supported", "deprecated")
    ):
        msg += (
            "\n\nBu model Groq'ta kaldırılmış veya adı değişmiş olabilir.\n"
            "Düzeltme: eklenti klasöründeki groq_model.txt (metin) / groq_vision_model.txt (görsel) "
            "dosyasına güncel model adını yazın (her satır bir model; sırayla denenir).\n"
            "Güncel liste: https://console.groq.com/docs/models"
        )
    if code == 429:
        msg = (
            "Groq kota/limit aşıldı (HTTP 429).\n"
            "Günlük/dakikalık kotanız dolmuş olabilir.\n"
            "~1 dakika–1 saat bekleyin veya console.groq.com üzerinden kotayı kontrol edin.\n\n"
            + msg
        )
    return msg


def _should_try_next_model(http_code):
    """Sonraki modele geç: yetki, kota, model yok veya sunucu hatası."""
    return http_code in (400, 403, 404, 429, 500, 502, 503)


def chat_completion(messages, model=None, extra_system=None, json_mode=False, models=None):
    """
    messages: OpenAI biçimi.
    extra_system: onay/JSON aşamasında ek system mesajı.
    models: verilirse YALNIZCA bu modeller denenir (ör. görsel model; metin modeline düşülmez).
    Dönüş: (assistant_text veya None, hata_metni veya None)
    """
    if extra_system:
        messages = list(messages) + [{"role": "system", "content": extra_system}]

    key = load_groq_api_key()
    if not key:
        txt_path = expected_key_file_path()
        ex_path = os.path.join(_plugin_dir(), "groq_api_key.txt.example")
        return None, (
            "Groq API anahtarı okunamadı.\n\n"
            "Şunlardan BİRİ yeterli (Groq anahtarı genelde gsk_ ile başlar):\n"
            "  1) Dosya: %s\n"
            "  2) Aynı klasörde: %s\n"
            "  3) Kabuk: export GROQ_API_KEY='gsk_...'\n\n"
            "Eklenti klasörü: %s"
            % (txt_path, ex_path, _plugin_dir())
        )

    key = key.strip().strip("\ufeff")
    if models:
        chain = list(models)  # çağıranın zinciri (ör. görsel modeller): metin modeline DÜŞÜLMEZ
    else:
        chain = ([model] if model else load_groq_models()) + list(FALLBACK_MODELS)
        if any(x in chain[0].lower() for x in _HEAVY_MODEL_MARKERS):
            print("[groq_llm] %s → %s (günlük kota koruması)" % (chain[0], DEFAULT_MODEL))
            chain[0] = DEFAULT_MODEL
    models_order = []
    for m in chain:
        m = m.replace("groq/", "").strip()
        if m and m not in models_order:
            models_order.append(m)
    primary = models_order[0] if models_order else DEFAULT_MODEL

    headers_base = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "KiCad-MerhabaLLM/2.0 (+https://kicad.org; Groq-OpenAI-client)",
    }

    last_err = ""
    retried_big = False
    for attempt_model in models_order:
        payload = {
            "model": attempt_model,
            "messages": messages,
            "temperature": 0.2 if json_mode else 0.35,
            "max_tokens": MAX_TOKENS_JSON if json_mode else MAX_TOKENS_CHAT,
        }
        if "gpt-oss" in attempt_model.lower():
            payload["reasoning_effort"] = "low"
        data = json.dumps(payload).encode("utf-8")
        hdrs = dict(headers_base)
        hdrs["Authorization"] = "Bearer " + key
        req = urllib.request.Request(
            GROQ_CHAT_URL,
            data=data,
            headers=hdrs,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            try:
                detail = e.read().decode("utf-8", errors="replace")
            except Exception:
                detail = str(e)
            msg = _format_http_error(e.code, detail, attempt_model)
            last_err = msg
            if e.code == 401:
                return None, msg
            if _should_try_next_model(e.code) and attempt_model != models_order[-1]:
                print(
                    "[groq_llm] %s @ %s — sonraki model deneniyor…"
                    % (e.code, attempt_model)
                )
                continue
            if e.code == 403:
                return None, msg + (
                    "\n\nGroq 403: groq_model.txt içine openai/gpt-oss-20b yazmayı deneyin."
                )
            return None, msg
        except urllib.error.URLError as e:
            return None, "Bağlantı hatası: %s" % e.reason
        except Exception as e:
            return None, str(e)

        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            return None, "Geçersiz JSON yanıtı"

        try:
            choice = body["choices"][0]
            text = (choice.get("message", {}).get("content") or "").strip()
            finish = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError, AttributeError):
            return None, "Beklenmeyen yanıt: %s" % raw[:500]

        if (not text or finish == "length") and json_mode and not retried_big:
            # Kesilmiş/boş yanıt: bir kez daha, daha büyük bütçeyle dene
            retried_big = True
            print("[groq_llm] %s: yanıt boş/kesik (finish=%s) — büyük bütçeyle tekrar." % (attempt_model, finish))
            payload["max_tokens"] = MAX_TOKENS_JSON_RETRY
            try:
                req = urllib.request.Request(
                    GROQ_CHAT_URL, data=json.dumps(payload).encode("utf-8"),
                    headers=hdrs, method="POST",
                )
                with urllib.request.urlopen(req, timeout=120) as resp:
                    body = json.loads(resp.read().decode("utf-8", errors="replace"))
                choice = body["choices"][0]
                text = (choice.get("message", {}).get("content") or "").strip()
                finish = choice.get("finish_reason")
            except Exception as e:  # noqa
                print("[groq_llm] tekrar deneme başarısız: %s" % e)

        if not text:
            return None, (
                "Model boş yanıt döndürdü (finish=%s, model=%s). "
                "Genelde akıl yürütme token'ları bütçeyi doldurur; tekrar deneyin "
                "veya groq_model.txt içinde farklı bir model seçin." % (finish, attempt_model)
            )
        if finish == "length":
            text += "\n\n[Uyarı: yanıt token sınırında kesildi.]"
        if not models and attempt_model != primary:
            text = "[Model: %s]\n\n%s" % (attempt_model, text)
        return text, None

    return None, last_err or "Bilinmeyen API hatası."
