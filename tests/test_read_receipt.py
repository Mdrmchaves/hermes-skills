import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import zxingcpp
from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1] / "skills/nota-fiscal/scripts"))
import read_receipt as r


def fake_key(state="42", model="65"):
    """Made-up receipt with a valid checksum."""
    body = f"{state}2612{'11222333000181'}{model}{'001'}{'000000123'}{'1'}{'12345678'}"
    total = sum(int(d) * (2 + i % 8) for i, d in enumerate(reversed(body)))
    check = 11 - total % 11
    return body + str(0 if check > 9 else check)


KEY = fake_key()
URL = f"https://sat.sef.sc.gov.br/nfce/consulta?p={KEY}|2|1|1|ABCDEF0123456789ABCDEF0123456789ABCDEF01"
ITEMS = "<html><script>var qtd='9,99'</script><p>LEITE 1L</p><p>Qtde.: 2 Vl. Unit.: 5,49</p><p>CPF: 123.456.789-09</p></html>"


def photo(text, size, canvas):
    code = Image.fromarray(zxingcpp.write_barcode_to_image(zxingcpp.create_barcode(text, zxingcpp.BarcodeFormat.QRCode), scale=-size))
    page = Image.new("RGB", canvas, "white")
    page.paste(code, (canvas[0] // 3, canvas[1] - code.height - 40))
    path = Path(tempfile.mkdtemp()) / "photo.jpg"
    page.rotate(4, expand=True, fillcolor="gray").save(path, quality=80)
    return str(path)


class ReadReceipt(unittest.TestCase):
    def read(self, source, html=None, error=None):
        with patch.object(r, "download", return_value=html, side_effect=error) as self.download:
            return r.read(source)

    def test_photo_with_readable_page(self):
        result = self.read(photo(URL, 400, (1200, 1600)), ITEMS)
        self.assertEqual(("ok", KEY, "SC", "2026-12", URL),
                         tuple(result[f] for f in ("status", "receiptKey", "state", "issuedMonth", "url")))
        self.assertIn("LEITE 1L", result["text"])

    def test_small_code_in_photo_of_whole_receipt(self):
        self.assertEqual(KEY, self.read(photo(URL, 150, (700, 1280)), ITEMS)["receiptKey"])

    def test_cpf_and_scripts_are_left_out(self):
        text = self.read(URL, ITEMS)["text"]
        self.assertNotIn("123.456.789-09", text)
        self.assertNotIn("9,99", text)
        self.assertEqual("CPF: [CPF]", r.page_text("<p>CPF: 12345678909</p>"))
        self.assertIn(KEY, r.page_text(f"<p>{KEY}</p>"))

    def test_captcha_keeps_key_and_link(self):
        result = self.read(URL, '<div class="cf-turnstile"></div>')
        self.assertEqual(("captcha", KEY, URL), (result["status"], result["receiptKey"], result["url"]))

    def test_items_win_over_an_unused_captcha_script(self):
        self.assertEqual("ok", self.read(URL, ITEMS + "<script src='recaptcha.js'></script>")["status"])

    def test_pasted_details_link_takes_the_key_from_the_page(self):
        link = "https://sat.sef.sc.gov.br/tax.NET/NFCe_Detalhes.aspx?id=abc"
        grouped = " ".join(KEY[i:i + 4] for i in range(0, 44, 4))
        result = self.read(link, f"{ITEMS}<span>{grouped}</span>")
        self.assertEqual(("ok", KEY, "SC"), (result["status"], result["receiptKey"], result["state"]))
        self.assertIsNone(self.read(link, ITEMS)["receiptKey"])
        self.assertEqual("captcha", self.read(link, "cf-turnstile")["status"])

    def test_page_without_items_says_why(self):
        result = self.read(URL, "<p>Nota não encontrada</p>")
        self.assertEqual(("no_page", "Nota não encontrada"), (result["status"], result["reason"]))

    def test_unreachable_page_keeps_key(self):
        result = self.read(URL, error=TimeoutError("timed out"))
        self.assertEqual(("no_page", KEY), (result["status"], result["receiptKey"]))

    def test_other_links_are_never_opened(self):
        for url in (f"https://evil.example/?p={KEY}", f"https://sat.sef.sc.gov.br.evil.example/?p={KEY}",
                    f"file:///x.gov.br?p={KEY}", f"https://x.gov.br@evil.example/?p={KEY}"):
            for source in (url, photo(url, 400, (1200, 1600))):
                if source.startswith("file:"):
                    continue
                self.assertEqual({"status": "no_qr"}, self.read(source, ITEMS), url)
                self.download.assert_not_called()

    def test_code_without_receipt_key_is_not_opened(self):
        self.assertEqual({"status": "no_qr"}, self.read(photo("https://sat.sef.sc.gov.br/", 400, (1200, 1600)), ITEMS))
        self.download.assert_not_called()

    def test_redirect_outside_government_is_refused(self):
        with self.assertRaises(OSError):
            r.GovernmentRedirects().redirect_request(None, None, 302, "", {}, "https://evil.example/")

    def test_wrong_checksum_or_model_is_refused(self):
        wrong = KEY[:43] + str((int(KEY[43]) + 1) % 10)
        self.assertIsNone(r.find_key(URL.replace(KEY, wrong)))
        self.assertIsNone(r.find_key(URL.replace(KEY, fake_key(model="55"))))

    def test_picture_without_code(self):
        path = Path(tempfile.mkdtemp()) / "blank.png"
        Image.new("RGB", (600, 600), "white").save(path)
        self.assertEqual({"status": "no_qr"}, self.read(str(path)))


if __name__ == "__main__":
    unittest.main()
