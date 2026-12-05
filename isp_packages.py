from html import escape
from uuid import uuid4

import gspread
import streamlit as st

from security import require_admin

HEADERS = ["ID", "NAMA", "KECEPATAN", "HARGA", "DESKRIPSI", "FITUR", "WARNA", "IKON", "URUTAN", "AKTIF"]
HISTORY = ["WAKTU", "ID", "NAMA", "HARGA_LAMA", "HARGA_BARU"]
COLORS = ("emerald", "sapphire", "purple", "orange")
ICONS = {
    "wifi": "M2 8a25 25 0 0 1 28 0M7 14a16 16 0 0 1 18 0m-13 6a7 7 0 0 1 8 0m-4 7v.1",
    "speed": "M2 24a14 14 0 1 1 28 0M16 24l8-10M6 21h3m14 0h3M16 12v3",
    "custom": "M2 9l14-7 14 7-14 7zm0 7 14 7 14-7M2 23l14 7 14-7",
    "network": "M16 6v20M6 16h20M20 6a4 4 0 1 1-8 0 4 4 0 1 1 8 0zM9 16a4 4 0 1 1-8 0 4 4 0 1 1 8 0zM31 16a4 4 0 1 1-8 0 4 4 0 1 1 8 0zM20 26a4 4 0 1 1-8 0 4 4 0 1 1 8 0z",
}


def read_packages(book):
    try:
        sheet = book.worksheet("PAKET_INTERNET")
    except gspread.WorksheetNotFound:
        return []
    packages = sheet.get_all_records(expected_headers=HEADERS)
    return sorted(packages, key=lambda p: int(p["URUTAN"] or 0))


def package_price(package, rupiah):
    return f'{rupiah(package["HARGA"])} /bulan' if int(package["HARGA"] or 0) else "Konsultasi"


def package_card(package, rupiah):
    color = package["WARNA"] if package["WARNA"] in COLORS else "sapphire"
    icon = ICONS.get(package["IKON"], ICONS["wifi"])
    return (f'<article class="isp-plan {color}"><span class="plan-icon" aria-hidden="true"><svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="{icon}"/></svg></span>'
            f'<strong>{escape(str(package["NAMA"]))}</strong><b>{escape(package_price(package, rupiah))}</b>'
            f'<div>{escape(str(package["KECEPATAN"]))} · {escape(str(package["DESKRIPSI"]))}</div>'
            f'<small>{escape(str(package["FITUR"]))}</small></article>')


def manage_packages(book, now, rupiah):
    require_admin()
    packages = read_packages(book)
    if not packages:
        st.info("Tambahkan paket pertama untuk menampilkannya di halaman depan.")
    by_id = {p["ID"]: p for p in packages}
    selected = st.selectbox("Paket", ["", *by_id], format_func=lambda k: by_id[k]["NAMA"] if k else "Tambah Paket")
    prior = by_id.get(selected, {})
    with st.form(f"paket_{selected}"):
        name = st.text_input("Nama Paket", value=str(prior.get("NAMA", "")))
        speed = st.text_input("Kecepatan", value=str(prior.get("KECEPATAN", "")))
        price = st.number_input("Harga Bulanan (Rp)", min_value=0, value=int(prior.get("HARGA") or 0), step=5000)
        desc = st.text_input("Deskripsi", value=str(prior.get("DESKRIPSI", "")))
        features = st.text_area("Fitur Paket", value=str(prior.get("FITUR", "")), height=78)
        cols = st.columns(4)
        color = cols[0].selectbox("Warna", COLORS, index=COLORS.index(prior["WARNA"]) if prior.get("WARNA") in COLORS else 0)
        icon = cols[1].selectbox("Ikon", list(ICONS), index=list(ICONS).index(prior["IKON"]) if prior.get("IKON") in ICONS else 0)
        order = cols[2].number_input("Urutan", min_value=1, value=max(1, int(prior.get("URUTAN") or len(packages) + 1)))
        enabled = cols[3].checkbox("Aktif", value=str(prior.get("AKTIF", True)).lower() in {"true", "1", "ya"})
        preview = st.form_submit_button("Pratinjau")
        save = st.form_submit_button("Simpan Paket", type="primary")
    package = dict(zip(HEADERS, (selected or uuid4().hex, name.strip(), speed.strip(), price, desc, features, color, icon, order, enabled)))
    if preview or prior:
        st.markdown(package_card(package, rupiah), unsafe_allow_html=True)
    if not save:
        return
    require_admin()
    if not package["NAMA"] or not package["KECEPATAN"]:
        st.error("Nama dan kecepatan wajib diisi. Gunakan 'Sesuai kebutuhan' untuk paket khusus.")
        return
    updates = []
    try:
        sheet = book.worksheet("PAKET_INTERNET")
    except gspread.WorksheetNotFound:
        sheet = book.add_worksheet(title="PAKET_INTERNET", rows=1000, cols=len(HEADERS))
        sheet.update([HEADERS], range_name="A1")
    fresh_ids = sheet.col_values(1)
    if selected and selected not in fresh_ids:
        st.error("Paket sudah berubah. Muat ulang sebelum menyimpan.")
        return
    row = fresh_ids.index(selected) + 1 if selected else len(fresh_ids) + 1
    updates.append({"range": f"PAKET_INTERNET!A{row}:J{row}", "values": [[package[h] for h in HEADERS]]})
    if not prior or int(prior["HARGA"] or 0) != price:
        try:
            history = book.worksheet("RIWAYAT_HARGA_PAKET")
        except gspread.WorksheetNotFound:
            history = book.add_worksheet(title="RIWAYAT_HARGA_PAKET", rows=1000, cols=len(HISTORY))
            history.update([HISTORY], range_name="A1")
        hrow = len(history.col_values(1)) + 1
        updates.append({"range": f"RIWAYAT_HARGA_PAKET!A{hrow}:E{hrow}", "values": [[str(now), package["ID"], package["NAMA"], prior.get("HARGA", ""), price]]})
    book.values_batch_update({"valueInputOption": "RAW", "data": updates})
    st.success("Paket tersimpan. Harga pelanggan dan invoice lama tetap menggunakan nominal sebelumnya.")
