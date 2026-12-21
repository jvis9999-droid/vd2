#!/usr/bin/env python3
"""Generate a real QR code PNG for the lead-magnet CTA card.

Writes public/assets/qr_code.png using ERROR_CORRECT_H (high redundancy so it
scans even when scaled down on a video frame). The QR payload is the
pay-what-you-want homeowner policy exclusion audit landing page.
"""
import qrcode
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "public" / "assets" / "qr_code.png"

# Lead-magnet destination ( Gumroad / link-in-bio style ). Update to the real
# checkout/landing URL when the episode ships.
QR_URL = "https://gumroad.com/l/sinking-assets-policy-audit"

qr = qrcode.QRCode(
    version=None,
    error_correction=qrcode.constants.ERROR_CORRECT_H,
    box_size=20,
    border=4,
)
qr.add_data(QR_URL)
qr.make(fit=True)
img = qr.make_image(fill_color="#FACC15", back_color="#0B0E14").convert("RGB")
img.save(OUT, "PNG")
print(f"Wrote {OUT} ({img.size[0]}x{img.size[1]})")
