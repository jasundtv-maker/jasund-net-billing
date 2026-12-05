import re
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
    return 0 < len(encoded) <= 72 and configured_hash(digest) and bcrypt.checkpw(encoded, digest.encode("ascii"))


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


def login(role, check):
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
        st.session_state[f"auth_{role}"] = {"identity": user, "seen": now}
        st.rerun()
    count = st.session_state.get(attempts, 0) + 1
    st.session_state[attempts] = count % MAX_ATTEMPTS
    if count >= MAX_ATTEMPTS:
        st.session_state[locked] = now + LOCKOUT
    st.error("Data login tidak cocok.")
