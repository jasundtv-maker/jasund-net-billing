from html import escape
from pathlib import Path
from time import monotonic
import altair as alt
from security import (admin_credentials, admin_revision, check_admin_login, identity,
                      login, logout, require_admin, secret, verify)
from isp_packages import manage_packages, package_card, package_price, read_packages
import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import requests, urllib.parse
import gspread
from google.oauth2.service_account import Credentials
from fpdf import FPDF
from io import BytesIO

st.set_page_config(page_title="JASUND.NET V15 ENTERPRISE ISP", page_icon="📡", layout="wide")

SHEET_ID = "1fDoA-aioZsUvx4aaTcita8ZkYapjR5bdf7ZlbqajFAA"
ADMIN_WA = "6281395440454"

KOLOM = ["NAMA","NO WA","ALAMAT","PAKET","HARGA","JATUH TEMPO","STATUS","TANGGAL BAYAR","STATUS AKUN","NO INVOICE","PERIODE","METODE BAYAR","CATATAN"]
LOG_KOLOM = ["WAKTU","JENIS","NAMA","NO WA","STATUS","KETERANGAN"]
VOUCHER_KOLOM = ["TANGGAL","PENYETOR","TOTAL SETOR","CATATAN"]
PENGELUARAN_KOLOM = ["TANGGAL","KATEGORI","KETERANGAN","JUMLAH"]

def tanggal_wib():
    return (datetime.utcnow() + timedelta(hours=7)).date()

def waktu_wib():
    return datetime.utcnow() + timedelta(hours=7)

def bulan_tahun():
    bulan = {1:"Januari",2:"Februari",3:"Maret",4:"April",5:"Mei",6:"Juni",7:"Juli",8:"Agustus",9:"September",10:"Oktober",11:"November",12:"Desember"}
    t = tanggal_wib()
    return f"{bulan[t.month]} {t.year}"

def rupiah(x):
    try: return f"Rp {int(x):,}".replace(",", ".")
    except: return "Rp 0"

def rapikan_wa(no):
    no = str(no).replace(" ","").replace("-","").replace("+","")
    if no.startswith("08"): no = "62" + no[1:]
    return no

def get_secret(name):
    try: return st.secrets[name]
    except Exception: return ""

FONNTE_TOKEN = get_secret("FONNTE_TOKEN")
TELEGRAM_BOT_TOKEN = get_secret("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = get_secret("TELEGRAM_CHAT_ID")

def koneksi_client():
    scope = ["https://www.googleapis.com/auth/spreadsheets","https://www.googleapis.com/auth/drive"]
    creds = Credentials.from_service_account_info(st.secrets["gcp_service_account"], scopes=scope)
    return gspread.authorize(creds)

def open_book():
    return koneksi_client().open_by_key(SHEET_ID)


def spreadsheet():
    require_admin()
    try:
        return open_book()
    except Exception:
        st.error("Google Sheets tidak dapat diakses. Periksa konfigurasi layanan.")
        st.stop()


def sheet_by_name(name, headers):
    sh = spreadsheet()
    try:
        ws = sh.worksheet(name)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=name, rows=1000, cols=max(10, len(headers)))
        ws.update([headers])
    return ws

def main_sheet():
    return spreadsheet().sheet1

def load_main():
    require_admin()
    return normalize_main(main_sheet().get_all_records())


def normalize_main(records):
    df = pd.DataFrame(records)
    if df.empty: df = pd.DataFrame(columns=KOLOM)
    for c in KOLOM:
        if c not in df.columns: df[c] = ""
    df["HARGA"] = pd.to_numeric(df["HARGA"], errors="coerce").fillna(0).astype(int)
    df["JATUH TEMPO"] = pd.to_numeric(df["JATUH TEMPO"], errors="coerce").fillna(1).astype(int)
    df["NO WA"] = df["NO WA"].astype(str)
    df["STATUS"] = df["STATUS"].astype(str).str.strip().str.lower().replace({
        "":"Belum Bayar","belum bayar":"Belum Bayar","lunas":"Lunas","menunggu verifikasi":"Menunggu Verifikasi","nan":"Belum Bayar"
    })
    df["STATUS AKUN"] = df["STATUS AKUN"].astype(str).str.strip().str.lower().replace({
        "":"Aktif","aktif":"Aktif","menunggak":"Menunggak","suspend":"Suspend","nan":"Aktif"
    })
    df["PERIODE"] = df["PERIODE"].replace("", bulan_tahun()).fillna(bulan_tahun())
    for c in ["TANGGAL BAYAR","NO INVOICE","METODE BAYAR","CATATAN"]:
        df[c] = df[c].fillna("")
    return df[KOLOM]

def save_main(df):
    ws = main_sheet()
    values = [KOLOM] + df[KOLOM].astype(str).values.tolist()
    old_rows = len(ws.get_all_values())
    values.extend([[""] * len(KOLOM) for _ in range(old_rows - len(values))])
    ws.update(values, range_name="A1", value_input_option="RAW")

def load_table(name, headers, money_col=None):
    ws = sheet_by_name(name, headers)

    # Aman untuk tab yang header-nya tidak berada di baris 1
    # atau ada baris kosong di atasnya.
    values = ws.get_all_values()
    header_index = None

    for i, row in enumerate(values):
        clean = [str(x).strip().upper() for x in row]
        if all(h.upper() in clean for h in headers):
            header_index = i
            break

    if header_index is None:
        if any(any(str(value).strip() for value in row) for row in values):
            st.error(f"Header worksheet {name} berbeda. Data perlu diperiksa.")
            st.stop()
        return pd.DataFrame(columns=headers)

    header_row = [str(x).strip() for x in values[header_index]]
    data_rows = values[header_index + 1:]

    data_rows = [r for r in data_rows if any(str(x).strip() for x in r)]

    if not data_rows:
        df = pd.DataFrame(columns=headers)
    else:
        max_len = len(header_row)
        fixed_rows = []
        for r in data_rows:
            r = r + [""] * (max_len - len(r))
            fixed_rows.append(r[:max_len])
        df = pd.DataFrame(fixed_rows, columns=header_row)

    for c in headers:
        if c not in df.columns:
            df[c] = ""

    if money_col:
        df[money_col] = pd.to_numeric(df[money_col], errors="coerce").fillna(0).astype(int)

    return df[headers]


def save_table(name, headers, df):
    ws = sheet_by_name(name, headers)
    values = [headers] + df[headers].astype(str).values.tolist()
    old_rows = len(ws.get_all_values())
    values.extend([[""] * len(headers) for _ in range(old_rows - len(values))])
    ws.update(values, range_name="A1", value_input_option="RAW")

def tambah_log(jenis, nama, no, status, ket):
    try:
        df = load_table("LOG_NOTIFIKASI", LOG_KOLOM)
        row = pd.DataFrame([{"WAKTU":waktu_wib().strftime("%Y-%m-%d %H:%M:%S"),"JENIS":jenis,"NAMA":nama,"NO WA":no,"STATUS":status,"KETERANGAN":str(ket)[:400]}])
        save_table("LOG_NOTIFIKASI", LOG_KOLOM, pd.concat([df,row], ignore_index=True))
    except Exception as e:
        print("log error", e)

def load_log(): return load_table("LOG_NOTIFIKASI", LOG_KOLOM)
def load_voucher(): return load_table("PEMASUKAN_VOUCHER", VOUCHER_KOLOM, "TOTAL SETOR")
def save_voucher(df): save_table("PEMASUKAN_VOUCHER", VOUCHER_KOLOM, df)
def load_pengeluaran(): return load_table("PENGELUARAN", PENGELUARAN_KOLOM, "JUMLAH")
def save_pengeluaran(df): save_table("PENGELUARAN", PENGELUARAN_KOLOM, df)

def bulan_ini(df, col="TANGGAL"):
    if len(df)==0 or col not in df.columns: return df
    s = pd.to_datetime(df[col], errors="coerce")
    now = waktu_wib()
    return df[(s.dt.month == now.month) & (s.dt.year == now.year)]

def wa_link(no, pesan):
    return "https://wa.me/" + rapikan_wa(no) + "?text=" + urllib.parse.quote(pesan)

def tombol_link(label, link):
    st.markdown(f'<a href="{link}" target="_blank" rel="noopener noreferrer" class="wa-button">{label}</a>', unsafe_allow_html=True)

def kirim_fonnte(target, pesan):
    require_admin()
    return requests.post("https://api.fonnte.com/send", headers={"Authorization":FONNTE_TOKEN}, data={"target":target,"message":pesan,"countryCode":"62"}, timeout=30)

def kirim_telegram(pesan):
    require_admin()
    return requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage", data={"chat_id":TELEGRAM_CHAT_ID,"text":pesan}, timeout=30)

def buat_invoice_no(row):
    return f"JNET-{datetime.now().strftime('%Y%m')}-{str(row['NO WA'])[-4:]}"

def pesan_invoice(row):
    noinv = row["NO INVOICE"] if row["NO INVOICE"] else buat_invoice_no(row)
    return f"""Assalamualaikum Bapak/Ibu {row['NAMA']}

Kami informasikan bahwa tagihan internet JASUND.NET untuk bulan ini telah terbit.

No Invoice : {noinv}
Periode : {row['PERIODE']}
Paket Internet : {row['PAKET']}
Tagihan : {rupiah(row['HARGA'])}
Jatuh Tempo : Besok tanggal {int(row['JATUH TEMPO'])}

Silakan melakukan pembayaran melalui:

BCA
1831149782
a.n. Aceng Abdul Roup

BRI
4062 0103 3487 530
a.n. Aceng Abdul Roup

DANA
081395440454
a.n. Aceng Abdul Roup

Setelah melakukan pembayaran, mohon kirimkan bukti transfer kepada admin JASUND.NET.

Pembayaran juga dapat dilakukan langsung ke kantor JASUND.NET.

Abaikan pesan ini apabila Bapak/Ibu telah melakukan pembayaran sebelumnya.

Admin JASUND.NET"""

def pesan_lunas(row):
    return f"""Assalamualaikum Bapak/Ibu {row['NAMA']}

Pembayaran internet JASUND.NET telah kami terima.

No Invoice : {row['NO INVOICE']}
Periode : {row['PERIODE']}
Paket : {row['PAKET']}
Nominal : {rupiah(row['HARGA'])}
Status : LUNAS ✅

Terima kasih.
Admin JASUND.NET"""

def clean_text(t):
    return str(t).encode("latin-1","replace").decode("latin-1")

def buat_pdf(row):
    portal_user = identity("portal")
    if not identity("admin") and (not portal_user or rapikan_wa(portal_user) != rapikan_wa(row["NO WA"])):
        st.stop()
    pdf = FPDF()
    pdf.add_page()
    pdf.set_auto_page_break(auto=True, margin=15)
    noinv = row["NO INVOICE"] if row["NO INVOICE"] else buat_invoice_no(row)
    pdf.set_fill_color(24,78,138); pdf.rect(0,0,210,28,"F")
    pdf.set_text_color(255,255,255); pdf.set_font("Helvetica","B",20); pdf.cell(0,10,"JASUND.NET",ln=True)
    pdf.set_font("Helvetica","",10); pdf.cell(0,6,"Internet Service Provider & RTRW NET Billing",ln=True)
    pdf.set_xy(138,8); pdf.set_font("Helvetica","B",18); pdf.cell(58,10,"INVOICE",align="R")
    pdf.set_text_color(0,0,0); pdf.ln(20)
    pdf.set_font("Helvetica","B",11); pdf.set_fill_color(58,95,160); pdf.set_text_color(255,255,255)
    pdf.cell(90,8," BILL TO",border=1,fill=True); pdf.set_xy(122,38); pdf.cell(74,8," DETAIL INVOICE",border=1,fill=True)
    pdf.set_text_color(0,0,0); pdf.set_font("Helvetica","",10); pdf.set_xy(10,46)
    pdf.multi_cell(90,7,clean_text(f"{row['NAMA']}\n{row['ALAMAT']}\nWA: {row['NO WA']}"),border=1)
    pdf.set_xy(122,46)
    for k,v in [("Tanggal",tanggal_wib()),("Invoice No",noinv),("Periode",row["PERIODE"]),("Jatuh Tempo",f"Tanggal {int(row['JATUH TEMPO'])}"),("Status",row["STATUS"])]:
        pdf.set_x(122); pdf.cell(34,7,clean_text(k),border=1); pdf.cell(40,7,clean_text(v),border=1,ln=True)
    pdf.ln(12); pdf.set_font("Helvetica","B",10); pdf.set_fill_color(58,95,160); pdf.set_text_color(255,255,255)
    pdf.cell(105,8," DESCRIPTION",border=1,fill=True); pdf.cell(25,8," QTY",border=1,fill=True,align="C"); pdf.cell(55,8," AMOUNT",border=1,fill=True,align="C"); pdf.ln()
    pdf.set_text_color(0,0,0); pdf.set_font("Helvetica","",10)
    y=pdf.get_y(); pdf.multi_cell(105,10,clean_text(f"Tagihan Internet JASUND.NET\nPaket {row['PAKET']}"),border=1)
    pdf.set_xy(115,y); pdf.cell(25,20,"1",border=1,align="C"); pdf.set_xy(140,y); pdf.cell(55,20,rupiah(row["HARGA"]),border=1,align="R")
    pdf.ln(10); pdf.set_x(115); pdf.cell(35,7,"Subtotal"); pdf.cell(45,7,rupiah(row["HARGA"]),align="R",ln=True)
    pdf.set_x(115); pdf.cell(35,7,"Discount"); pdf.cell(45,7,"-",align="R",ln=True)
    pdf.set_x(115); pdf.set_font("Helvetica","B",11); pdf.cell(35,8,"Grand Total",border="T"); pdf.cell(45,8,rupiah(row["HARGA"]),border="T",align="R",ln=True)
    pdf.ln(8); pdf.set_font("Helvetica","B",11); pdf.set_fill_color(58,95,160); pdf.set_text_color(255,255,255); pdf.cell(95,8," METODE PEMBAYARAN",border=1,fill=True,ln=True)
    pdf.set_text_color(0,0,0); pdf.set_font("Helvetica","",10)
    pdf.multi_cell(95,7,clean_text("BCA  : 1831149782\na.n. Aceng Abdul Roup\n\nBRI  : 4062 0103 3487 530\na.n. Aceng Abdul Roup\n\nDANA : 081395440454\na.n. Aceng Abdul Roup"),border=1)
    pdf.ln(8); pdf.multi_cell(0,7,clean_text("Mohon kirimkan bukti transfer kepada admin JASUND.NET.\nAbaikan invoice ini apabila sudah melakukan pembayaran sebelumnya."))
    pdf.ln(15); pdf.set_x(125); pdf.cell(70,7,"Hormat kami,",ln=True,align="C"); pdf.ln(18); pdf.set_x(125); pdf.set_font("Helvetica","B",11); pdf.cell(70,7,"Admin JASUND.NET",ln=True,align="C")
    return bytes(pdf.output(dest="S"))

def export_excel_bytes(df):
    require_admin()
    out = BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as w: df.to_excel(w, index=False, sheet_name="Pelanggan")
    return out.getvalue()

st.markdown(f"<style>{Path(__file__).with_name('isp.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

WIFI_ICON = '<svg aria-hidden="true" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M3 11a20 20 0 0 1 26 0M8 16a13 13 0 0 1 16 0m-11 5a5 5 0 0 1 6 0"/><circle cx="16" cy="26" r="1" fill="currentColor"/></svg>'
ROUTER = '<svg class="isp-router" aria-hidden="true" viewBox="0 0 220 95"><defs><linearGradient id="router" x2="0" y2="1"><stop stop-color="#297ec2"/><stop offset="1" stop-color="#11283d"/></linearGradient></defs><g fill="none" stroke="#42cfe9" stroke-width="3" stroke-linecap="round"><path d="m35 70-8-52m161 52 8-53M86 24a36 36 0 0 1 48 0M94 32a24 24 0 0 1 32 0m-24 8a12 12 0 0 1 16 0"/></g><path d="M27 66h166l18 13v10H9V79z" fill="url(#router)" stroke="#42cfe9"/><path d="M82 83h8m11 0h8m11 0h8m11 0h8" stroke="#80e9f4" stroke-width="3" stroke-linecap="round"/></svg>'


def hero():
    st.markdown(f'<header class="isp-hero"><div><h1>JASUND.NET <span>V15 Enterprise ISP</span></h1>'
                f'<p>Internet Rumah &amp; Usaha</p></div>{ROUTER}</header>', unsafe_allow_html=True)
    if identity("admin"):
        next_day = tanggal_wib() + timedelta(days=1)
        st.caption(f"Hari ini WIB {tanggal_wib()} · Target tagihan H-1 tanggal {next_day.day} · Google Sheets")
    else:
        st.caption(f"Layanan Online · {tanggal_wib()} WIB")


def portal():
    st.subheader("Portal Pelanggan")
    accounts = secret("portal_password_hashes", {})
    if not accounts:
        st.info("Akses portal belum diaktifkan. Hubungi Admin untuk pendaftaran.")
        return
    customer = identity("portal")
    if not customer:
        login("portal", lambda user, password: verify(password, accounts.get(rapikan_wa(user), "")))
        return
    st.session_state.auth_portal["seen"] = monotonic()
    if st.button("Keluar Portal"):
        logout()
    try:
        records = open_book().sheet1.get_all_records()
        matches = [row for row in records if rapikan_wa(row.get("NO WA", "")) == rapikan_wa(customer)]
    except Exception:
        st.error("Portal tidak dapat memuat data saat ini.")
        return
    if len(matches) != 1:
        st.info("Akun belum dapat dipetakan. Hubungi Admin.")
        return
    row = normalize_main(matches).iloc[0]
    c1, c2, c3 = st.columns(3)
    c1.metric("Nama", row["NAMA"])
    c2.metric("Paket", row["PAKET"])
    c3.metric("Tagihan", rupiah(row["HARGA"]))
    st.write("Status", row["STATUS"])
    st.download_button("Unduh Invoice", buat_pdf(row), "Invoice_JASUNDNET.pdf", "application/pdf")
    tombol_link("Lapor Gangguan ke Admin", wa_link(ADMIN_WA, f"Saya {row['NAMA']} ingin melaporkan gangguan internet."))


def landing():
    st.markdown(f'<section class="isp-strip">{WIFI_ICON}<strong>Pasang WiFi JASUND.NET</strong>'
                '<span>Internet Cepat · Stabil · Ping Rendah</span></section>', unsafe_allow_html=True)
    try:
        packages = [p for p in read_packages(open_book()) if str(p["AKTIF"]).lower() in {"true", "1", "ya"}]
    except Exception:
        packages = []
    options = {p["ID"]: f'{p["NAMA"]} · {package_price(p, rupiah)}' for p in packages}
    if packages:
        cards = "".join(package_card(p, rupiah) for p in packages)
        st.markdown(f'<div class="isp-plans">{cards}</div>', unsafe_allow_html=True)
    else:
        options["konsultasi"] = "Konsultasi paket dengan Admin"
        st.caption("Tarif paket akan tampil setelah katalog diisi. Pendaftaran tetap bisa dilanjutkan melalui WhatsApp.")
    kiri, kanan = st.columns([1.06, 1], gap="small")
    with kiri, st.container(border=True, key="daftar-wifi"):
        st.subheader("📲 Daftar Pasang WiFi")
        with st.form("daftar_pasang"):
            nama = st.text_input("Nama", placeholder="Masukkan nama pelanggan")
            wa = st.text_input("Nomor WhatsApp", placeholder="Contoh: 0812-3456-7890")
            alamat = st.text_area("Alamat Lengkap", height=76, placeholder="Contoh: Jl. Raya No. 12, Cianjur")
            paket = st.selectbox("Pilih Paket", list(options), format_func=lambda key: options[key])
            ok = st.form_submit_button("Lanjut ke WhatsApp Admin", type="primary")
        if ok:
            if not nama or not wa or not alamat: st.error("Nama, nomor WA, dan alamat wajib diisi.")
            else:
                pesan = f"""Assalamualaikum Admin JASUND.NET.

Saya ingin memasang WiFi JASUND.NET.

Nama : {nama}
Nomor WA : {wa}
Alamat : {alamat}

Paket yang dipilih : {options[paket]}

Mohon informasi biaya pemasangan dan jadwal survei.

Terima kasih."""
                tombol_link("📲 KIRIM KE WHATSAPP ADMIN", wa_link(ADMIN_WA, pesan))

    with kanan, st.container(border=True, key="cek-wifi"):
        st.subheader("📍 Cek Jangkauan Area")
        with st.form("cek_area"):
            n = st.text_input("Nama", key="n_area")
            w = st.text_input("Nomor WhatsApp", key="w_area")
            a = st.text_area("Alamat / Patokan / Link Google Maps", key="a_area", height=76, placeholder="Contoh: Dekat Indomaret atau link Maps")
            cek = st.form_submit_button("Cek Jangkauan via WhatsApp", type="primary")
        if cek:
            if not n or not w or not a: st.error("Lengkapi data dulu.")
            else:
                pesan = f"""Assalamualaikum Admin JASUND.NET.

Saya ingin cek jangkauan area untuk pemasangan WiFi.

Nama : {n}
Nomor WA : {w}
Alamat / Lokasi : {a}

Mohon dicek apakah lokasi saya sudah terjangkau jaringan JASUND.NET.

Terima kasih."""
                tombol_link("📍 KIRIM CEK AREA", wa_link(ADMIN_WA, pesan))
    st.markdown('<section class="isp-reasons"><strong>Kenapa Memilih JASUND.NET?</strong><span>Internet Stabil</span>'
                '<span>Respons Cepat</span><span>Paket Fleksibel</span></section>', unsafe_allow_html=True)


public_menu = ["🌐 Halaman Depan", "🌐 Portal Pelanggan", "Login Admin"]
groups = {
    "Dashboard": ["🏠 Dashboard CEO"],
    "Pelanggan": ["➕ Tambah Pelanggan", "👥 Data Pelanggan", "✏️ Edit / Hapus"],
    "Billing & Pembayaran": ["📨 Invoice H-1", "💳 Pembayaran Masuk", "✅ Sudah Bayar", "📄 Invoice PDF"],
    "Keuangan": ["🎟️ Pemasukan Voucher", "💸 Pengeluaran", "📑 Laporan Bulanan", "📈 Export Excel"],
    "Notifikasi": ["🔔 Notification Center", "📣 WA Blast"],
    "Pengaturan": ["Pengaturan Paket Internet", "Pengaturan Akun Admin"],
    "Sistem": ["⚙️ Status Sistem"],
}

def clear_expired_sessions():
    for role in ("admin", "portal"):
        if f"auth_{role}" in st.session_state and identity(role) is None:
            st.session_state.clear()
            st.session_state["admin_login_notice" if role == "admin" else "portal_login_notice"] = True
            st.rerun()


@st.fragment(run_every="15s")
def session_watch():
    clear_expired_sessions()


clear_expired_sessions()
if identity("admin") or identity("portal"):
    session_watch()

st.sidebar.markdown(f'<div class="isp-logo">{WIFI_ICON}<b>JASUND.NET</b><small>V15 Enterprise ISP</small></div>', unsafe_allow_html=True)
admin_user = identity("admin")
if admin_user:
    st.session_state.auth_admin["seen"] = monotonic()
    if st.sidebar.button("Logout", use_container_width=True):
        logout()
    group = st.sidebar.radio("Bagian", ["Publik", *groups], index=1)
    menu = st.sidebar.radio("Menu", public_menu[:2] if group == "Publik" else groups[group], key=f"menu_{group}")
else:
    if st.session_state.pop("admin_login_notice", False):
        st.session_state["menu_public"] = "Login Admin"
        st.sidebar.info("Sesi Admin sudah berakhir. Silakan login kembali.")
    if st.session_state.pop("portal_login_notice", False):
        st.session_state["menu_public"] = "🌐 Portal Pelanggan"
    menu = st.sidebar.radio("Menu Publik", public_menu, key="menu_public")

hero()
if menu == "🌐 Halaman Depan":
    landing()
    st.stop()
if menu == "🌐 Portal Pelanggan":
    portal()
    st.stop()
if menu == "Login Admin":
    st.subheader("Login Admin")
    credentials = admin_credentials()
    if credentials:
        login("admin", lambda user, password: check_admin_login(credentials, user, password),
              revision=admin_revision(credentials))
    else:
        st.info("Login Admin belum dikonfigurasi. Isi ADMIN_USERNAME dan ADMIN_PASSWORD di Streamlit Secrets.")
    st.stop()

require_admin()
if menu == "Pengaturan Paket Internet":
    st.subheader("Pengaturan Paket Internet")
    manage_packages(spreadsheet(), waktu_wib(), rupiah)
    st.stop()
if menu == "Pengaturan Akun Admin":
    st.subheader("Pengaturan Akun Admin")
    st.write("Ubah username dan password melalui Streamlit Community Cloud, di App settings → Secrets.")
    st.code('ADMIN_USERNAME = "admin"\nADMIN_PASSWORD = "PasswordPilihanSaya"', language="toml")
    st.caption("Setelah perubahan diterapkan, semua sesi Admin lama berakhir.")
    st.stop()

# LOAD DATA
df = load_main()
df_log = load_log()
df_voucher = load_voucher()
df_pengeluaran = load_pengeluaran()
hari_ini = tanggal_wib(); besok = hari_ini + timedelta(days=1)

total = len(df)
aktif = len(df[df["STATUS AKUN"]=="Aktif"]) if total else 0
suspend = len(df[df["STATUS AKUN"]=="Suspend"]) if total else 0
vip = len(df[df["CATATAN"].astype(str).str.contains("VIP", case=False, na=False)]) if total else 0
lunas = len(df[df["STATUS"]=="Lunas"]) if total else 0
h1 = len(df[(df["JATUH TEMPO"]==besok.day)&(df["STATUS"]=="Belum Bayar")]) if total else 0
hari_ini_jt = len(df[(df["JATUH TEMPO"]==hari_ini.day)&(df["STATUS"]=="Belum Bayar")]) if total else 0
total_tagihan = int(df["HARGA"].sum()) if total else 0
sudah_lunas = int(df[df["STATUS"]=="Lunas"]["HARGA"].sum()) if total else 0
belum_masuk = int(df[df["STATUS"]!="Lunas"]["HARGA"].sum()) if total else 0
persen_lunas = round((lunas/total)*100) if total else 0
v_bulan = bulan_ini(df_voucher); p_bulan = bulan_ini(df_pengeluaran)
pendapatan_voucher = int(v_bulan["TOTAL SETOR"].sum()) if len(v_bulan) else 0
total_pengeluaran = int(p_bulan["JUMLAH"].sum()) if len(p_bulan) else 0
total_pendapatan = sudah_lunas + pendapatan_voucher
laba_bersih = total_pendapatan - total_pengeluaran
lunas_hari_ini_df = df[(df["STATUS"]=="Lunas") & (df["TANGGAL BAYAR"].astype(str)==str(hari_ini))]
omset_hari_ini = int(lunas_hari_ini_df["HARGA"].sum()) if len(lunas_hari_ini_df) else 0
notif_sukses = len(df_log[df_log["STATUS"].astype(str).str.upper().str.contains("SUKSES", na=False)]) if len(df_log) else 0
notif_gagal = len(df_log[df_log["STATUS"].astype(str).str.upper().str.contains("GAGAL", na=False)]) if len(df_log) else 0

if menu == "🏠 Dashboard CEO":
    st.subheader("Dashboard CEO")
    groups_kpi = [
        ("Pelanggan", [("Total Pelanggan", total), ("Aktif", aktif), ("VIP", vip), ("Suspend", suspend)]),
        ("Tagihan", [("Total Tagihan", rupiah(total_tagihan)), ("Uang Masuk", rupiah(sudah_lunas)),
                     ("Belum Masuk", rupiah(belum_masuk)), ("Persentase Lunas", f"{persen_lunas}%")]),
        ("Operasional", [("H-1 Besok", h1), ("Jatuh Tempo Hari Ini", hari_ini_jt),
                         ("Notifikasi Sukses", notif_sukses), ("Notifikasi Gagal", notif_gagal)]),
        ("Keuangan", [("Pendapatan Rumahan", rupiah(sudah_lunas)), ("Pendapatan Voucher", rupiah(pendapatan_voucher)),
                      ("Pengeluaran", rupiah(total_pengeluaran)), ("Laba Bersih", rupiah(laba_bersih))]),
    ]
    categories = []
    important = {"Total Pelanggan", "Uang Masuk", "Belum Masuk", "Laba Bersih"}
    for title, indicators in groups_kpi:
        entries = "".join(f'<div class="{"kpi-primary" if label in important else "kpi-secondary"}">'
                          f'<dt>{label}</dt><dd>{value}</dd></div>' for label, value in indicators)
        categories.append(f'<article><h3>{title}</h3><dl>{entries}</dl></article>')
    st.markdown(f'<section class="isp-kpi">{"".join(categories)}</section>', unsafe_allow_html=True)

    graphs, activity = st.tabs(["Grafik", "Aktivitas Pelanggan"])
    with graphs:
        def donut(series, label):
            data = series.value_counts().rename_axis(label).reset_index(name="Jumlah")
            color = alt.Scale(range=["#42cfe9", "#7946c8", "#159b68", "#f59e0b", "#ef4444"])
            return alt.Chart(data).mark_arc(innerRadius=43).encode(
                theta="Jumlah:Q", color=alt.Color(f"{label}:N", scale=color),
                tooltip=[alt.Tooltip(f"{label}:N"), alt.Tooltip("Jumlah:Q")],
            ).properties(height=150)

        g1, g2, g3 = st.columns(3)
        g1.markdown("**Sebaran Paket Internet**")
        g2.markdown("**Status Pembayaran**")
        if total:
            g1.altair_chart(donut(df["PAKET"], "Paket"), use_container_width=True)
            g2.altair_chart(donut(df["STATUS"], "Status"), use_container_width=True)
        else:
            g1.caption("Belum ada pelanggan.")
            g2.caption("Belum ada pembayaran.")
        g3.markdown("**Pendapatan dan Pengeluaran**")
        finance = pd.DataFrame({"Kategori": ["Rumahan", "Voucher", "Pengeluaran"],
                                "Nominal": [sudah_lunas, pendapatan_voucher, total_pengeluaran]})
        finance["Rupiah"] = finance["Nominal"].map(rupiah)
        chart = alt.Chart(finance).mark_bar(cornerRadiusEnd=4).encode(
            x="Nominal:Q", y=alt.Y("Kategori:N", title=None),
            color=alt.Color("Kategori:N", scale=alt.Scale(range=["#ef7e85", "#42cfe9", "#9277e4"]), legend=None),
            tooltip=["Kategori:N", "Rupiah:N"],
        ).properties(height=150)
        g3.altair_chart(chart, use_container_width=True)
    with activity:
        sets = {
            "Bayar Hari Ini": lunas_hari_ini_df,
            "Jatuh Tempo Besok": df[df["JATUH TEMPO"].eq(besok.day) & df["STATUS"].eq("Belum Bayar")],
            "Sudah Lunas": df[df["STATUS"].eq("Lunas")],
            "Belum Bayar": df[df["STATUS"].ne("Lunas")],
            "Notifikasi": df_log,
        }
        pilih = st.radio("Aktivitas", list(sets), horizontal=True)
        kolom = ["WAKTU", "JENIS", "NAMA", "STATUS"] if pilih == "Notifikasi" else [
            "NAMA", "PAKET", "HARGA", "JATUH TEMPO", "TANGGAL BAYAR", "STATUS"]
        rows = sets[pilih][kolom].copy()
        if "HARGA" in rows:
            rows["HARGA"] = rows["HARGA"].map(rupiah)
        q = st.text_input("Cari nama", key=f"activity_search_{pilih}")
        if q:
            rows = rows[rows["NAMA"].astype(str).str.contains(q, case=False, regex=False)]
        status = st.selectbox("Filter status", ["Semua", *sorted(rows["STATUS"].astype(str).unique())], key=f"activity_status_{pilih}")
        if status != "Semua":
            rows = rows[rows["STATUS"].eq(status)]
        page = st.number_input("Halaman", min_value=1, max_value=max(1, (len(rows) + 7) // 8), key=f"page_{pilih}_{len(rows)}")
        st.dataframe(rows.iloc[(page - 1) * 8:page * 8], height=320, hide_index=True, use_container_width=True)
        if st.button("Lihat Semua"):
            st.session_state["activity_all"] = pilih
        if st.session_state.get("activity_all") == pilih:
            st.dataframe(rows, hide_index=True, use_container_width=True)

elif menu == "➕ Tambah Pelanggan":
    st.subheader("➕ Tambah Pelanggan Baru")
    available = {p["ID"]: p for p in read_packages(spreadsheet())
                 if str(p["AKTIF"]).lower() in {"true", "1", "ya"}}
    selected = st.selectbox("Paket Katalog", list(available), index=None,
                            format_func=lambda key: available[key]["NAMA"], placeholder="Pilih paket atau isi manual")
    plan = available.get(selected, {})
    with st.form(f"tambah_{selected}"):
        nama=st.text_input("Nama Pelanggan"); wa=st.text_input("Nomor WhatsApp"); alamat=st.text_area("Alamat")
        paket=st.text_input("Nama Paket", value=str(plan.get("NAMA", "")))
        harga=st.number_input("Harga Bulanan", min_value=0, value=int(plan.get("HARGA") or 0), step=10000)
        jt=st.number_input("Tanggal Jatuh Tempo", min_value=1, max_value=31, step=1)
        cat=st.text_area("Catatan")
        simpan=st.form_submit_button("💾 SIMPAN PELANGGAN")
    if simpan:
        if not nama or not wa or not paket or harga<=0: st.error("Nama, WA, paket, dan harga wajib diisi.")
        else:
            baru = pd.DataFrame([{"NAMA":nama,"NO WA":rapikan_wa(wa),"ALAMAT":alamat,"PAKET":paket,"HARGA":int(harga),"JATUH TEMPO":int(jt),"STATUS":"Belum Bayar","TANGGAL BAYAR":"","STATUS AKUN":"Aktif","NO INVOICE":"","PERIODE":bulan_tahun(),"METODE BAYAR":"","CATATAN":cat}])
            save_main(pd.concat([df,baru], ignore_index=True))
            tambah_log("TAMBAH_PELANGGAN", nama, wa, "SUKSES", "Pelanggan baru")
            st.success("Pelanggan berhasil ditambahkan."); st.rerun()

elif menu == "👥 Data Pelanggan":
    st.subheader("👥 Data Pelanggan")
    q=st.text_input("Cari pelanggan")
    show=df.copy()
    if q: show=show[show.astype(str).apply(lambda r: r.str.contains(q, case=False).any(), axis=1)]
    st.dataframe(show, use_container_width=True)

elif menu == "✏️ Edit / Hapus":
    st.subheader("✏️ Edit / Hapus")
    if total==0: st.warning("Belum ada pelanggan.")
    else:
        pilih=st.selectbox("Pilih Pelanggan", df["NAMA"].astype(str).tolist())
        idx=df[df["NAMA"].astype(str)==pilih].index[0]
        nama=st.text_input("Nama", value=str(df.loc[idx,"NAMA"])); wa=st.text_input("WA", value=str(df.loc[idx,"NO WA"]))
        alamat=st.text_area("Alamat", value=str(df.loc[idx,"ALAMAT"]))
        paket=st.text_input("Paket", value=str(df.loc[idx,"PAKET"]))
        harga=st.number_input("Harga", min_value=0, value=int(df.loc[idx,"HARGA"]), step=10000)
        jt=st.number_input("Jatuh Tempo", min_value=1,max_value=31,value=int(df.loc[idx,"JATUH TEMPO"]))
        status=st.selectbox("Status Bayar", ["Belum Bayar","Menunggu Verifikasi","Lunas"], index=["Belum Bayar","Menunggu Verifikasi","Lunas"].index(str(df.loc[idx,"STATUS"])) if str(df.loc[idx,"STATUS"]) in ["Belum Bayar","Menunggu Verifikasi","Lunas"] else 0)
        akun=st.selectbox("Status Akun", ["Aktif","Menunggak","Suspend"], index=["Aktif","Menunggak","Suspend"].index(str(df.loc[idx,"STATUS AKUN"])) if str(df.loc[idx,"STATUS AKUN"]) in ["Aktif","Menunggak","Suspend"] else 0)
        cat=st.text_area("Catatan", value=str(df.loc[idx,"CATATAN"]))
        c1,c2=st.columns(2)
        with c1:
            if st.button("💾 UPDATE"):
                df.at[idx,"NAMA"]=nama; df.at[idx,"NO WA"]=rapikan_wa(wa); df.at[idx,"ALAMAT"]=alamat; df.at[idx,"PAKET"]=paket; df.at[idx,"HARGA"]=int(harga); df.at[idx,"JATUH TEMPO"]=int(jt); df.at[idx,"STATUS"]=status; df.at[idx,"STATUS AKUN"]=akun; df.at[idx,"CATATAN"]=cat
                if status=="Lunas":
                    df.at[idx,"TANGGAL BAYAR"]=str(hari_ini)
                    if not df.at[idx,"NO INVOICE"]: df.at[idx,"NO INVOICE"]=buat_invoice_no(df.loc[idx])
                save_main(df); tambah_log("UPDATE", nama, wa, "SUKSES", f"{status}/{akun}"); st.success("Updated"); st.rerun()
        with c2:
            yakin=st.checkbox("Yakin hapus")
            if st.button("🗑️ HAPUS") and yakin:
                save_main(df.drop(idx).reset_index(drop=True)); tambah_log("HAPUS", pilih, "", "SUKSES", "Dihapus"); st.success("Dihapus"); st.rerun()

elif menu == "📨 Invoice H-1":
    st.subheader("📨 Invoice H-1")
    calon=df[(df["JATUH TEMPO"]==besok.day)&(df["STATUS"]=="Belum Bayar")]
    if len(calon)==0: st.success("Tidak ada pelanggan H-1.")
    for i,row in calon.iterrows():
        no=rapikan_wa(row["NO WA"]); pesan=pesan_invoice(row)
        st.markdown("---"); st.write(row["NAMA"], rupiah(row["HARGA"]), no); st.text_area("Preview", pesan, height=240, key=f"p{i}")
        tombol_link("💬 Kirim Manual WhatsApp", wa_link(no, pesan))
        if st.button(f"🚀 Kirim Fonnte {row['NAMA']}", key=f"k{i}"):
            try:
                h=kirim_fonnte(no,pesan); tambah_log("INVOICE_MANUAL",row["NAMA"],no,"SUKSES" if h.status_code==200 else "GAGAL",h.text); st.write(h.text)
            except Exception as e: st.error(e)

elif menu == "💳 Pembayaran Masuk":
    st.subheader("💳 Pembayaran Masuk")
    if total:
        pilih=st.selectbox("Pilih Pelanggan", df["NAMA"].astype(str).tolist())
        idx=df[df["NAMA"].astype(str)==pilih].index[0]
        metode=st.selectbox("Metode", ["BCA","BRI","DANA","Tunai","Lainnya"])
        cat=st.text_area("Catatan Pembayaran", value=str(df.loc[idx,"CATATAN"]))
        st.write("Tagihan:", rupiah(df.loc[idx,"HARGA"]))
        if st.button("✅ KONFIRMASI LUNAS"):
            # Update data di memori dulu
            if not df.at[idx,"NO INVOICE"]: df.at[idx,"NO INVOICE"]=buat_invoice_no(df.loc[idx])
            df.at[idx,"STATUS"]="Lunas"; df.at[idx,"STATUS AKUN"]="Aktif"; df.at[idx,"TANGGAL BAYAR"]=str(hari_ini); df.at[idx,"METODE BAYAR"]=metode; df.at[idx,"CATATAN"]=cat
            
            # Kirim notifikasi dulu (WA & Telegram)
            try:
                pesan = pesan_lunas(df.loc[idx])
                h = kirim_fonnte(rapikan_wa(df.loc[idx,"NO WA"]), pesan)
                tambah_log("KONFIRMASI_LUNAS", df.loc[idx,"NAMA"], df.loc[idx,"NO WA"], "SUKSES" if h.status_code==200 else "GAGAL", h.text)
                kirim_telegram(f"✅ LUNAS: {df.loc[idx]['NAMA']} - {rupiah(df.loc[idx]['HARGA'])}")
            except Exception as e: 
                tambah_log("KONFIRMASI_LUNAS", df.loc[idx,"NAMA"], df.loc[idx,"NO WA"], "GAGAL", str(e))
            
            # Baru simpan ke Google Sheets
            save_main(df)
            st.success("Status lunas disimpan & notifikasi dikirim."); st.rerun()
elif menu == "✅ Sudah Bayar":
    st.subheader("✅ Pelanggan Sudah Bayar")
    lunas_df=df[df["STATUS"]=="Lunas"]
    c1,c2,c3=st.columns(3); c1.metric("Jumlah Lunas", len(lunas_df)); c2.metric("Uang Masuk", rupiah(sudah_lunas)); c3.metric("% Lunas", f"{persen_lunas}%")
    st.dataframe(lunas_df, use_container_width=True)

elif menu == "🎟️ Pemasukan Voucher":
    st.subheader("🎟️ Pemasukan Voucher")
    with st.form("voucher"):
        t=st.date_input("Tanggal", value=hari_ini); penyetor=st.text_input("Penyetor", value="Aceng Abdul Roup"); totalv=st.number_input("Total Setor", min_value=0, step=10000); cat=st.text_area("Catatan"); ok=st.form_submit_button("💾 SIMPAN")
    if ok:
        if totalv<=0: st.error("Total setor harus lebih dari 0.")
        else:
            baru=pd.DataFrame([{"TANGGAL":str(t),"PENYETOR":penyetor,"TOTAL SETOR":int(totalv),"CATATAN":cat}])
            save_voucher(pd.concat([df_voucher,baru], ignore_index=True)); tambah_log("PEMASUKAN_VOUCHER", penyetor, "-", "SUKSES", rupiah(totalv)); st.success("Disimpan"); st.rerun()
    st.metric("Voucher Bulan Ini", rupiah(pendapatan_voucher)); st.dataframe(df_voucher, use_container_width=True)

elif menu == "💸 Pengeluaran":
    st.subheader("💸 Pengeluaran")
    with st.form("pengeluaran"):
        t=st.date_input("Tanggal", value=hari_ini); kategori=st.selectbox("Kategori", ["Bandwidth","Listrik","Peralatan","Transport","Gaji","Sewa","Lain-lain"]); ket=st.text_area("Keterangan"); j=st.number_input("Jumlah", min_value=0, step=10000); ok=st.form_submit_button("💾 SIMPAN")
    if ok:
        if j<=0: st.error("Jumlah harus lebih dari 0.")
        else:
            baru=pd.DataFrame([{"TANGGAL":str(t),"KATEGORI":kategori,"KETERANGAN":ket,"JUMLAH":int(j)}])
            save_pengeluaran(pd.concat([df_pengeluaran,baru], ignore_index=True)); tambah_log("PENGELUARAN", kategori, "-", "SUKSES", rupiah(j)); st.success("Disimpan"); st.rerun()
    st.metric("Pengeluaran Bulan Ini", rupiah(total_pengeluaran)); st.dataframe(df_pengeluaran, use_container_width=True)

elif menu == "📄 Invoice PDF":
    st.subheader("📄 Invoice PDF")
    if total:
        pilih=st.selectbox("Pilih Pelanggan", df["NAMA"].astype(str).tolist())
        row=df[df["NAMA"].astype(str)==pilih].iloc[0]
        st.write(row["NAMA"], rupiah(row["HARGA"]), row["STATUS"])
        st.download_button("⬇️ DOWNLOAD INVOICE PDF", data=buat_pdf(row), file_name=f"Invoice_JASUNDNET_{row['NAMA']}.pdf", mime="application/pdf")

elif menu == "🔔 Notification Center":
    st.subheader("🔔 Notification Center")
    st.metric("Total Log", len(df_log))
    st.dataframe(df_log.tail(200).sort_index(ascending=False), use_container_width=True)
    if st.button("🧪 TEST TELEGRAM"):
        try:
            h=kirim_telegram("📡 Test Telegram JASUND.NET V15 berhasil."); tambah_log("TEST_TELEGRAM","ADMIN",TELEGRAM_CHAT_ID,"SUKSES" if h.status_code==200 else "GAGAL",h.text); st.write(h.text)
        except Exception as e: st.error(e)

elif menu == "📣 WA Blast":
    st.subheader("📣 WA Blast")
    target=st.selectbox("Target", ["Semua","Belum Bayar","Lunas"])
    pesan=st.text_area("Pesan")
    target_df = df if target=="Semua" else df[df["STATUS"]==target]
    st.write("Target:", len(target_df))
    if st.button("🚀 KIRIM BLAST") and pesan:
        s=g=0
        for _,r in target_df.iterrows():
            try:
                h=kirim_fonnte(rapikan_wa(r["NO WA"]), pesan)
                if h.status_code==200: s+=1; status="SUKSES"
                else: g+=1; status="GAGAL"
                tambah_log("WA_BLAST",r["NAMA"],r["NO WA"],status,h.text)
            except Exception as e: g+=1; tambah_log("WA_BLAST",r["NAMA"],r["NO WA"],"GAGAL",str(e))
        st.success(f"Selesai. Berhasil {s}, Gagal {g}")

elif menu == "📈 Export Excel":
    st.subheader("📈 Export")
    st.download_button("Download Excel Pelanggan", export_excel_bytes(df), f"JASUNDNET_DATA_{hari_ini}.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.download_button("Download CSV Pelanggan", df.to_csv(index=False).encode("utf-8"), f"JASUNDNET_DATA_{hari_ini}.csv", "text/csv")

elif menu == "📑 Laporan Bulanan":
    st.subheader("📑 Laporan Bulanan")
    st.write("Pendapatan Rumahan:", rupiah(sudah_lunas))
    st.write("Pendapatan Voucher:", rupiah(pendapatan_voucher))
    st.write("Total Pendapatan:", rupiah(total_pendapatan))
    st.write("Pengeluaran:", rupiah(total_pengeluaran))
    st.write("Laba Bersih:", rupiah(laba_bersih))

elif menu == "⚙️ Status Sistem":
    st.subheader("⚙️ Status Sistem")
    st.markdown(f"""<div class="clean-box">
    ✅ Versi: JASUND.NET V15 ENTERPRISE ISP<br>
    ✅ Database: Google Sheets<br>
    ✅ Landing Page Pasang WiFi: Aktif<br>
    ✅ Pemasukan Voucher: Aktif<br>
    ✅ Pengeluaran: Aktif<br>
    ✅ Laba Bersih: Aktif<br>
    ✅ Auto Billing H-1: Aktif<br>
    ✅ WhatsApp Fonnte: Aktif<br>
    ✅ Telegram Admin: Aktif<br>
    </div>""", unsafe_allow_html=True)
