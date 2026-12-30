# Sa'ad bin Abi Waqqash: anime live wallpaper 2.5D (Three.js)

Sumber: lukisan di `../ANIME_SOURCE/`, dilukis ulang dari `REFFERENSI/Gemini_Generated_Image.jpeg`.
Semua file di `assets/` berukuran sama, **2688×1512** (kecuali `fx_*.png`, 1024×1024), dan posisinya sejajar. Jangan di-crop atau digeser.

## Menjalankan

File harus dibuka lewat local server, bukan klik dua kali `index.html`. Setelah server jalan, internet tidak diperlukan (Three.js r170 ada di `vendor/`).

**Windows (PowerShell, dari folder ini)**

```powershell
uv run --no-project python -m http.server 8080 --bind 127.0.0.1
```

**CachyOS / Linux**

```bash
python -m http.server 8080 --bind 127.0.0.1
```

Buka <http://127.0.0.1:8080>. Hentikan dengan `Ctrl+C`.

| Opsi URL | Fungsi |
|---|---|
| `?fps=30` | Batasi frame rate (hemat baterai) |
| `?mouse=0` | Abaikan mouse, hanya gerak idle |
| `?record=1` | Rekam satu loop penuh (24 detik) lalu unduh `loop.webm` |

| `?text=0` | Sembunyikan nama, kisah, dan jam |
| `?time=21.5` | Lihat tampilan jam tertentu (0-24) |
| `?hijri=14` | Lihat bentuk bulan pada tanggal Hijriah tertentu |

## Interaksi

- **Klik penunggang:** mengangkat busur di atas kuda yang berdiri, dengan sabetan dan aura api. Klik berikutnya: membidik dengan aura air lalu melepas panah (klik lagi untuk menembak lebih cepat). Setelah itu kembali ke pose diam.
- **Klik tempat lain:** hembusan angin.
- **Klik nama:** membuka atau menutup kisah singkat.
- **Tombol T:** pratinjau siang, malam, fajar, senja, lalu kembali ke jam asli.

## Waktu dan bulan

Cahaya mengikuti jam komputer. Waktu terbit dan terbenam adalah angka tetap di `CFG` (`sunrise: 5.75`, `sunset: 18`), sesuaikan dengan kotamu.

Fase bulan dihitung dari tanggal Hijriah kalender Umm al-Qura, dan tanggal berganti saat matahari terbenam. Kalau berbeda dengan penetapan setempat, ubah `hijriOffset` menjadi `-1` atau `1`. Posisi bulan di langit bersifat artistik: bulan selalu terlihat sepanjang malam.

Kekuatan parallax, durasi loop, jumlah debu, dan batas pixel ratio (1.5) diatur di `CFG`, bagian atas `main.js`.

## Layer (belakang ke depan)

| File | Isi | Catatan |
|---|---|---|
| `sky.png` | Langit | Tanpa alpha. Area di bawah garis bukit diisi warna langit |
| `far_kufa.png` | Kota, lembah, bukit jauh | Area di belakang subjek dan bukit depan hasil inpainting |
| `fg_rocks.png` | Bukit batu dan semak | Digambar sebelum penunggang supaya kuku kuda tetap di atas tanah |
| `hero_rider.png` | Penunggang dan kuda | Termasuk rambut ekor dan tali busur |
| `depth_hero.png`, `depth_fg.png` | Kedalaman | Putih = dekat (6 m), hitam = jauh (14 m) |
| `pose_raise.png`, `pose_aim.png` | Pose angkat busur dan membidik | Muncul saat diklik |
| `mask_raise.png`, `mask_aim.png` | Bobot gerak pose | **R** jubah, **G** ekor, **B** kepala kuda |
| `arrow.png` | Anak panah | Terpisah supaya bisa melesat |
| `city_lights.png` | Lampu kota malam hari | **R** cahaya sekitar, **G** fase kedip, **B** inti lampu |
| `fx_fire.png`, `fx_water.png` | Sabetan api dan air | Hitam menjadi transparan |
| `mask_cape.png` | Bobot gerak | **R** jubah + selendang, **G** ekor, **B** kepala kuda |

Bulan, aura, jejak panah, garis kecepatan, dan cahaya tepi tokoh dibuat oleh shader di `main.js`. Permukaan bulan dilukis sekali ke tekstur saat halaman dibuka.

Aturan ekspor: PNG 8-bit sRGB, 2688×1512, non-premultiplied. Di GIMP aktifkan *Save color values from transparent pixels*.

## Fallback MP4 loop

Semua gerakan berulang tepat setiap 24 detik, jadi videonya menyambung.

1. Buka `http://127.0.0.1:8080/?record=1` dengan jendela layar penuh (F11), tanpa teks dan memakai cahaya jam saat itu (tambahkan `&time=17` untuk senja), dan biarkan tab tetap aktif 24 detik.
2. Konversi `loop.webm`:

```bash
ffmpeg -i loop.webm -t 24 -vf "fps=60,scale=1920:1080:flags=lanczos" -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -movflags +faststart -an loop.mp4
```

Pasang ffmpeg di Windows dengan `winget install Gyan.FFmpeg`, di CachyOS dengan `sudo pacman -S ffmpeg`.

## Membuat ulang layer

Hanya perlu kalau lukisan di `ANIME_SOURCE/` diganti. Dari folder utama repo:

```bash
uv run WEB_PARALLAX/tools/anime_layers.py ANIME_SOURCE retouch   # membersihkan latar -> far_clean.png, ground_clean.png
# perbesar keduanya 4x dengan Real-ESRGAN (model realesrgan-x4plus-anime), kecilkan ke 2688x1512,
# lalu simpan sebagai ANIME_SOURCE/far.png dan ANIME_SOURCE/ground.png
uv run WEB_PARALLAX/tools/anime_layers.py ANIME_SOURCE heroes
uv run WEB_PARALLAX/tools/anime_layers.py ANIME_SOURCE scenery
```

Garis gunung (`RIDGE`), tepi bukit (`HILL`), ekor (`TAIL`), dan panah di `anime_layers.py` khusus untuk lukisan ini. Mask gerak dan depth map berasal dari gambar asli (`tools/prepare_layers.py`).

## Sumber pihak ketiga

- Three.js r170 (MIT)
- Font Rakkas, Reggae One, dan Zen Antique (SIL Open Font License 1.1)

Tahun lahir dan wafat adalah perkiraan. Sumber berbeda-beda soal tahun wafat, antara 54 dan 58 H.
