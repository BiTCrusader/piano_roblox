1. Cara Menjalankan Aplikasi
Cara A — Langsung Jalankan File EXE (Paling Mudah)
Buka folder d:\roblox piano\RobloxAutoPiano\dist\
Klik dua kali RobloxAutoPiano.exe.
Cara B — Menjalankan dari Source Code (Python)

Pastikan Python (3.12+) sudah terpasang, lalu jalankan di PowerShell:

powershell
cd "d:\roblox piano\RobloxAutoPiano"
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
2. Cara Menggunakan di Roblox (Bermain Otomatis)
Buka Roblox Player dan masuk ke game piano yang mengizinkan otomatisasi.
Duduk / interaksi dengan piano di dalam game sampai tampilan tuts piano Roblox muncul di layar.
Buka Roblox Auto Piano Player lalu siapkan not lagu di menu Auto Piano Player.
Pastikan indikator status di pojok kanan atas atau sidebar menunjukkan Roblox: Detected.
Pilih gaya permainan pada dropdown Style (di samping Loop):
Expressive (Default): Gaya pianis konser dengan aliran run yang mulus, chord roll halus pada chord 3+ tuts, dan tanpa jeda patah di akhir baris.
Ballad: Nada ditahan lebih hangat (legato) dan tempo lebih santai (cocok untuk lagu pelan).
Virtuoso: Artikulasi tajam dan cepat untuk lagu bertempo tinggi.
Mechanical: Timing matematis murni tanpa humanisasi.
(Opsional) Centang Sustain jika piano di game Roblox tersebut memakai tombol Spacebar sebagai pedal sustain.
(Opsional) Centang Loop jika ingin lagu diputar berulang terus-menerus.
Klik tombol ▶ Play (F4) di aplikasi atau langsung tekan F4 saat berada di dalam jendela Roblox.
Aplikasi akan menghitung mundur (default 3s), otomatis mengarahkan fokus ke jendela Roblox, lalu memainkan seluruh not secara otomatis tanpa Anda perlu menyentuh keyboard.

Catatan Fokus & Keamanan: Jika Anda berpindah ke aplikasi lain saat lagu berjalan, aplikasi otomatis masuk ke mode PAUSED (Auto-Pause) dan melepaskan semua tuts. Begitu Anda mengklik kembali jendela Roblox (atau menekan F4/F5), permainan akan otomatis berlanjut (Auto-Resume).

3. Cara Memasukkan Not Lagu
A. Tempel Manual / File TXT
Buka menu Auto Piano Player.
Ketik atau tempel not ke Piano Sheet Editor, atau klik Import TXT untuk memuat file .txt.
Periksa statistik di atas editor (jumlah event, not, chord, jeda, error, dan estimasi durasi).
Klik Save to Library untuk menyimpan lagu beserta pengaturan tempo/BPM-nya ke database lokal.
B. Menggunakan SheetMusicGo (Song Browser)
Buka menu Song Browser.
Klik Open SheetMusicGo in Browser (membuka https://www.sheetmusicgo.com/en/robloxpiano) atau cari lagu lewat Search Song.
Salin URL halaman lagu ke kolom Import Song URL lalu klik Import URL.
Alternatif Manual: Aplikasi menghormati robots.txt dan proteksi akses website. Jika SheetMusicGo memblokir pengambilan otomatis (robots.txt / Cloudflare), salin not langsung dari browser, tempel ke kotak Paste Piano Notes (Manual Fallback), lalu klik Send to Auto Piano Player.
C. Menggunakan File MIDI (MIDI Importer)
Buka menu MIDI Importer dan klik Browse MIDI untuk memilih file .mid atau .midi.
Atur Transpose (semitones) atau Chord Window (ms) jika diperlukan, lalu klik Convert MIDI.
Klik Send to Auto Piano Player atau Save to Library.
4. Format Not yang Didukung
Format	Arti / Cara Dimainkan
8 0 w t	Memainkan tuts 8, 0, w, t secara berurutan dengan jarak ketukan
fgh	Memainkan f, g, h berurutan lebih rapat (run)
[8f]	Menekan tuts 8 dan f secara bersamaan (chord)
fg[5h]	Memainkan f, g, lalu chord [5h]
[8t]-u-	Chord [8t], jeda -, not u, jeda -
[5a]--	Chord [5a] diikuti dua satuan jeda
P p P	Membedakan huruf kapital (Shift + p) dan huruf kecil (p)
Baris baru	Melanjutkan pembacaan not ke baris berikutnya

Jika ada kesalahan format (misalnya kurung [ belum ditutup atau [] kosong), editor akan menampilkan pesan error lengkap dengan nomor baris dan posisi kolom.

5. Daftar Global Hotkeys (Shortcut di Dalam Roblox)
Shortcut Default	Fungsi
F4	Play (atau Resume jika sedang PAUSED)
F5	Pause / Resume
F6	Stop
F7	Restart dari awal
F8	Emergency Stop (langsung berhenti & melepas semua tuts)
F9	Percepat Speed (+0.10x)
F10	Perlambat Speed (-0.10x)

Seluruh shortcut dapat diubah melalui menu Settings lalu klik Save Settings.

6. Mengatur Tempo & Detail Jeda
BPM (20–300): Mengatur tempo dasar lagu (default 120). Untuk lagu pelan/lirik, coba kisaran 90–110.
Speed (0.25x–3.00x): Mengubah kecepatan secara real-time saat lagu sedang berjalan.
Settings → Timing & Rhythm Settings:
Note Duration (0.08s): Lama tuts ditekan.
Note Delay (0.18s): Jarak antar-not.
Chord Delay (0.000s): Jeda antar-tuts dalam chord (0 memakai chord roll otomatis pada mode Expressive/Ballad).
Space Delay (0.12s), Hyphen Delay (0.24s), New Line Delay (0.25s).
7. Mengatasi Masalah (Troubleshooting)
Tidak terjadi apa-apa saat klik Play: Pastikan status Roblox Detected. Jika status PAUSED, klik jendela Roblox atau tekan F4/F5. Uji juga output keyboard melalui Dashboard → Test Keyboard ke Notepad.
Status berubah menjadi Unsupported: Game Roblox atau sistem memblokir input keyboard sintetis standar Windows (SendInput). Aplikasi tidak akan memaksa atau melewati proteksi tersebut.
Tombol terasa nyangkut / terus tertekan: Tekan F8 (Emergency Stop) untuk segera melepas seluruh tombol.
8. Cara Build Ulang File EXE & Menjalankan Pengujian
Build EXE: Jalankan build.bat (pastikan RobloxAutoPiano.exe sudah ditutup sebelum build). Hasilnya ada di dist\RobloxAutoPiano.exe.
Jalankan Unit Test:
powershell
cd "d:\roblox piano\RobloxAutoPiano"
.\.venv\Scripts\python.exe -m pytest -v
