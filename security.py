import re
from hashlib import sha256
from hmac import compare_digest

from admin_account_store import Account, AccountStoreError, FirestoreAccountStore
from time import monotonic
from threading import Lock

import bcrypt
import streamlit as st

TIMEOUT = 30 * 60
MAX_ATTEMPTS = 5
LOCKOUT = 5 * 60
HASH = re.compile(r"^\$2[aby]\$(?:1[0-4])\$[./A-Za-z0-9]{53}$")


def secret(key, default=""):
    try:
        return st.secrets.get(key, default)
    except FileNotFoundError:
        return default


def configured_hash(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def verify(password, digest):
    encoded = password.encode("utf-8")
    if not (0 < len(encoded) <= 72 and configured_hash(digest)):
        return False
    try:
        return bcrypt.checkpw(encoded, digest.encode("ascii"))
    except ValueError:
        return False


def account_store():
    project = secret("ADMIN_ACCOUNT_FIRESTORE_PROJECT")
    return FirestoreAccountStore(project) if project else None


def initial_account():
    name = secret("ADMIN_USERNAME", "admin")
    digest = secret("ADMIN_PASSWORD_HASH")
    if not name or not configured_hash(digest):
        return None
    revision = sha256(f"{name}:{digest}".encode()).hexdigest()
    return Account(name, digest, revision)


def current_account():
    store = account_store()
    if store is None:
        return initial_account()
    account = store.read()
    if account is None and secret("ADMIN_ACCOUNT_BOOTSTRAP", False) is True:
        initial = initial_account()
        if initial is not None:
            store.write(initial.username, initial.digest)
            account = store.read()
    if account is not None and (not account.username or not configured_hash(account.digest)):
        raise AccountStoreError("Invalid administrator record")
    return account


def valid_admin_session(account):
    session = st.session_state.get("auth_admin")
    return bool(account and session and session.get("revision") == account.revision
                and session.get("identity") == account.username)


def revoke_if_changed():
    if identity("admin") is None:
        return
    try:
        valid = valid_admin_session(current_account())
    except AccountStoreError:
        valid = False
    if not valid:
        st.session_state.clear()
        st.session_state["admin_login_notice"] = True
        st.rerun()


def check_admin_login(account, username, password):
    matches_password = verify(password, account.digest)
    return matches_password and compare_digest(username.encode(), account.username.encode())


password_strength = st.components.v2.component(
    "isp_admin_password_strength",
    html='<div class="strength"><progress aria-label="Kekuatan password" max="3" value="0"></progress>'
         '<span aria-live="polite">Kekuatan password: Belum diisi</span></div>',
    css="""
    .strength {display:grid;gap:.35rem;color:#a6b7ca;font-size:.8rem}
    progress {width:100%;height:.5rem;accent-color:#42cfe9}
    """,
    js="""
    export default function ({ parentElement }) {
        const meter = parentElement.querySelector("progress");
        const label = parentElement.querySelector("span");
        const doc = parentElement.ownerDocument;
        const selector = ".st-key-admin_new_password input";
        function update() {
            const value = doc.querySelector(selector)?.value ?? "";
            const diversity = [/[a-z]/, /[A-Z]/, /[0-9]/, /[^A-Za-z0-9]/]
                .filter(pattern => pattern.test(value)).length;
            const size = [...value].length;
            const score = size >= 16 && diversity >= 3 ? 3 : size >= 12 ? 2 : size ? 1 : 0;
            meter.value = score;
            label.textContent = "Kekuatan password: " + ["Belum diisi", "Lemah", "Sedang", "Kuat"][score];
        }
        const onInput = event => {
            if (event.target.matches?.(selector)) update();
        };
        doc.addEventListener("input", onInput);
        update();
        return () => doc.removeEventListener("input", onInput);
    }
    """,
)


def account_settings():
    require_admin()
    st.subheader("Pengaturan Akun Admin")
    try:
        store = account_store()
        account = current_account()
    except AccountStoreError:
        st.error("Penyimpanan akun sedang tidak dapat diakses.")
        return
    if store is None:
        st.info("Penyimpanan akun permanen belum diaktifkan. Hubungi pemilik deployment untuk konfigurasi awal Firestore.")
        return
    if not valid_admin_session(account):
        logout()
    with st.container(border=True, key="pengaturan-akun"):
        st.caption("Konfirmasi dengan password lama. Setelah disimpan, semua sesi Admin harus login ulang.")
        with st.form("admin_account_preferences", clear_on_submit=True):
            username = st.text_input("Username Baru", value=account.username, max_chars=32)
            previous = st.text_input("Password Lama", type="password", max_chars=72)
            new = st.text_input("Password Baru", type="password", max_chars=72, key="admin_new_password",
                                help="Minimal 12 karakter dan maksimal 72 byte. Biarkan kosong untuk hanya mengganti username.")
            confirm = st.text_input("Konfirmasi Password Baru", type="password", max_chars=72)
            password_strength(key="admin_strength")
            save = st.form_submit_button("Simpan Perubahan", type="primary")
        if not save:
            return
        username = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{3,32}", username):
            st.error("Username harus 3Ã¢â‚¬â€œ32 karakter. Gunakan huruf, angka, titik, garis bawah, atau tanda hubung.")
            return
        if new != confirm or (new and (len(new) < 12 or len(new.encode()) > 72)):
            st.error("Password baru dan konfirmasi harus sama, minimal 12 karakter dan maksimal 72 byte.")
            return
        if not new and username == account.username:
            st.info("Belum ada perubahan.")
            return
        if not admin_attempt(lambda _user, password: verify(password, account.digest),
                             account.username, previous, monotonic()):
            st.error("Password lama salah atau percobaan sedang dibatasi.")
            return
        if new and compare_digest(previous.encode(), new.encode()):
            st.error("Gunakan password yang berbeda dari password lama.")
            return
        digest = bcrypt.hashpw(new.encode(), bcrypt.gensalt(rounds=12)).decode() if new else account.digest
        try:
            if not store.write(username, digest, previous=account):
                st.error("Akun sudah berubah dari sesi lain. Muat ulang dan masuk kembali.")
                return
        except AccountStoreError:
            st.error("Perubahan belum dapat dikonfirmasi. Muat ulang dan periksa akun sebelum mencoba lagi.")
            return
        st.session_state.clear()
        st.session_state["admin_login_notice"] = True
        st.rerun()


def identity(role):
    session = st.session_state.get(f"auth_{role}")
    if session and monotonic() - session["seen"] < TIMEOUT:
        return session["identity"]
    st.session_state.pop(f"auth_{role}", None)
    return None


def require_admin():
    if identity("admin") is None:
        st.error("Sesi Admin berakhir. Silakan masuk kembali.")
        st.stop()


def logout():
    st.session_state.clear()
    st.rerun()


@st.cache_resource
def admin_limiter():
    return {"count": 0, "until": 0, "lock": Lock()}


def admin_attempt(check, user, password, now):
    state = admin_limiter()
    with state["lock"]:
        if state["until"] > now:
            return False
        if check(user, password):
            state["count"] = 0
            return True
        state["count"] += 1
        if state["count"] >= MAX_ATTEMPTS:
            state.update(count=0, until=now + LOCKOUT)
        return False


def login(role, check, revision=None):
    attempts = f"attempts_{role}"
    locked = f"locked_{role}"
    now = monotonic()
    if st.session_state.get(locked, 0) > now:
        st.warning("Terlalu banyak percobaan. Coba lagi setelah 5 menit.")
        return
    with st.form(f"login_{role}", clear_on_submit=True):
        user = st.text_input("Username" if role == "admin" else "Nomor WhatsApp")
        password = st.text_input("Password", type="password", max_chars=72)
        submit = st.form_submit_button("Masuk", type="primary")
    if not submit:
        return
    user = user.strip()
    accepted = admin_attempt(check, user, password, now) if role == "admin" else check(user, password)
    if accepted:
        st.session_state.pop(attempts, None)
        st.session_state.pop(locked, None)
        st.session_state[f"auth_{role}"] = {"identity": user, "seen": now, "revision": revision}
        st.rerun()
    count = st.session_state.get(attempts, 0) + 1
    st.session_state[attempts] = count % MAX_ATTEMPTS
    if count >= MAX_ATTEMPTS:
        st.session_state[locked] = now + LOCKOUT
    st.error("Data login tidak cocok.")
