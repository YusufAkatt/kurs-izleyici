# -*- coding: utf-8 -*-
"""[BULUT SURUMU - tek seferlik calisir] Ankara'da bos kontenjanli hafizlik kursu acilinca Telegram'dan haber verir.
Giris, sifre veya kod KULLANMAZ. Sadece herkese acik 'Acik Kurslar' sayfasina bakar."""
import json, os, sys, time, random, urllib.request, urllib.parse
from datetime import datetime

KLASOR = os.path.dirname(os.path.abspath(__file__))
AYAR = os.path.join(KLASOR, "ayarlar.json")
DURUM = os.path.join(KLASOR, "durum.json")
SAYFA = "https://e-yaygin.meb.gov.tr/pageKurslar.aspx"


def yaz(m):
    print(f"[{datetime.now():%H:%M:%S}] {m}", flush=True)


def ayar_oku():
    # Bilgiler koda degil, GitHub "Secrets" icinde saklanir.
    a = {"telegram_bot_token": os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
         "telegram_chat_id": os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
         "il": "Ankara", "aranan_kelime": "Haf",
         # WhatsApp (Meta Cloud API) tamamen istege bagli; eksikse atlanir.
         "wa_token": os.environ.get("WHATSAPP_TOKEN", "").strip(),
         "wa_phone_id": os.environ.get("WHATSAPP_PHONE_ID", "").strip(),
         "wa_to": os.environ.get("WHATSAPP_TO", "").strip().lstrip("+").replace(" ", ""),
         "wa_template": (os.environ.get("WHATSAPP_TEMPLATE") or "hello_world").strip()}
    if not a["telegram_bot_token"] or not a["telegram_chat_id"]:
        sys.exit("HATA: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID Secret olarak eklenmemis.")
    return a


def telegram(a, metin):
    url = f"https://api.telegram.org/bot{a['telegram_bot_token']}/sendMessage"
    veri = urllib.parse.urlencode({"chat_id": a["telegram_chat_id"], "text": metin}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, veri), timeout=20).read()
    except Exception as e:
        yaz(f"Telegram gonderilemedi: {e}")


def _wa_gonder(a, govde):
    url = f"https://graph.facebook.com/v21.0/{a['wa_phone_id']}/messages"
    veri = json.dumps({"messaging_product": "whatsapp", "to": a["wa_to"], **govde}).encode()
    istek = urllib.request.Request(url, veri, {"Authorization": "Bearer " + a["wa_token"],
                                              "Content-Type": "application/json"})
    urllib.request.urlopen(istek, timeout=20).read()


def whatsapp(a, metin):
    """Once duz metin dener (24 saatlik pencere aciksa gider, ucretsiz).
    Olmazsa onayli sablonla gonderir. Hata olursa sadece loga yazar, program durmaz."""
    if not (a["wa_token"] and a["wa_phone_id"] and a["wa_to"]):
        return
    try:
        _wa_gonder(a, {"type": "text", "text": {"body": metin[:4000]}})
        return
    except Exception as e:
        yaz(f"WhatsApp duz metin olmadi ({type(e).__name__}); sablon deneniyor.")
    try:
        if a["wa_template"] == "hello_world":
            sablon = {"name": "hello_world", "language": {"code": "en_US"}}
        else:
            tek = " | ".join(metin.split("\n"))[:900]
            sablon = {"name": a["wa_template"], "language": {"code": "tr"},
                      "components": [{"type": "body", "parameters": [{"type": "text", "text": tek}]}]}
        _wa_gonder(a, {"type": "template", "template": sablon})
    except Exception as e:
        yaz(f"WhatsApp gonderilemedi: {type(e).__name__}")


def bildir(a, metin):
    telegram(a, metin)
    whatsapp(a, metin)


def kurslari_cek(page, il, kelime):
    page.goto(SAYFA, wait_until="networkidle", timeout=60000)
    # Il secimi: gercek fare tiklamasi (sayfa kendi kendini yeniler)
    page.click("#cmbKursIlKodu_Input")
    page.wait_for_timeout(1500)
    page.click("#cmbKursIlKodu_DropDown li.rcbItem:text-is('" + il + "')")
    page.wait_for_timeout(4000)
    page.wait_for_load_state("networkidle", timeout=60000)
    secili = page.evaluate("() => $find('cmbKursIlKodu').get_text()")
    if secili != il:
        raise RuntimeError("Il secilemedi: " + str(secili))
    page.evaluate("(k) => { document.getElementById('txtKursAdi').value = k; }", kelime)
    page.click("#btnSearch")
    page.wait_for_timeout(5000)
    page.wait_for_load_state("networkidle", timeout=60000)
    page.wait_for_selector("#rgKurslar_ctl00", timeout=30000)
    sonuc = []
    while True:
        satirlar = page.evaluate(
            """() => [...document.querySelectorAll('#rgKurslar_ctl00 tbody tr.rgRow, #rgKurslar_ctl00 tbody tr.rgAltRow')]
                 .map(r => [...r.cells].map(c => c.innerText.trim()))""")
        for h in satirlar:
            if len(h) >= 12:
                sonuc.append({"no": h[1], "ad": h[2], "ilce": h[4], "kurum": h[5],
                              "yer": h[7], "bas": h[8], "kontenjan": h[11]})
        break  # 'Haf' aramasi birkac satir doner, tek sayfa yeter
    return sonuc


def kisitli_mi(k):
    t = (k["yer"] + " " + k["ad"] + " " + k["kurum"]).replace("İ", "i").replace("I", "i").lower()
    for a, b in (("ı","i"),("ö","o"),("ü","u"),("ş","s"),("ğ","g"),("ç","c")):
        t = t.replace(a, b)
    return any(x in t for x in ("sadece","kendi ogrenci","ogrencileri","yalnizca","basvuru yapabilir"))


def bos_yer_var(kontenjan):
    try:
        dolu, toplam = [int(x) for x in kontenjan.replace(" ", "").split("/")]
        return dolu < toplam
    except Exception:
        return False


def mesaj(k, baslik):
    return (f"{baslik}\n{k['ad']}\nIlce: {k['ilce']}\nKurum: {k['kurum']}\nYer: {k['yer']}\n"
            f"Baslangic: {k['bas']}\nKontenjan: {k['kontenjan']}\nKurs No: {k['no']}\n{SAYFA}")


def main():
    a = ayar_oku()
    from playwright.sync_api import sync_playwright
    durum = json.load(open(DURUM, encoding="utf-8")) if os.path.exists(DURUM) else {}
    ilk_calisma = "_ilk" not in durum
    hata = int(durum.get("_hata", 0))
    kurslar = None
    with sync_playwright() as p:
        tarayici = p.chromium.launch(headless=True)
        sayfa = tarayici.new_page()
        for deneme in range(2):
            try:
                kurslar = [k for k in kurslari_cek(sayfa, a["il"], a["aranan_kelime"])
                           if ("hafız" in k["ad"].lower() or "hafiz" in k["ad"].lower())
                           and not kisitli_mi(k)]
                break
            except Exception as e:
                yaz(f"Hata (deneme {deneme+1}): {e}")
        tarayici.close()
    if kurslar is None:
        hata += 1
        durum["_hata"] = hata
        if hata == 6:  # yaklasik yarim saat ust uste basarisiz
            bildir(a, "Uyari: Kurs sitesine ust uste ulasilamadi (bulut). Kontrol edin.")
        json.dump(durum, open(DURUM, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        sys.exit(1)
    durum["_hata"] = 0
    yaz(f"{len(kurslar)} hafizlik kursu bulundu.")
    for k in kurslar:
        onceki = durum.get(k["no"])
        bos = bos_yer_var(k["kontenjan"])
        if onceki is None:
            if bos:
                bildir(a, mesaj(k, "YENI KURS, BOS YER VAR!"))
            elif not ilk_calisma:
                bildir(a, mesaj(k, "Yeni kurs acildi ama kontenjan dolu."))
        elif not onceki["bos"] and bos:
            bildir(a, mesaj(k, "BOS YER ACILDI!"))
        durum[k["no"]] = {"bos": bos, "kontenjan": k["kontenjan"]}
    if ilk_calisma:
        ozet = "\n".join(f"- {k['ilce']}: {k['ad']} ({k['kontenjan']})" for k in kurslar) or "Su an hic hafizlik kursu yok."
        bildir(a, "Bulut surumu basladi. Su anki durum:\n" + ozet)
        durum["_ilk"] = True
    json.dump(durum, open(DURUM, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
