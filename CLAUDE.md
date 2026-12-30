# Catatan proyek: versi anime

Status per 30 Desember 2026: **selesai dan sudah diuji di Chrome (Linux, GTX 1650)**. Bicaralah dengan user dalam bahasa Indonesia santai.

## Tujuan

Live wallpaper Three.js bergaya anime (acuan user: Zoro, Kimetsu no Yaiba) tentang Sa'ad bin Abi Waqqash. Turunan dari https://github.com/mahezutora/saad-bin-abi-waqqash-live-wallpaper. Jangan ubah repo itu untuk pekerjaan ini.

Permintaan user:
- Teks kecil dan bergaya anime. Bulan dan tokoh terasa 3D.
- Klik orang = ganti pose, siang/malam mengikuti jam, bentuk bulan mengikuti tanggal Hijriah, nama + tahun hidup + sejarah singkat.
- Jangan buat mesh 3D di Blender. `BUILD/` hanya arsip percobaan lama.

## Cara kerja

- `WEB_PARALLAX/main.js`: semua layer, shader, pose, dan interaksi. `window.parallax` punya `step(dt)`, `draw(t)`, `click(x,y)`, `stop()` untuk tes otomatis.
- `WEB_PARALLAX/tools/anime_layers.py`: `retouch`, `heroes`, `scenery`. Langkah lengkap di `WEB_PARALLAX/README_LAYERS.md`.
- Latar diperbesar dengan Real-ESRGAN (`realesrgan-x4plus-anime`), bukan `anime_refine.py`.

## Cahaya (penting)

User menolak versi pertama karena tokoh, bulan, dan latar "seperti beda dimensi". Acuannya Kimetsu no Yaiba. Aturannya: satu sumber cahaya untuk semua layer.

- `gradeAt()` mewarnai semua lukisan menurut jarak ke bulan. Bulan besar ada di belakang kuda dan menjadi lampu utama.
- Shader `hero` mengambil warna isi dari latar yang diblur (`uBack`, `uAmb`), ditambah cahaya tepi dari arah matahari atau bulan. Bayangannya jatuh di shader `fg`.
- `post`: latar -> blur -> tokoh dan efek -> bloom -> sinar -> satu grade untuk seluruh gambar. Elemen baru harus lewat jalur ini.
- Naikkan `?v=` pada `main.js` di `index.html` setiap kali dipublikasikan, supaya cache browser tidak memakai versi lama.

## Performa

Waktu gambar per frame di GTX 1650, 1080p, dibanding versi realistis di mesin yang sama:

| Keadaan | Realistis | Anime |
|---|---|---|
| Diam, siang / malam | 1,09 / 1,42 ms | 2,32 / 2,83 ms |
| Angkat busur, siang / malam | 1,17 / 1,53 ms | 2,95 / 3,60 ms |
| Membidik, siang / malam | 1,73 / 2,13 ms | 3,60 / 4,23 ms |

Belum diukur di GPU Intel. Biayanya sekitar dua kali versi realistis (9,5 / 12,5 ms di Intel), jadi kemungkinan besar di bawah 60 fps di sana. Pakai `?fps=30`, atau kecilkan `maxPixelRatio`.

## Yang belum dikerjakan (opsional)

- Penajaman wajah dengan `anime_refine.py face`. Butuh GPU NVIDIA 6 GB dan unduhan sekitar 13 GB (`anime_download.py`). Hasilnya `ANIME_SOURCE/*_face.npz`, otomatis dipakai oleh `heroes`. Jalankan satu proses GPU saja.
- Memasang sebagai wallpaper desktop (KDE Plasma) lewat plugin yang bisa menampilkan halaman web.

GitHub Pages aktif dari branch `main`: https://mahezutora.github.io/saad-bin-abi-waqqash-anime-live-wallpaper/

## Aturan

- Repo ini publik: jangan masukkan email, path pribadi, model, atau cache. Pakai email noreply GitHub untuk commit.
- Tahun wafat Sa'ad berbeda-beda di sumber (54-58 H). Teks memakai 55 H / 674 M dengan tanda "±".
- User sudah diberi tahu bahwa penggambaran wajah sahabat Nabi diperdebatkan ulama, dan tetap meminta versi anime.
