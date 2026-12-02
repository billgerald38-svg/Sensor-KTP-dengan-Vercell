import base64
import hashlib
import io
import os
import sys
import pytest
from PIL import Image, ImageDraw

# Pastikan root directory proyek masuk ke sys.path agar api.index dapat diimpor
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from api.index import app, KTP_COORDINATES


@pytest.fixture
def client():
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client


def create_dummy_ktp_with_exif(width=1000, height=630):
    """Membuat gambar e-KTP simulasi berwarna biru terang yang disuntikkan metadata EXIF/GPS."""
    img = Image.new("RGB", (width, height), color=(135, 206, 235))
    draw = ImageDraw.Draw(img)

    # Gambar blok putih & garis hitam simulasi teks di area NIK
    rx, ry, rw, rh = KTP_COORDINATES['nik']
    x1, y1 = int(rx * width), int(ry * height)
    x2, y2 = int((rx + rw) * width), int((ry + rh) * height)
    draw.rectangle([x1, y1, x2, y2], fill=(255, 255, 255))
    for offset in range(10, x2 - x1 - 10, 22):
        draw.rectangle([x1 + offset, y1 + 10, x1 + offset + 8, y2 - 10], fill=(15, 15, 15))

    # Suntikkan metadata EXIF palsu (Make = 271, Model = 272, Software = 305)
    exif = Image.Exif()
    exif[271] = "SimulatedPhoneBrand"
    exif[272] = "CameraModelX100"
    exif[305] = "OriginalCameraFirmware"

    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", exif=exif.tobytes(), quality=95)
    encoded = base64.b64encode(buffer.getvalue()).decode("utf-8")
    return f"data:image/jpeg;base64,{encoded}"


def test_exif_metadata_is_stripped(client):
    """Memastikan seluruh metadata EXIF/perangkat terhapus 100% pada gambar hasil."""
    payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": ["nik"],
        "watermark": "Verifikasi Uji Keamanan",
        "mode": "black"
    }

    response = client.post("/proses-ktp", json=payload)
    assert response.status_code == 200

    data = response.get_json()
    assert data["status"] == "success"

    _, b64_result = data["result_image"].split(",", 1)
    output_bytes = base64.b64decode(b64_result)
    output_img = Image.open(io.BytesIO(output_bytes))

    output_exif = output_img.getexif()
    assert len(output_exif) == 0, f"Metadata EXIF masih ditemukan: {dict(output_exif)}"


def test_nik_pixels_are_destructively_redacted(client):
    """Memastikan piksel pada area NIK benar-benar tertimpa blok hitam pekat."""
    payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": ["nik"],
        "watermark": "",
        "mode": "black"
    }

    response = client.post("/proses-ktp", json=payload)
    data = response.get_json()
    _, b64_result = data["result_image"].split(",", 1)
    output_img = Image.open(io.BytesIO(base64.b64decode(b64_result))).convert("RGB")

    width, height = output_img.size
    rx, ry, rw, rh = KTP_COORDINATES['nik']
    center_x = int((rx + rw / 2) * width)
    center_y = int((ry + rh / 2) * height)

    pixel_rgb = output_img.getpixel((center_x, center_y))
    assert all(channel <= 5 for channel in pixel_rgb), f"Area NIK tidak tertutup hitam: {pixel_rgb}"


def test_hard_pixelation_destroys_high_frequency_text(client):
    """Memastikan mode pixelate menghancurkan detail kontras teks NIK dengan pikselasi kasar."""
    payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": ["nik"],
        "watermark": "",
        "mode": "pixelate"
    }

    response = client.post("/proses-ktp", json=payload)
    assert response.status_code == 200

    data = response.get_json()
    _, b64_result = data["result_image"].split(",", 1)
    output_img = Image.open(io.BytesIO(base64.b64decode(b64_result))).convert("RGB")

    width, height = output_img.size
    rx, ry, rw, rh = KTP_COORDINATES['nik']
    nik_crop = output_img.crop((
        int(rx * width) + 5,
        int(ry * height) + 5,
        int((rx + rw) * width) - 5,
        int((ry + rh) * height) - 5
    ))

    # Pastikan tidak ada lagi piksel hitam pekat (< 30) bekas teks tajam di area NIK
    dark_pixels = [p for p in nik_crop.getdata() if p[0] < 30 and p[1] < 30 and p[2] < 30]
    assert len(dark_pixels) == 0, "Detail teks kontras tinggi masih tersisa setelah pikselasi."


def test_sha256_integrity_hash_matches_output_bytes(client):
    """Memastikan sidik jari kriptografis SHA-256 cocok 100% dengan biner JPEG yang diterima."""
    payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": ["nik", "alamat"],
        "watermark": "Audit Integritas SHA-256",
        "mode": "black"
    }

    response = client.post("/proses-ktp", json=payload)
    assert response.status_code == 200

    data = response.get_json()
    assert "sha256" in data and len(data["sha256"]) == 64

    _, b64_result = data["result_image"].split(",", 1)
    output_bytes = base64.b64decode(b64_result)
    computed_hash = hashlib.sha256(output_bytes).hexdigest()

    assert data["sha256"] == computed_hash, "Hash SHA-256 tidak cocok dengan biner file hasil."


def test_forensic_tiled_watermark_alters_multiple_quadrants(client):
    """Memastikan pola watermark diagonal tersebar merata di berbagai area kartu."""
    base_payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": [],
        "watermark": "",
        "mode": "black"
    }
    wm_payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": [],
        "watermark": "DOKUMEN RAHASIA VERIFIKASI",
        "mode": "black"
    }

    res_plain = client.post("/proses-ktp", json=base_payload).get_json()
    res_wm = client.post("/proses-ktp", json=wm_payload).get_json()

    img_plain = Image.open(io.BytesIO(base64.b64decode(res_plain["result_image"].split(",", 1)[1]))).convert("RGB")
    img_wm = Image.open(io.BytesIO(base64.b64decode(res_wm["result_image"].split(",", 1)[1]))).convert("RGB")

    # Hitung total piksel yang berubah nilai RGB-nya akibat lapisan watermark berulang
    changed_pixels = sum(
        1 for p1, p2 in zip(img_plain.getdata(), img_wm.getdata())
        if abs(p1[0] - p2[0]) > 2 or abs(p1[1] - p2[1]) > 2 or abs(p1[2] - p2[2]) > 2
    )
    total_pixels = img_plain.width * img_plain.height
    assert changed_pixels > (total_pixels * 0.03), "Pola watermark berulang tidak mencakup area kartu secara memadai."


def test_security_and_no_cache_headers(client):
    """Memastikan HTTP security headers, CSP, Permissions-Policy, dan no-cache aktif."""
    payload = {
        "image": create_dummy_ktp_with_exif(),
        "fields": ["nik", "ttd"],
        "watermark": "Test Header",
        "mode": "black"
    }

    response = client.post("/proses-ktp", json=payload)
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Referrer-Policy") == "no-referrer"
    assert "camera=(self)" in response.headers.get("Permissions-Policy", "")
    assert "frame-ancestors 'none'" in response.headers.get("Content-Security-Policy", "")
    assert "no-store" in response.headers.get("Cache-Control", "")


def test_invalid_payload_and_out_of_bounds_dimensions(client):
    """Memastikan payload rusak dan dimensi terlalu kecil ditolak HTTP 400 tanpa stack trace."""
    res_bad_b64 = client.post("/proses-ktp", json={"image": "data:image/jpeg;base64,bukan_base64_valid!!!"})
    assert res_bad_b64.status_code == 400
    assert "Traceback" not in res_bad_b64.get_json()["message"]

    # Gambar terlalu kecil (50x50 piksel)
    tiny_img = Image.new("RGB", (50, 50), color=(255, 255, 255))
    buf = io.BytesIO()
    tiny_img.save(buf, format="JPEG")
    tiny_b64 = f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('utf-8')}"

    res_tiny = client.post("/proses-ktp", json={"image": tiny_b64})
    assert res_tiny.status_code == 400
    assert res_tiny.get_json()["status"] == "error"