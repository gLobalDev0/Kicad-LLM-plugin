# -*- coding: utf-8 -*-
"""groq_llm testi — ağ KULLANMAZ (urlopen sahte). KiCad/wx gerekmez."""
import io
import json
import os
import sys
import tempfile
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import groq_llm  # noqa: E402

os.environ["GROQ_API_KEY"] = "gsk_" + "x" * 40


def _http_error(code, message):
    body = json.dumps({"error": {"message": message}}).encode()
    return urllib.error.HTTPError("http://x", code, "err", {}, io.BytesIO(body))


class _Resp(object):
    def __init__(self, text):
        self._b = json.dumps({"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}).encode()

    def read(self): return self._b
    def __enter__(self): return self
    def __exit__(self, *a): return False


def fake_urlopen(script, calls):
    """script: {model: ('ok', text) | ('err', code, msg)}"""
    def _open(req, timeout=0):
        model = json.loads(req.data.decode())["model"]
        calls.append(model)
        kind = script[model]
        if kind[0] == "err":
            raise _http_error(kind[1], kind[2])
        return _Resp(kind[1])
    return _open


def with_model_files(text_lines, vision_lines):
    d = tempfile.mkdtemp()
    tp, vp = os.path.join(d, "m.txt"), os.path.join(d, "v.txt")
    open(tp, "w", encoding="utf-8").write(text_lines)
    open(vp, "w", encoding="utf-8").write(vision_lines)
    groq_llm.expected_model_file_path = lambda: tp
    groq_llm.expected_vision_model_file_path = lambda: vp


def main():
    # 1) dosya ayrıştırma: yorum, satır sonu yorumu, groq/ öneki, çoklu satır
    with_model_files("# yorum\nopenai/gpt-oss-20b  # not\n\ngroq/openai/gpt-oss-120b\n", "")
    assert groq_llm.load_groq_models() == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"], groq_llm.load_groq_models()
    assert groq_llm.load_vision_models() == [groq_llm.DEFAULT_VISION_MODEL]
    assert "scout" not in groq_llm.DEFAULT_VISION_MODEL, "kapatılmış Scout varsayılan olmamalı"
    print("parse ok")

    # 2) kota (429) -> GERÇEK yedek modele düşer (eskiden aynı model olduğu için düşmüyordu)
    with_model_files("openai/gpt-oss-20b\n", "")
    calls = []
    groq_llm.urllib.request.urlopen = fake_urlopen({
        "openai/gpt-oss-20b": ("err", 429, "rate limit"),
        "openai/gpt-oss-120b": ("ok", "merhaba"),
    }, calls)
    text, err = groq_llm.chat_completion([{"role": "user", "content": "hi"}])
    assert err is None and "merhaba" in text, (text, err)
    assert calls == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"], calls
    assert "[Model: openai/gpt-oss-120b]" in text
    print("fallback ok", calls)

    # 3) görsel: kapatılmış model -> açıklayıcı ipucu; metin modeline DÜŞMEZ
    with_model_files("openai/gpt-oss-20b\n", "meta-llama/llama-4-scout-17b-16e-instruct\n")
    calls = []
    groq_llm.urllib.request.urlopen = fake_urlopen({
        "meta-llama/llama-4-scout-17b-16e-instruct": (
            "err", 400, "The model `meta-llama/llama-4-scout-17b-16e-instruct` has been decommissioned "
                        "and is no longer supported."),
    }, calls)
    text, err = groq_llm.chat_completion(
        [{"role": "user", "content": "x"}], json_mode=True, models=groq_llm.load_vision_models())
    assert text is None and "groq_vision_model.txt" in err and "console.groq.com/docs/models" in err, err
    assert calls == ["meta-llama/llama-4-scout-17b-16e-instruct"], calls
    print("decommissioned hint ok")

    # 4) görsel zinciri: ilk model yoksa (404) ikincisi denenir
    with_model_files("openai/gpt-oss-20b\n", "eski/model\nqwen/qwen3.8-27b\n")
    calls = []
    groq_llm.urllib.request.urlopen = fake_urlopen({
        "eski/model": ("err", 404, "The model `eski/model` does not exist"),
        "qwen/qwen3.8-27b": ("ok", "devre çözüldü"),
    }, calls)
    text, err = groq_llm.chat_completion(
        [{"role": "user", "content": "x"}], json_mode=True, models=groq_llm.load_vision_models())
    assert err is None and "devre" in text and calls == ["eski/model", "qwen/qwen3.8-27b"], (text, err, calls)
    print("vision chain ok")

    # 5) 401 asla model değiştirmez
    with_model_files("openai/gpt-oss-20b\n", "")
    calls = []
    groq_llm.urllib.request.urlopen = fake_urlopen({
        "openai/gpt-oss-20b": ("err", 401, "invalid api key"),
        "openai/gpt-oss-120b": ("ok", "olmamalı"),
    }, calls)
    text, err = groq_llm.chat_completion([{"role": "user", "content": "x"}])
    assert text is None and calls == ["openai/gpt-oss-20b"], (text, err, calls)
    print("401 stops ok")

    # 6) örnek anahtar dosyası gerçek anahtar sayılmamalı
    ex = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "groq_api_key.txt.example")
    assert groq_llm._extract_key_from_file(ex) == "", "örnek dosya anahtar gibi okunmamalı"
    print("example key ok")
    print("GROQ OK")


if __name__ == "__main__":
    main()
