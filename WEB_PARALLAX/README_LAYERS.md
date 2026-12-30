# Sa'ad bin Abi Waqqash: anime live wallpaper 2.5D (Three.js)

Satu lukisan utuh per suasana di `scenes/` (2688×1536), dihidupkan oleh shader di `main.js`.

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
| `?text=0` | Sembunyikan nama, kisah, dan jam |
| `?time=21.5` | Lihat tampilan jam tertentu (0-24) |
| `?hijri=14` | Lihat bentuk bulan pada tanggal Hijriah tertentu |
| `?scene=night` | Kunci suasana: `day`, `dusk`, atau `night` |

## Interaksi

- **Klik penunggang:** busur mengumpulkan cahaya, lalu panah melesat.
- **Klik tempat lain:** ombak bergelora.
- **Klik nama:** membuka atau menutup kisah singkat.
- **Tombol T:** siang, senja, malam, lalu kembali ke jam asli.

## Waktu dan bulan

Cahaya mengikuti jam komputer. Waktu terbit dan terbenam adalah angka tetap di `CFG` (`sunrise: 5.75`, `sunset: 18`), sesuaikan dengan kotamu.

Fase bulan dihitung dari tanggal Hijriah kalender Umm al-Qura, dan tanggal berganti saat matahari terbenam. Kalau berbeda dengan penetapan setempat, ubah `hijriOffset` menjadi `-1` atau `1`. Posisi bulan di langit bersifat artistik: bulan selalu terlihat sepanjang malam.

Durasi loop dan batas pixel ratio (1.5) diatur di `CFG`. Hujan, bara, warna efek, dan bloom tiap suasana diatur di `SCENES`. Keduanya di bagian atas `main.js`.

## File adegan (`scenes/`)

| File | Isi |
|---|---|
| `night.jpg`, `day.jpg`, `dusk.jpg` | Lukisan tiap suasana. Komposisinya identik |
| `water_flow.png` | **R, G** arah aliran air, **B** area air. Dipakai semua suasana |
| `water_mask.png` | **R** jubah dan ekor yang berkibar, **G** penunggang, **B** langit terbuka (tempat bulan) |

Air bergerak mengikuti goresan kuasnya sendiri. Bulan, hujan, kilat, cipratan, bara, dan serpihan dibuat shader. Semua gerakan latar berulang tepat setiap 20 detik; kilat acak dan efek klik tidak ikut loop.

## Membuat ulang adegan

Bahan: `ANIME_SOURCE/wave.png` (ombak, dilukis Animagine XL 4.0), `splash.png` (cipratan kaki kuda, inpainting), `wave_geo.npz` (arah aliran), `far.png` (kota), dan `assets/pose_aim.png` + `arrow.png` (tokoh). Dari folder utama repo:

```bash
mkdir -p /tmp/adegan
# perbesar ANIME_SOURCE/wave.png 4x dengan Real-ESRGAN (realesrgan-x4plus-anime) -> /tmp/adegan/wave_x4.png
uv run WEB_PARALLAX/tools/scene_compose.py . /tmp/adegan /tmp/adegan/wave_x4.png /tmp/adegan/comp
uv run WEB_PARALLAX/tools/scene_moods.py . /tmp/adegan ANIME_SOURCE/splash.png
uv run WEB_PARALLAX/tools/scene_maps.py /tmp/adegan/f_night.png /tmp/adegan/geo_comp.npz water
```

`scene_compose.py` juga menulis `band.png` dan `band_mask.png`, bahan inpainting kalau cipratannya mau dilukis ulang. Layer lama di `assets/` dibuat oleh `tools/anime_layers.py`; sekarang hanya dipakai sebagai bahan, tidak dimuat halaman.

## Sumber pihak ketiga

- Three.js r170 (MIT)
- Font Rakkas, Reggae One, dan Zen Antique (SIL Open Font License 1.1)

Tahun lahir dan wafat adalah perkiraan. Sumber berbeda-beda soal tahun wafat, antara 54 dan 58 H.
