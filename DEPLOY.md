# Deploy JASUND.NET

1. Gunakan app Streamlit yang terhubung ke repo ini, branch `main`, dan `app.py`.
2. Pertahankan secrets Google Sheets, Fonnte, dan Telegram. Pastikan akses umum spreadsheet dibatasi dan service account tetap mempunyai akses yang diperlukan.
3. Buat hash bcrypt secara lokal melalui terminal Python dengan bcrypt terpasang:

   ```python
   import bcrypt
   from getpass import getpass
   password = getpass("Password baru: ").encode("utf-8")
   if not 12 <= len(password) <= 72:
       raise ValueError("Gunakan password 12–72 byte.")
   print(bcrypt.hashpw(password, bcrypt.gensalt(rounds=12)).decode("ascii"))
   ```

4. Tambahkan konfigurasi berikut di bagian paling atas **App settings → Secrets**, sebelum deklarasi tabel TOML seperti `[gcp_service_account]`. Salin hash dari terminal. Simpan password asli secara pribadi.

   ```toml
   ADMIN_USERNAME = "admin"
   ADMIN_PASSWORD_HASH = "<hash bcrypt>"
   ```

5. Untuk memberi akses portal, verifikasi pemilik akun terlebih dahulu. Buat password unik di luar aplikasi dan berikan secara privat. Tambahkan hash masing-masing akun pada blok tersendiri. Gunakan nomor WA dengan awalan 62.

   ```toml
   [portal_password_hashes]
   "62..." = "<hash bcrypt pelanggan>"
   ```

## Katalog paket

Masuk sebagai Admin, pilih **Pengaturan → Pengaturan Paket Internet**, masukkan nama, kecepatan, harga dan tampilan, lalu pilih **Simpan Paket**. Aplikasi membuat worksheet `PAKET_INTERNET` dan `RIWAYAT_HARGA_PAKET` pada penyimpanan pertama. Kartu dan form publik langsung membaca paket aktif dari worksheet yang sama. Isi katalog sesuai tarif resmi. Harga nol menampilkan Konsultasi. Untuk menghentikan penawaran, kosongkan centang Aktif.

Perubahan katalog berlaku untuk penawaran dan pendaftaran baru. Harga pelanggan lama serta invoice tidak mengikuti katalog. Aplikasi lama menyimpan nominal dan status pembayaran pada baris pelanggan yang sama, sehingga penerapan massal harga pelanggan lama membutuhkan penyimpanan tarif efektif terpisah dari invoice/histori. Status dan jadwal Auto Billing GitHub Actions dikelola melalui workflow yang sudah ada.

## Pengaturan Akun Admin

Gunakan database Firestore mode Native yang privat di **proyek Google Cloud khusus akun Admin**. Gunakan database `(default)`. Aturan akses client harus menolak seluruh pembacaan dan penulisan publik. Gunakan service account khusus dari proyek tersebut dengan peran Cloud Datastore User (`roles/datastore.user`). Jangan gunakan spreadsheet pelanggan sebagai penyimpanan kredensial.

1. Melalui Streamlit Community Cloud, tambahkan nilai ini pada bagian atas Secrets sebelum deklarasi tabel TOML. Pertahankan hash Admin yang saat ini berlaku hanya selama inisialisasi.

   ```toml
   ADMIN_ACCOUNT_FIRESTORE_PROJECT = "id-proyek-firestore-khusus"
   ADMIN_ACCOUNT_BOOTSTRAP = true
   ```

2. Tambahkan blok `[admin_firestore_service_account]` berisi kredensial service account khusus tersebut. Lakukan ini di Secrets Streamlit saja. Pertahankan blok Google Sheets billing.
3. Buka Login Admin. Aplikasi membuat dokumen `jasund_private/admin` satu kali dari hash di Secrets. Jika dua permintaan datang bersamaan, precondition Firestore mencegah penimpaan dokumen yang sudah dibuat.
4. Setelah bisa login, hapus `ADMIN_ACCOUNT_BOOTSTRAP`, `ADMIN_USERNAME`, dan `ADMIN_PASSWORD_HASH` dari Secrets. Kredensial aktif sekarang hanya dari Firestore. Jika Firestore mengalami gangguan, login ditutup dan tidak ada fallback ke hash lama.
5. Buka **Pengaturan → Pengaturan Akun Admin** untuk mengganti username dan password. Field password punya tombol mata bawaan Streamlit. Simpan perubahan akan mengakhiri sesi dan meminta login ulang.

### Pemulihan akun oleh pemilik deployment

Gunakan Google Cloud Console dengan akses IAM pemilik proyek untuk mengganti field `username`, `passwordHash`, dan `revision` pada dokumen `jasund_private/admin` dalam satu pembaruan. Buat hash bcrypt baru menggunakan langkah pemulihan di atas, dan isi `revision` dengan UUID baru. Pertahankan `ADMIN_ACCOUNT_BOOTSTRAP` dalam keadaan dihapus. Prosedur pemulihan ini membutuhkan akses ke Google Cloud Console dan tidak mengaktifkan kembali password awal.
