# JagaKTP

## What is JagaKTP?
**JagaKTP** is a web platform that allows user to securely redact or censor sensitive fields and apply purpose of photo watermarks on their Indonesian National ID Card (e-KTP) . This is done to ensure a secure personal data when using KTP for various thing such as Applying for work, Bank Verification, and Transaction that requires ID Card.

The idea was born out of growing concern over recurring personal data breaches in Indonesia, especially the incidents involving organization that claim to protect and ensure the confidentiality of our personal data. As users, we should have our own preventive layer to protect our personal data. 

## Workflow Sistem

Demi menjaga keamanan data pengguna **JagaKTP** bekerja dengan **Zero-Persistence, In-Memory Architecture**. JagaKTP tidak menyimpan hasil upload foto user di disk atau cloud bucket melainkan di memori volatil server (RAM) dan langsung menghapus data secara permanen setelah 
proses selesai dan user menekan download. 

```mermaid
flowchart LR
    subgraph Client ["Client-Side (HTML5 Canvas)"]
        A[Upload / Camera Capture] --> B[1.586:1 ISO Calibration<br/>Pan, Zoom, Rotate & Presets]
    end

    subgraph Server ["Stateless RAM Pipeline (Flask + Pillow)"]
        C[HTTPS POST /proses-ktp<br/>Max 12 MB Payload] --> D[Binary EXIF & GPS Strip<br/>exif_transpose + Pixel Copy]
        D --> E[Destructive Redaction<br/>Solid Black / CSPRNG Pixelation]
        E --> F[Forensic Tiled Watermark<br/>-22° Staggered Grid]
        F --> G[SHA-256 Hashing &<br/>Explicit RAM Purge]
    end

    B -->|Base64 Payload| C
    G -->|No-Store JSON + .JPG| H[Clean Download &<br/>SHA-256 Audit ID]
```

*Keterangan singkat:*
1. User mengupload/mengambil foto
3. Kemudian user memposisikannya sesuai dengan garis petunjuk yang disediakan.
3. Data foto tersebut (payload) dikirim dengan HTTPS POST untuk menghindari catatan di riwayat browser/log server. Ukuran file dibatasi untuk mencegah serangan DoS
4. Metadata sensitif dihapus dengan Image.new("RGB") (membuat kanvas kosong yang tidak memiliki slot metadata) dan fungsi clean_img.paste(oriented) yang hanya menyalin RGB tanpa menyalin metadata.
5. Bagian sensitif seperti NIK di sensor dengan warna hitam solid atau downscaled pixelation kemudian ditambahkan dengan noise dari algoritma CSPRNG yang aman secara kriptografi. 
notes: Penggunaan RNG yang tidak aman seperti modul random pythondihindari karena bersifat deterministik dan berisiko untuk ditebak. Pengunaan gaussian blur juga dihindari karena masih mungkin untuk direverse dengan deconvolution.

6. Watermark yang menjelaskan keperluan foto KTP dipasang secara diagonal di seluruh permukaan foto untuk menghindari cropping atau overlay watermark. 

7. Verifikasi terakhir dengan SHA256 yang bisa disimpan oleh user. Sehingga jika dikemudian hari foto tersebut diedit atau disalahgunakan maka nilai hash dapat menjadi bukti

## Panduan Instalasi di Lokal

1. **Clone repository ini:**
   ```bash
   git clone git@github.com:billgerald38-svg/Sensor-KTP-dengan-Vercell.git
   cd JagaKTP
   ```

2. Buat dan aktifkan virtual environment (opsional)
    #### Linux / macOS
    ```python3 -m venv venv```
    ```source venv/bin/activate```

    #### Windows
    ```python -m venv venv```
    ```venv\Scripts\activate```

3. Install dependensi
    ```pip install -r requirements.txt```

4. Jalankan dengan Flask
    ```python api/index.py```

## Uji Keamanan
Kami menyediakan verifikasi keamanan melalui file test_security.py. Kode tersebut memverifikasi beberapa hal berikut:
- Penghapusan Metadata EXIF & GPSc
- Memverifikasi nilai piksel area sensor bernilai mutlak (0, 0, 0)
- Memastikan kontras teks asli hancur dan tidak dapat direkonstruksi.
- Memastikan nilai hash SHA-256 yang dikirim API cocok 100% dengan biner berkas unduhan. Silakan jalankan dengan
- Memverifikasi distribusi watermark diagonal merata di seluruh permukaan kartu.
- Memastikan payload korup atau tidak valid ditolak tanpa kebocoran stack trace

Jalankan Verifikasi keamanan dengan
```python -m pytest -v```