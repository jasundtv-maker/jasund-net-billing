# Deploy JASUND.NET

1. Gunakan app Streamlit yang terhubung ke repo ini, branch `main`, dan `app.py`.
2. Pertahankan secrets Google Sheets, Fonnte, dan Telegram. Pastikan akses umum spreadsheet dibatasi dan service account tetap mempunyai akses yang diperlukan.
3. Di **App settings → Secrets**, tambahkan dua baris berikut di bagian paling atas sebelum tabel TOML seperti `[gcp_service_account]`. Isi nilai password langsung dengan password pilihan Anda.

   ```toml
   ADMIN_USERNAME = "admin"
   ADMIN_PASSWORD = "PasswordPilihanSaya"
   ```

4. Hapus konfigurasi Admin lama `ADMIN_PASSWORD_HASH`, `ADMIN_ACCOUNT_FIRESTORE_PROJECT`, `ADMIN_ACCOUNT_BOOTSTRAP`, dan blok `[admin_firestore_service_account]` bila pernah ditambahkan. Pertahankan tabel dan kunci lain yang digunakan aplikasi.
5. Klik **Save changes**, tunggu Streamlit menerapkan perubahan, dan login dengan username dan password baru. Akun Admin tidak aktif jika salah satu nilai kosong. Perubahan kredensial mengakhiri sesi Admin sebelumnya.

## Portal pelanggan

Portal tetap memakai hash bcrypt per akun. Setelah verifikasi pemilik akun, buat hash password pelanggan di lingkungan privat dan masukkan ke blok ini. Gunakan nomor WA dengan awalan 62.

```toml
[portal_password_hashes]
"62..." = "<hash bcrypt pelanggan>"
```

## Katalog paket

Masuk sebagai Admin, pilih **Pengaturan → Pengaturan Paket Internet**, masukkan nama, kecepatan, harga dan tampilan, lalu pilih **Simpan Paket**. Aplikasi membuat worksheet `PAKET_INTERNET` dan `RIWAYAT_HARGA_PAKET` pada penyimpanan pertama. Kartu dan form publik langsung membaca paket aktif dari worksheet yang sama. Isi katalog sesuai tarif resmi. Harga nol menampilkan Konsultasi. Untuk menghentikan penawaran, kosongkan centang Aktif.

Perubahan katalog berlaku untuk penawaran dan pendaftaran baru. Harga pelanggan lama serta invoice tidak mengikuti katalog. Aplikasi lama menyimpan nominal dan status pembayaran pada baris pelanggan yang sama, sehingga penerapan massal harga pelanggan lama membutuhkan penyimpanan tarif efektif terpisah dari invoice/histori. Status dan jadwal Auto Billing GitHub Actions dikelola melalui workflow yang sudah ada.
