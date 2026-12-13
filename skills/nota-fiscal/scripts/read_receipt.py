"""Reads a Brazilian consumer receipt (NFC-e) from a photo of its QR code or from a link to its page.

Usage: read_receipt.py <image path or link>

Prints one JSON object. "status" is one of:
  ok       the tax office page was read; its text is in "text"
  captcha  the page asks for a human check; this script does not try to get past it
  no_page  the page could not be read or shows no items; "reason" has the error or the start of the page
  no_qr    no receipt QR code was found, or the link is not from a tax office
Except for no_qr, the result also has "receiptKey", "issuedMonth", "state" and "url". The first three are null when a
pasted link and its page do not show the access key.
"""

import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

MAX_BYTES = 2_000_000
TIMEOUT_SECONDS = 25
CAPTCHA = re.compile(r"captcha|turnstile|challenges\.cloudflare\.com|cf-chl", re.I)
CPF = re.compile(r"(?<!\d)\d{3}\.?\d{3}\.?\d{3}-?\d{2}(?!\d)")
STATES = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI",
    "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
    "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def is_government_url(url):
    """The link comes from a picture, so only tax office hosts are ever opened."""
    parts = urllib.parse.urlsplit(url)
    return parts.scheme in ("http", "https") and (parts.hostname or "").endswith(".gov.br")


def find_key(url):
    """The 44-digit access key, or None. Model 65 is the consumer receipt; the last digit is a checksum."""
    for key in re.findall(r"(?<!\d)\d{44}(?!\d)", urllib.parse.unquote(url)):
        total = sum(int(digit) * (2 + i % 8) for i, digit in enumerate(reversed(key[:43])))
        check = 11 - total % 11
        if key[20:22] == "65" and key[:2] in STATES and int(key[43]) == (0 if check > 9 else check):
            return key
    return None


def read_qr_codes(path):
    """Texts of the QR codes in the picture. Small codes in a photo of a whole receipt often need enlarging."""
    import zxingcpp
    from PIL import Image, ImageOps

    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("L")
    for scale in (1, 2, 3):
        size = (image.width * scale, image.height * scale)
        if scale > 1 and max(size) > 8000:
            break
        resized = image if scale == 1 else image.resize(size, Image.Resampling.LANCZOS)
        texts = [code.text for code in zxingcpp.read_barcodes(resized, formats=zxingcpp.BarcodeFormat.QRCode)]
        if texts:
            return texts
    return []


class GovernmentRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_government_url(newurl):
            raise urllib.error.URLError("redirect to a host outside .gov.br")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    """The page's HTML, also when the server answers with an error status, which is how some captchas arrive."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; receipt-reader/1.0)"})
    try:
        response = urllib.request.build_opener(GovernmentRedirects).open(request, timeout=TIMEOUT_SECONDS)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read(MAX_BYTES).decode(charset, "replace")


class PageText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in ("script", "style")

    def handle_endtag(self, tag):
        self.hidden -= tag in ("script", "style") and self.hidden > 0

    def handle_data(self, data):
        line = " ".join(data.split())
        if line and not self.hidden:
            self.lines.append(line)


def page_text(html):
    parser = PageText()
    parser.feed(html)
    return CPF.sub("[CPF]", "\n".join(parser.lines))


def has_items(text):
    return bool(re.search(r"\bqtd|\bquantidade", text, re.I) and re.search(r"\d,\d{2}\b", text))


def describe(key, url):
    month = f"20{key[2:4]}-{key[4:6]}" if key else None
    return {"receiptKey": key, "issuedMonth": month, "state": STATES[key[:2]] if key else None, "url": url}


def read(source):
    is_link = re.match(r"https?://", source, re.I)
    links = [url for url in ([source] if is_link else read_qr_codes(source)) if is_government_url(url)]
    url = next((url for url in links if find_key(url)), source if is_link and links else None)
    if not url:
        return {"status": "no_qr"}

    key = find_key(url)
    try:
        html = download(url)
    except OSError as error:
        return {"status": "no_page", **describe(key, url), "reason": str(error)}
    text = page_text(html)
    if has_items(text):
        # The details page that opens after the human check may have the key only in its text, in groups of 4 digits.
        key = key or find_key(re.sub(r"(?<=\d)[ .](?=\d)", "", text))
        return {"status": "ok", **describe(key, url), "text": text}
    if CAPTCHA.search(html):
        return {"status": "captcha", **describe(key, url)}
    return {"status": "no_page", **describe(key, url), "reason": text[:500]}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(read(sys.argv[1]), ensure_ascii=False, indent=1))
