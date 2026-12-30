# Sa'ad bin Abi Waqqash: Live Wallpaper

Wallpaper 2.5D interaktif di browser, dibuat dengan Three.js. Langitnya mengikuti jam komputer, bentuk bulannya mengikuti tanggal Hijriah, dan penunggangnya berganti pose saat diklik.

**Lihat langsung: <https://mahezutora.github.io/saad-bin-abi-waqqash-live-wallpaper/>**

## Menjalankan

```bash
cd WEB_PARALLAX
python -m http.server 8080 --bind 127.0.0.1
```

Buka <http://127.0.0.1:8080>. Tidak perlu internet.

| Aksi | Hasil |
|---|---|
| Klik penunggang | Mengangkat busur, lalu membidik dan melepas panah |
| Klik tempat lain | Hembusan angin |
| Tombol T | Pratinjau siang, malam, fajar, senja |

## Isi repo

- `WEB_PARALLAX/`: wallpaper-nya. Pengaturan dan detail layer ada di [README_LAYERS.md](WEB_PARALLAX/README_LAYERS.md).
- `REFFERENSI/`: gambar acuan, dibuat dengan Gemini.
- `BUILD/`: percobaan awal versi 3D Blender, tidak dipakai oleh wallpaper.

Penggambaran tokoh di sini adalah ilustrasi buatan AI, bukan potret sebenarnya.
