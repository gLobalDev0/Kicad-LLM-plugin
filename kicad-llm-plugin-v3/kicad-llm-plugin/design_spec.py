# -*- coding: utf-8 -*-
"""Asistan yanıtından uygulanabilir PCB tasarım JSON'u çıkarma ve doğrulama."""

import json
import re

SCHEMA_VERSION = 1

# Kullanıcı onayı — JSON üretimini tetikler
_APPROVAL_RE = re.compile(
    r"(?i)^\s*("
    r"onayl[ıi]yorum|onaylad[ıi]m|onayla|"
    r"uygula|tamam[,.]?\s*çiz|çiz(?:elim|sin)?|"
    r"haz[ıi]r(?:ım)?|json\s*üret|başla|"
    r"devam\s*et|kart[ıa]\s*çiz"
    r")\s*[.!]?$",
)

# Asistan tasarım önerdi (JSON yokken Uygula'yı «hazır» göstermek için)
_PROPOSED_HINTS = (
    "onaylıyorum",
    "uygula düğmes",
    "uygula buton",
    "tasarımı kartta çizmek",
    "özet tasarım",
    "önerilen bileşen",
    "eksik parametre",
    "topoloji",
)


# "Onaylıyorum, kartı çiz." gibi kısa onay + ek söz; ama ONAY KELİMESİYLE başlamalı.
_APPROVAL_LEAD_RE = re.compile(r"(?i)^\s*(onayl[ıi]yorum|onaylad[ıi]m)\b")


def is_approval_message(text):
    """
    Kullanıcı metni onay / çiz komutu mu?
    Eskiden «kartı çiz» gibi ifadeler cümlenin HERHANGİ bir yerinde geçince (ör. «kartı çizmeden önce
    voltajı 24V yapalım mı?») onay sayılıyordu; bu da istenmeyen JSON üretimini/çizimi tetikliyordu.
    Şimdi: soru (?) asla onay değildir; tam eşleşme veya cümle onay kelimesiyle başlamalı.
    """
    if not text:
        return False
    t = text.strip()
    if "?" in t:
        return False
    if _APPROVAL_RE.match(t):
        return True
    return len(t) < 60 and bool(_APPROVAL_LEAD_RE.match(t))


def assistant_proposed_design(text):
    """Asistan tartışma sonunda tasarım önerdi mi (henüz JSON olmasa bile)?"""
    if not text:
        return False
    low = text.lower()
    if extract_json_block(text):
        return True
    hits = sum(1 for h in _PROPOSED_HINTS if h in low)
    return hits >= 2


def _loads_lenient(chunk):
    """json.loads; başarısızsa yorum ve sondaki virgülleri temizleyip tekrar dener."""
    try:
        return json.loads(chunk)
    except json.JSONDecodeError:
        pass
    cleaned = re.sub(r"^\s*//.*$", "", chunk, flags=re.MULTILINE)
    cleaned = re.sub(r",(\s*[}\]])", r"\1", cleaned)
    return json.loads(cleaned)


def _looks_like_design(obj):
    return isinstance(obj, dict) and (
        obj.get("schema_version") is not None
        or ("components" in obj and "board_mm" in obj)
    )


def extract_json_block(text):
    """Metinden ilk geçerli tasarım JSON nesnesini döndürür veya None."""
    if not text:
        return None
    # 1) ```json ... ``` çiti (açılış var, kapanış yoksa da dene)
    for m in re.finditer(r"```(?:json|JSON)?\s*(\{.*?)(?:```|\Z)", text, re.DOTALL):
        body = m.group(1).strip()
        try:
            obj = _loads_lenient(body)
            if _looks_like_design(obj):
                return obj
        except json.JSONDecodeError:
            pass
        # çit içinde JSON'dan sonra metin varsa raw_decode ile ilk nesneyi al
        try:
            obj, _ = json.JSONDecoder().raw_decode(body)
            if _looks_like_design(obj):
                return obj
        except json.JSONDecodeError:
            pass
    # 2) Metindeki her '{' konumundan raw_decode dene (dize içindeki süslü
    #    parantezleri doğru işler; boşluklu/biçimli JSON'u da yakalar)
    dec = json.JSONDecoder()
    pos = text.find("{")
    while pos >= 0:
        try:
            obj, _ = dec.raw_decode(text[pos:])
            if _looks_like_design(obj):
                return obj
        except json.JSONDecodeError:
            pass
        pos = text.find("{", pos + 1)
    return None


def strip_json_block(text):
    """Görüntü için: JSON çitini metinden çıkarır (düzyazı kısmı kalır)."""
    if not text:
        return ""
    out = re.sub(r"```(?:json|JSON)?\s*\{.*?(?:```|\Z)", "", text, flags=re.DOTALL)
    return out.strip()


def _num(v, default=None):
    """'5', '5.0', '5 mm', '5,5' -> float; olmazsa default."""
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        m = re.search(r"-?\d+(?:[.,]\d+)?", v)
        if m:
            return float(m.group(0).replace(",", "."))
    return default


_PIN_SPLIT_RE = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*?)\s*[.:\-/]\s*([A-Za-z0-9_+\-]+)\s*$")


def split_pin_ref(text):
    """'U1.2' / 'U1:2' / 'U1-2' -> ('U1', '2'); çözülemezse None."""
    if isinstance(text, dict):
        ref = text.get("ref") or text.get("component")
        pin = text.get("pin") or text.get("pad") or text.get("number")
        if ref is not None and pin is not None:
            return str(ref).strip(), str(pin).strip()
        return None
    if not isinstance(text, str):
        return None
    m = _PIN_SPLIT_RE.match(text)
    if not m:
        return None
    return m.group(1), m.group(2)


def normalize_nets(raw, known_refs=None):
    """
    LLM'in verdiği ağ listesini tek biçime çevirir:
      [{"name": "+5V", "pins": [("U1", "3"), ("C1", "1")], "width_mm": 0.6?}, ...]
    Kabul edilen girişler: {ad: [pinler]}  veya  [{"name"|"net": ad, "pins"|"nodes": [...]}].
    Bilinmeyen referanslı / çözülemeyen pinler atılır; (nets, uyarılar) döner.
    """
    warns = []
    items = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            items.append({"name": k, "pins": v})
    elif isinstance(raw, list):
        for it in raw:
            if isinstance(it, dict):
                items.append(it)
    else:
        return [], warns
    seen_pins = {}
    nets = []
    for it in items:
        name = str(it.get("name") or it.get("net") or "").strip()
        pins_raw = it.get("pins") or it.get("nodes") or it.get("connections") or []
        if not name or not isinstance(pins_raw, list):
            continue
        pins = []
        for pr in pins_raw:
            sp = split_pin_ref(pr)
            if sp is None:
                warns.append("Ağ %s: pin çözülemedi (%r) — atlandı." % (name, pr))
                continue
            if known_refs is not None and sp[0] not in known_refs:
                warns.append("Ağ %s: bilinmeyen bileşen %s — atlandı." % (name, sp[0]))
                continue
            if sp in seen_pins and seen_pins[sp] != name:
                warns.append("Pin %s.%s hem %s hem %s ağında; ilki korundu." % (sp[0], sp[1], seen_pins[sp], name))
                continue
            seen_pins[sp] = name
            if sp not in pins:
                pins.append(sp)
        entry = {"name": name, "pins": pins}
        w = _num(it.get("width_mm"))
        if w:
            entry["width_mm"] = w
        nets.append(entry)
    return nets, warns


def normalize_spec(spec):
    """LLM'in sık yaptığı biçim sapmalarını düzeltir (yerinde kopya üzerinde)."""
    if not isinstance(spec, dict):
        return spec
    spec = dict(spec)
    bm = spec.get("board_mm")
    if isinstance(bm, (list, tuple)) and len(bm) >= 2:
        bm = {"width": bm[0], "height": bm[1]}
    if isinstance(bm, dict):
        bm = dict(bm)
        if "width" not in bm and "w" in bm:
            bm["width"] = bm["w"]
        if "height" not in bm and "h" in bm:
            bm["height"] = bm["h"]
        for k in ("width", "height"):
            if k in bm:
                bm[k] = _num(bm[k], bm[k])
        spec["board_mm"] = bm
    if "copper_layers" in spec:
        n = _num(spec["copper_layers"])
        if n is not None:
            spec["copper_layers"] = int(n)
    comps = []
    for c in spec.get("components") or []:
        if not isinstance(c, dict):
            continue
        c = dict(c)
        if "x_mm" not in c and "x" in c:
            c["x_mm"] = c["x"]
        if "y_mm" not in c and "y" in c:
            c["y_mm"] = c["y"]
        for k in ("x_mm", "y_mm", "rot_deg"):
            if k in c:
                c[k] = _num(c[k], None if k != "rot_deg" else 0.0)
                if c[k] is None:
                    del c[k]
        comps.append(c)
    if isinstance(spec.get("components"), list):
        spec["components"] = comps
    if "nets" in spec:
        refs = set(c.get("ref") for c in comps if c.get("ref"))
        nets, warns = normalize_nets(spec.get("nets"), known_refs=refs if refs else None)
        spec["nets"] = nets
        if warns:
            spec["_warnings"] = list(spec.get("_warnings") or []) + warns
    return spec


def validate_spec(spec):
    errs = []
    if not isinstance(spec, dict):
        return None, ["Tasarım verisi bir JSON nesnesi olmalı."]
    spec = normalize_spec(spec)
    # schema_version eksikse otomatik ekle
    if spec.get("schema_version") is None:
        spec = dict(spec)
        spec["schema_version"] = SCHEMA_VERSION
    if spec.get("schema_version") != SCHEMA_VERSION:
        errs.append(
            "schema_version %s bekleniyor (bulunan: %s)."
            % (SCHEMA_VERSION, spec.get("schema_version"))
        )
    board = spec.get("board_mm")
    if not isinstance(board, dict):
        errs.append("board_mm {width, height} zorunlu.")
    else:
        for k in ("width", "height"):
            try:
                float(board[k])
            except (TypeError, ValueError, KeyError):
                errs.append("board_mm.%s sayı olmalı." % k)
    try:
        n = int(spec.get("copper_layers", 2))
        if n not in (1, 2, 4, 6):
            errs.append("copper_layers 1, 2, 4 veya 6 olmalı.")
    except (TypeError, ValueError):
        errs.append("copper_layers tam sayı olmalı.")
    if not isinstance(spec.get("components"), list):
        errs.append("components bir dizi olmalı.")
    for key in ("tracks", "vias", "zones", "nets"):
        if key in spec and not isinstance(spec[key], list):
            errs.append("%s bir dizi olmalı." % key)
    if errs:
        return None, errs
    return spec, []


def parse_from_assistant(text):
    if not text or not text.strip():
        return None, [
            "Model boş yanıt döndürdü (muhtemelen token sınırı doldu). "
            "Tekrar deneyin veya groq_model.txt içinde başka bir model seçin."
        ]
    raw = extract_json_block(text)
    if raw is None:
        if "```" in text and text.count("```") % 2 == 1:
            return None, ["JSON yanıtı yarıda kesilmiş görünüyor (token sınırı). Tekrar deneyin."]
        return None, [
            "Uygulanabilir JSON yok. Önce sohbette tasarımı netleştirin, "
            "sonra «Onaylıyorum» yazın veya Uygula ile JSON isteyin."
        ]
    return validate_spec(raw)
