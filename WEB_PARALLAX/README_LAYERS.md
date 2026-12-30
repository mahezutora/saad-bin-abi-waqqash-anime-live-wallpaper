# Sa'ad bin Abi Waqqash: live wallpaper 2.5D (Three.js)

Sumber: `REFFERENSI/Gemini_Generated_Image.jpeg` (2688×1512, paling tajam di antara 5 gambar landscape).
Semua file di `assets/` berukuran sama, **2688×1512**, dan posisinya sejajar. Jangan di-crop atau digeser.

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

- **Klik penunggang:** mengangkat busur di atas kuda yang berdiri. Klik berikutnya: membidik lalu melepas panah (klik lagi untuk menembak lebih cepat). Setelah itu kembali ke pose diam.
- **Klik tempat lain:** hembusan angin.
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
| `mask_cape.png` | Bobot gerak | **R** jubah + selendang, **G** ekor, **B** kepala kuda |

## Merapikan manual di Krita / GIMP (opsional)

Semua layer sudah bisa dipakai. Bagian ini hanya perlu disentuh kalau `camX` / `camY` dinaikkan:

1. `far_kufa.png`, x 480–1230, y 730–1060: rumah hasil inpainting di belakang kuda agak buram. Clone dari kota di sebelah kanan.
2. `fg_rocks.png`, x 530–1230, y 1230–1420: tekstur tanah di belakang kaki kuda agak kemerahan. Clone dari tanah di sekitarnya.
3. `hero_rider.png`, x 380–560, y 950–1170: ujung rambut ekor. Rapikan alpha dengan kuas lembut 1–2 px.
4. `mask_cape.png`: cat kanal R lebih terang untuk kibaran lebih kuat. Biarkan hitam di bahu supaya jubah tidak terlepas.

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

Hanya perlu kalau gambar sumber diganti. Koordinat di `tools/prepare_layers.py` khusus untuk gambar ini. Model AI (sekitar 500 MB) diunduh saat pertama dipakai, dan pemrosesan berjalan lokal.

```powershell
foreach ($s in 'matte_full','matte_crop','depth','masks','lama','web','matte_aim','matte_raise','poses') { uv run tools/prepare_layers.py $s }
```

## Sumber pihak ketiga

- Three.js r170 (MIT)
- Font Reem Kufi, Cinzel, dan Cormorant Garamond (SIL Open Font License 1.1)

Tahun lahir dan wafat adalah perkiraan. Sumber berbeda-beda soal tahun wafat, antara 54 dan 58 H.
