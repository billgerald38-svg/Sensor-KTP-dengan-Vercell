import os
import io
import gc
import math
import base64
import hashlib
from flask import Flask, render_template, request, jsonify
from PIL import Image, ImageDraw, ImageFont, ImageOps
import secrets #secrets lebih aman dari random karena bukan PS rng

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'))

# Batas maksimal payload HTTP 12 MB untuk mencegah memori habis (DoS)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024

# Pemetaan koordinat relatif standar e-KTP Indonesia (rasio 1.586:1)
# Format: (rx, ry, rw, rh) dalam proporsi 0.0 - 1.0
KTP_COORDINATES = {
    'nik':    (0.230, 0.140, 0.470, 0.080),
    'nama':   (0.220, 0.235, 0.470, 0.042),
    'ttl':    (0.220, 0.282, 0.470, 0.042),
    'alamat': (0.260, 0.380, 0.430, 0.165),
    'foto':   (0.730, 0.195, 0.220, 0.410),
    'ttd':    (0.700, 0.650, 0.270, 0.280),
}


def load_clean_font(size: int) -> ImageFont.FreeTypeFont:
    #"""Memuat font sans-serif yang tersedia di sistem Linux (Vercel) maupun Windows/macOS lokal."""
    font_candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "C:\\Windows\\Fonts\\arialbd.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in font_candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def apply_destructive_pixelation(region: Image.Image, block_size: int = 14) -> Image.Image:
    #"""Mengganti blur lemah dengan pikselasi blok kasar yang tidak dapat direkonstruksi."""
    w, h = region.size
    small_w = max(1, w // block_size)
    small_h = max(1, h // block_size)
    small = region.resize((small_w, small_h), resample=Image.Resampling.BILINEAR)
    return small.resize((w, h), resample=Image.Resampling.NEAREST)


def apply_forensic_tiled_watermark(base_image: Image.Image, text: str) -> Image.Image:
    """
    Menerapkan pola watermark diagonal berulang (staggered tiled grid) di seluruh permukaan kartu
    untuk mencegah penghapusan melalui cropping atau content-aware fill.
    """
    clean_text = text.strip()[:120]
    if not clean_text:
        return base_image

    width, height = base_image.size
    diagonal = int(math.hypot(width, height))

    # Buat lapisan transparan ekstra lebar agar seluruh sudut kartu tertutup penuh setelah rotasi
    tile_layer = Image.new("RGBA", (diagonal * 2, diagonal * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile_layer)

    font_size = max(15, int(width * 0.021))
    font = load_clean_font(font_size)

    bbox = draw.textbbox((0, 0), clean_text, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])

    step_x = text_w + int(width * 0.14)
    step_y = text_h + int(height * 0.16)

    # Render pola jaring bergeser (staggered) dengan kontras ganda (bayangan gelap + teks putih tipis)
    for row_idx, y in enumerate(range(0, diagonal * 2, step_y)):
        offset_x = (step_x // 2) if (row_idx % 2 == 1) else 0
        for x in range(-step_x, diagonal * 2 + step_x, step_x):
            pos_x = x + offset_x
            # Bayangan gelap tipis agar terbaca di latar kartu KTP yang terang
            draw.text((pos_x + 1, y + 1), clean_text, font=font, fill=(10, 15, 25, 42))
            # Teks utama semi-transparan
            draw.text((pos_x, y), clean_text, font=font, fill=(255, 255, 255, 52))

    # Putar lapisan watermark sebesar -22 derajat
    rotated_layer = tile_layer.rotate(22, resample=Image.Resampling.BICUBIC, expand=False)

    # Potong bagian tengah lapisan sesuai ukuran tepat kartu e-KTP
    crop_left = (rotated_layer.width - width) // 2
    crop_top = (rotated_layer.height - height) // 2
    cropped_watermark = rotated_layer.crop((crop_left, crop_top, crop_left + width, crop_top + height))

    composed = Image.alpha_composite(base_image.convert("RGBA"), cropped_watermark)
    return composed.convert("RGB")


@app.after_request
def add_security_headers(response):
    """Menambahkan header keamanan HTTP ketat, CSP, dan kebijakan no-cache."""
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Permissions-Policy'] = 'camera=(self), microphone=(), geolocation=()'
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: blob:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self';"
    )
    return response


@app.route('/')
def index():
    return render_template('index.html')


def apply_hard_pixelation(region: Image.Image, block_size: int = 18) -> Image.Image:
    """
    Mengubah area sensitif menjadi blok piksel kasar beresolusi sangat rendah
    disertai pengacakan nilai RGB (noise) berbasis CSPRNG (secrets) agar mustahil
    direkonstruksi secara forensik.
    """
    w, h = region.size
    small_w = max(1, w // block_size)
    small_h = max(1, h // block_size)

    small = region.resize((small_w, small_h), resample=Image.Resampling.BILINEAR)

    pixels = small.load()
    for y in range(small_h):
        for x in range(small_w):
            r, g, b = pixels[x, y]
            jitter = secrets.randbelow(51) - 25
            pixels[x, y] = (
                max(0, min(255, r + jitter)),
                max(0, min(255, g + jitter)),
                max(0, min(255, b + jitter))
            )

    return small.resize((w, h), resample=Image.Resampling.NEAREST)


@app.route('/proses-ktp', methods=['POST'])
def proses_ktp():
    try:
        data = request.get_json(silent=True)
        if not data or 'image' not in data:
            return jsonify({'status': 'error', 'message': 'Data gambar tidak ditemukan.'}), 400

        raw_image_data = data['image']
        if not isinstance(raw_image_data, str) or ',' not in raw_image_data:
            return jsonify({'status': 'error', 'message': 'Format payload gambar tidak valid.'}), 400

        _, encoded = raw_image_data.split(',', 1)
        image_bytes = base64.b64decode(encoded)

        with Image.open(io.BytesIO(image_bytes)) as opened_img:
            # Terapkan orientasi EXIF jika ada, lalu salin data piksel murni (membuang seluruh metadata EXIF/GPS)
            oriented = ImageOps.exif_transpose(opened_img).convert("RGB")
            clean_img = Image.new("RGB", oriented.size)
            clean_img.paste(oriented)

        width, height = clean_img.size
        if width < 200 or height < 120 or width > 4000 or height > 4000:
            return jsonify({'status': 'error', 'message': 'Dimensi gambar berada di luar batas wajar.'}), 400

        fields = data.get('fields', [])
        if not isinstance(fields, list):
            fields = []

        mode = data.get('mode', 'black')
        watermark_text = str(data.get('watermark', ''))

        draw = ImageDraw.Draw(clean_img)

        # Terapkan sensor pada setiap bidang yang dipilih
        for field in fields:
            if field in KTP_COORDINATES:
                rx, ry, rw, rh = KTP_COORDINATES[field]
                x1 = int(rx * width)
                y1 = int(ry * height)
                x2 = int((rx + rw) * width)
                y2 = int((ry + rh) * height)

                if mode in ('blur', 'pixelate'):
                    cropped_area = clean_img.crop((x1, y1, x2, y2))
                    pixelated_area = apply_hard_pixelation(cropped_area, block_size=18)
                    clean_img.paste(pixelated_area, (x1, y1))
                else:
                    draw.rectangle([x1, y1, x2, y2], fill=(0, 0, 0))

        # Terapkan Forensic Tiled Watermark
        if watermark_text.strip():
            clean_img = apply_forensic_tiled_watermark(clean_img, watermark_text)

        # Ekspor ke JPEG bersih di memori tanpa menyertakan blok EXIF apa pun
        output_buffer = io.BytesIO()
        clean_img.save(output_buffer, format="JPEG", quality=90, optimize=True)
        final_bytes = output_buffer.getvalue()

        # Hitung hash integritas SHA-256
        sha256_hash = hashlib.sha256(final_bytes).hexdigest()
        result_b64 = base64.b64encode(final_bytes).decode('utf-8')

        # Bebaskan memori sementara secara eksplisit
        del image_bytes, clean_img, output_buffer
        gc.collect()

        return jsonify({
            'status': 'success',
            'result_image': f'data:image/jpeg;base64,{result_b64}',
            'sha256': sha256_hash
        })

    except Exception:
        return jsonify({
            'status': 'error',
            'message': 'Gagal memproses gambar. Pastikan file berupa gambar yang valid.'
        }), 400


if __name__ == '__main__':
    app.run(debug=False, host='127.0.0.1', port=5000)