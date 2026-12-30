# Catatan serah terima: versi anime (BELUM SELESAI)

Status per 30 Desember 2026. Bicaralah dengan user dalam bahasa Indonesia santai.

## Tujuan

Live wallpaper Three.js bergaya anime (acuan user: Zoro, Kimetsu no Yaiba) tentang Sa'ad bin Abi Waqqash. Ini turunan dari versi realistis yang sudah selesai: https://github.com/mahezutora/saad-bin-abi-waqqash-live-wallpaper. Jangan ubah repo itu untuk pekerjaan ini.

Permintaan user:
- Teks terlalu memakan layar dan font kurang pas, jadi buat lebih kecil dan bergaya anime.
- Bulan dan tokoh harus terasa lebih 3D.
- Tetap ada: klik orang = ganti pose keren, siang/malam mengikuti jam, bentuk bulan mengikuti tanggal Hijriah, nama + tahun hidup + sejarah singkat.
- Jangan buat mesh 3D di Blender. `BUILD/` hanya arsip percobaan lama.

## Yang sudah ada

| Bagian | Lokasi | Keadaan |
|---|---|---|
| Lukisan anime terpilih | `ANIME_SOURCE/` | Jadi, belum dipotong menjadi layer |
| Bulan berkawah, aura, sabetan api/air, jejak panah, garis kecepatan, kilatan | `WEB_PARALLAX/main.js` | Ditulis, **belum pernah dijalankan** |
| Teks ringkas, font Rakkas / Reggae One / Zen Antique | `WEB_PARALLAX/index.html` | Ditulis, **belum pernah dilihat** |
| Pemotong layer | `WEB_PARALLAX/tools/anime_layers.py` | Ditulis, **belum pernah dijalankan** |
| Pelukis dan penajam (GPU) | `WEB_PARALLAX/tools/anime_paint.py`, `anime_refine.py` | Pelukis sudah terbukti di Windows. Path-nya baru diubah jadi portabel dan belum dites ulang. Penajam belum pernah selesai |

`WEB_PARALLAX/assets/` **masih gambar realistis**, kecuali `fx_fire.png` dan `fx_water.png`.

Isi `ANIME_SOURCE/`:
- `idle.png`, `raise.png`, `aim.png` (1024x1176, latar abu terang). `aim_alt.png` = cadangan, warna sedikit berbeda.
- `far_lowres.png` (kota), `ground_lowres.png` (bukit depan), 1344x768.
- `fire.png`, `water.png`: efek di latar hitam, 1024x1024.

## Langkah berikutnya

### 1. Naikkan resolusi latar jadi 2688x1512, lalu tajamkan wajah

Hasilnya disimpan sebagai `ANIME_SOURCE/far.png`, `ground.png`, dan opsional `idle_face.npz`, `raise_face.npz`, `aim_face.npz`.

**Tanpa GPU:** cukup perbesar `far_lowres.png` dan `ground_lowres.png` ke 2688x1512 (Lanczos atau upscaler anime). Lewati wajah.

**Dengan GPU NVIDIA (6 GB cukup):** butuh unduhan sekitar 13 GB, sengaja tidak ada di repo.
1. Set env `ANIME_WORK` ke folder kosong di disk yang lega.
2. `uv run WEB_PARALLAX/tools/anime_download.py` (Animagine XL 4.0, ControlNet Union promax, SDXL VAE fp16).
3. Buat venv Python 3.12: `torch==2.8.0 torchvision==0.23.0` dari index `https://download.pytorch.org/whl/cu128`, lalu `diffusers==0.35.* "transformers<5" accelerate safetensors opencv-python-headless pillow`.
4. Salin ke `$ANIME_WORK/work/` dengan nama: `idle.png` -> `idle_70_60_1.png`, `raise.png` -> `raise_70_60_1.png`, `aim.png` -> `aim_72_55_4.png`, `far_lowres.png` -> `far_70_60_5.png`, `ground_lowres.png` -> `bg_70_60_5.png`.
5. `python anime_paint.py embed`, lalu `python anime_refine.py face far=far_70_60_5.png bg=bg_70_60_5.png`.
6. Hasil: `*_face.npz`, `far_hi.png` (jadi `far.png`), `bg_hi.png` (jadi `ground.png`). Cek `faces2.jpg` dulu.

Jalankan satu proses GPU saja. Dua proses sekaligus membuat crash (access violation). RAM bebas sekitar 4 GB sudah cukup.

### 2. Potong layer

```
uv run WEB_PARALLAX/tools/anime_layers.py ANIME_SOURCE heroes
uv run WEB_PARALLAX/tools/anime_layers.py ANIME_SOURCE scenery
```

Ini menimpa file di `WEB_PARALLAX/assets/`. Mask gerak dan depth map lama tetap dipakai karena pose dan komposisinya sama.

Yang perlu disesuaikan:
- `RIDGE` di `anime_layers.py` masih perkiraan kasar. Baca puncak gunung dari `far.png`, dalam satuan 2576x1449.
- Tepi bukit depan memakai `hill_line.npy` dari gambar asli, jadi bisa membelah semak atau batu.
- Garis anak panah di `heroes()` memakai koordinat gambar asli. Pastikan panahnya terambil utuh.
- Kaki belakang kuda di pose membidik pudar (terbawa debu foto asli). Gelapkan dan buat pekat.
- `far` punya garis cahaya kemerahan di langit kanan atas, dan `ground` punya genangan biru kehijauan.

### 3. Uji di browser

```
cd WEB_PARALLAX
python -m http.server 8080 --bind 127.0.0.1
```

Cek `?time=12`, `?time=17`, `?time=21&hijri=4`, `?time=21&hijri=14`, klik penunggang dua kali, klik langit, tombol T, dan klik nama (membuka kisah lengkap). Lihat konsol untuk error shader. `window.parallax` punya `step(dt)`, `draw(t)`, `click(x,y)`, dan `stop()` untuk tes otomatis.

Target: 60 fps di GPU Intel terintegrasi pada 1080p. Versi realistis butuh 9,5 ms (siang) dan 12,5 ms (malam). Yang paling mungkin berat: `relief()` pada bulan (dihitung 3 kali per piksel), `aura`, dan `wake`.

### 4. Selesaikan

- Perbarui `README.md` dan `WEB_PARALLAX/README_LAYERS.md` (isinya masih menjelaskan versi realistis).
- Commit, push, lalu tawarkan GitHub Pages. `index.html` di root sudah mengarahkan ke `WEB_PARALLAX/`.

## Aturan

- Repo ini publik: jangan masukkan email, path pribadi, model, atau cache. Pakai email noreply GitHub untuk commit.
- Tahun wafat Sa'ad berbeda-beda di sumber (54-58 H). Teks memakai 55 H / 674 M dengan tanda "±".
- User sudah diberi tahu bahwa penggambaran wajah sahabat Nabi diperdebatkan ulama, dan tetap meminta versi anime.
