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
