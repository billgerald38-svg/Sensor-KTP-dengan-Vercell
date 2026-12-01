from flask import Flask, render_template, request, jsonify
from PIL import Image, ImageDraw, ImageFont, ImageFilter
import base64
import io
import os

# Locate the templates folder reliably on Vercel
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATE_DIR = os.path.join(BASE_DIR, 'templates')

app = Flask(__name__, template_folder=TEMPLATE_DIR)

# Batasi ukuran payload maksimal 12 MB & batas piksel Pillow (anti decompression bomb)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 25_000_000  # Maksimal ~25 Megapiksel

ALLOWED_FIELDS = {'nik', 'nama', 'ttl', 'alamat', 'foto', 'ttd'}
ALLOWED_MODES = {'black', 'blur'}

KTP_COORDINATES = {
    'nik':    (0.23, 0.140, 0.47, 0.080),
    'nama':   (0.22, 0.235, 0.47, 0.042),
    'ttl':    (0.22, 0.282, 0.47, 0.042),
    'alamat': (0.26, 0.380, 0.43, 0.165),
    'foto':   (0.73, 0.195, 0.22, 0.410),
    'ttd':    (0.70, 0.650, 0.27, 0.280)
}

def get_safe_font(size=22):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()

# Security & No-Cache Headers untuk mencegah penyimpanan gambar KTP di cache browser/proxy
@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Permissions-Policy'] = 'camera=(self), microphone=(), geolocation=()'
    if request.path == '/proses-ktp':
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
    return response

@app.route('/')
def home():
    return render_template('index.html')

@app.errorhandler(413)
def request_entity_too_large(error):
    return jsonify({'status': 'error', 'message': 'Ukuran gambar melebihi batas maksimal 12 MB.'}), 413

@app.route('/proses-ktp', methods=['POST'])
def proses_ktp():
    try:
        # 1. Validasi & Sanitasi Input
        data = request.get_json(silent=True)
        if not data or 'image' not in data:
            return jsonify({'status': 'error', 'message': 'Payload gambar tidak ditemukan.'}), 400

        image_data = data.get('image', '')
        if not isinstance(image_data, str) or ',' not in image_data:
            return jsonify({'status': 'error', 'message': 'Format gambar tidak valid.'}), 400

        raw_fields = data.get('fields', [])
        if not isinstance(raw_fields, list):
            raw_fields = []
        selected_fields = [f for f in raw_fields if f in ALLOWED_FIELDS]

        censor_mode = data.get('mode', 'black')
        if censor_mode not in ALLOWED_MODES:
            censor_mode = 'black'

        watermark_text = str(data.get('watermark', '')).strip()[:120]

        # 2. Decode Base64 & Validasi Integritas File Gambar
        _, encoded = image_data.split(",", 1)
        img_bytes = base64.b64decode(encoded)

        # Verifikasi bahwa bytes benar-benar gambar valid sebelum diproses
        verify_img = Image.open(io.BytesIO(img_bytes))
        verify_img.verify()

        # Buka ulang dan salin piksel murni ke kanvas baru (membuang seluruh EXIF/GPS/ICC metadata)
        source_img = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
        img = Image.new("RGBA", source_img.size)
        img.paste(source_img)
        width, height = img.size

        draw = ImageDraw.Draw(img)

        # 3. Apply Censoring
        for field in selected_fields:
            rx, ry, rw, rh = KTP_COORDINATES[field]
            x1 = int(rx * width)
            y1 = int(ry * height)
            x2 = int((rx + rw) * width)
            y2 = int((ry + rh) * height)

            if censor_mode == 'blur':
                cropped_area = img.crop((x1, y1, x2, y2))
                blurred_area = cropped_area.filter(ImageFilter.GaussianBlur(radius=15))
                img.paste(blurred_area, (x1, y1))
            else:
                draw.rectangle([x1, y1, x2, y2], fill=(0, 0, 0, 255))

        # 4. Apply Subtle Watermark
        if watermark_text:
            txt_layer = Image.new("RGBA", img.size, (255, 255, 255, 0))
            txt_draw = ImageDraw.Draw(txt_layer)

            words = watermark_text.split(' ')
            lines = []
            current_line = ''
            for word in words:
                if len(current_line + word) > 42:
                    lines.append(current_line.strip())
                    current_line = word + ' '
                else:
                    current_line += word + ' '
            if current_line:
                lines.append(current_line.strip())

            font_size = max(14, int(width * 0.022))
            font = get_safe_font(size=font_size)

            y_offsets = [int(height * 0.12), int(height * 0.78)]
            for start_y in y_offsets:
                for idx, line in enumerate(lines):
                    y_pos = start_y + (idx * (font_size + 4))
                    txt_draw.text(
                        (int(width * 0.18), y_pos),
                        line,
                        font=font,
                        fill=(255, 255, 255, 85),
                        stroke_width=1,
                        stroke_fill=(0, 0, 0, 75)
                    )

            rotated_txt = txt_layer.rotate(10, resample=Image.BICUBIC, expand=False)
            img = Image.alpha_composite(img, rotated_txt)

        # 5. Export JPEG Bersih Tanpa EXIF Metadata
        final_img = img.convert("RGB")
        buffered = io.BytesIO()
        final_img.save(buffered, format="JPEG", quality=92, optimize=True)
        result_base64 = base64.b64encode(buffered.getvalue()).decode('utf-8')

        return jsonify({
            'status': 'success',
            'result_image': f"data:image/jpeg;base64,{result_base64}"
        })
    except Exception:
        # Hindari membocorkan stack trace internal Python ke response API
        return jsonify({'status': 'error', 'message': 'Gagal memproses gambar. Pastikan format gambar valid.'}), 400

if __name__ == '__main__':
    app.run(debug=False, port=5000)