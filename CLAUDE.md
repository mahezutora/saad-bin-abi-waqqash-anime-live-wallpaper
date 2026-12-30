# Catatan proyek: versi anime

Status per 30 Desember 2026: **selesai dan sudah diuji di Chrome (Linux, GTX 1650)**. Bicaralah dengan user dalam bahasa Indonesia santai.

## Tujuan

Live wallpaper Three.js bergaya anime (acuan user: Zoro, Kimetsu no Yaiba) tentang Sa'ad bin Abi Waqqash. Turunan dari https://github.com/mahezutora/saad-bin-abi-waqqash-live-wallpaper. Jangan ubah repo itu untuk pekerjaan ini.

Permintaan user:
- Teks kecil dan bergaya anime. Bulan dan tokoh terasa 3D.
- Klik orang = ganti pose, siang/malam mengikuti jam, bentuk bulan mengikuti tanggal Hijriah, nama + tahun hidup + sejarah singkat.
- Jangan buat mesh 3D di Blender. `BUILD/` hanya arsip percobaan lama.

## Cara kerja

- `WEB_PARALLAX/main.js`: satu lukisan utuh per suasana (`SCENES`), dihidupkan shader: air mengalir menurut `water_flow.png`, kain, bulan, hujan, kilat, partikel, bloom. `window.parallax` punya `step(dt)`, `draw(t)`, `click(x,y)`, `ready()`, `mood()`, `stop()` untuk tes otomatis.
- Gambar dibuat oleh `tools/scene_compose.py` -> `scene_moods.py` -> `scene_maps.py`. Langkahnya di `WEB_PARALLAX/README_LAYERS.md`.

## Gaya (penting)

User menolak dua versi: potongan layer yang "seperti beda dimensi", lalu versi layer dengan cahaya disatukan. Standar minimalnya video live wallpaper Giyu (Demon Slayer): satu ilustrasi padu, air raksasa yang detail, tokoh memenuhi layar, benda buram di depan lensa. Tambahan baru harus terasa bagian dari satu lukisan. Ambil gayanya saja, jangan tokohnya. User belum menilai versi lukisan utuh ini.

- Lukisan lokal di GPU 4 GB: stable-diffusion.cpp (Vulkan) + Animagine XL 4.0 q8, sekitar 7 menit (1024x576) atau 13 menit (1344x768). Akselerator DMD2 merusak gaya anime. Lukis ombak dari sketsa dengan strength sekitar 0,62; 0,82 menghilangkan komposisinya.
- Naikkan `?v=` pada `main.js` di `WEB_PARALLAX/index.html` setiap kali dipublikasikan.

## Performa

GTX 1650, 1080p: sekitar 1,4 ms per frame di ketiga suasana (versi layer lama 2,3-4,2 ms). Belum diukur di GPU Intel.

## Yang belum dikerjakan (opsional)

- Memasang sebagai wallpaper desktop (KDE Plasma), atau mengekspor MP4 yang menyambung.

GitHub Pages aktif dari branch `main`: https://mahezutora.github.io/saad-bin-abi-waqqash-anime-live-wallpaper/

## Aturan

- Repo ini publik: jangan masukkan email, path pribadi, model, atau cache. Pakai email noreply GitHub untuk commit.
- Tahun wafat Sa'ad berbeda-beda di sumber (54-58 H). Teks memakai 55 H / 674 M dengan tanda "±".
- User sudah diberi tahu bahwa penggambaran wajah sahabat Nabi diperdebatkan ulama, dan tetap meminta versi anime.
