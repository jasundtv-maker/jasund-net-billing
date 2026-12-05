"""Private Firestore storage for the single administrator account."""
from dataclasses import dataclass
from uuid import uuid4
import re

from google.auth.transport.requests import AuthorizedSession
from google.oauth2.service_account import Credentials
import streamlit as st


class AccountStoreError(Exception):
    pass


@dataclass(frozen=True)
class Account:
    username: str
    digest: str
    revision: str
    update_time: str = ""


@st.cache_resource
def firestore_session():
    credential = Credentials.from_service_account_info(
        dict(st.secrets["admin_firestore_service_account"]),
        scopes=["https://www.googleapis.com/auth/datastore"],
    )
    return AuthorizedSession(credential)


class FirestoreAccountStore:
    def __init__(self, project):
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,62}", project):
            raise AccountStoreError("Invalid project configuration")
        self.url = (
            f"https://firestore.googleapis.com/v1/projects/{project}"
            "/databases/(default)/documents/jasund_private/admin"
        )

    def request(self, method, **kwargs):
        try:
            return firestore_session().request(method, self.url, timeout=8, **kwargs)
        except Exception as exc:
            raise AccountStoreError("Account store unavailable") from exc

    def read(self):
        response = self.request("GET")
        if response.status_code == 404:
            return None
        if not response.ok:
            raise AccountStoreError("Account store unavailable")
        try:
            doc = response.json()
            fields = doc["fields"]
            return Account(
                fields["username"]["stringValue"],
                fields["passwordHash"]["stringValue"],
                fields["revision"]["stringValue"],
                doc["updateTime"],
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise AccountStoreError("Invalid administrator record") from exc

    def write(self, username, digest, previous=None):
        revision = uuid4().hex
        params = (
            {"currentDocument.updateTime": previous.update_time}
            if previous else {"currentDocument.exists": "false"}
        )
        fields = {
            "username": {"stringValue": username},
            "passwordHash": {"stringValue": digest},
            "revision": {"stringValue": revision},
        }
        response = self.request("PATCH", params=params, json={"fields": fields})
        if response.status_code in (409, 412) or (
            response.status_code == 400 and response.json().get("error", {}).get("status") == "FAILED_PRECONDITION"
        ):
            return False
        if not response.ok:
            raise AccountStoreError("Administrator record could not be saved")
        return True
