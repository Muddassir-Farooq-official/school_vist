"""Messages (Phase 3b): who a notice reaches, unread and read, absences and fee reminders, push devices and the encryption."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import update

from tests.conftest import sign_in
from tests.test_fees import _admit


async def _parent_login(username: str):
    from app.auth.models import User
    from app.core.db import SessionLocal
    from app.core.security import hash_password
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.username == username).values(password_hash=hash_password("Start#2026x"), must_change_password=False))
        await s.commit()


@pytest.fixture
def sent(monkeypatch):
    """Push devices are not really called: what would be sent is kept here."""
    import app.messages.service as ms
    out: list = []
    monkeypatch.setattr(ms, "_send_all", lambda devices, data, pem, pub: (out.append((devices, data)) or (len(devices), [])))
    return out


async def test_notices_reach_the_right_parents(client, school, make_user, sent):
    pg, c1 = school["places"][("Main", "Playgroup")], school["places"][("Main", "Class 1")]
    await _admit(client, pg)                                                                     # family A, parent 03001112223
    await _admit(client, c1, name="Bilal Shah", b_form="17301-1234567-5", cnic="17301-7654321-9", mobile="0300-9998887", previous_school="City School")
    r = await client.post("/api/v1/messages", json={"title": "Playgroup trip on Friday", "body": "Bring a lunch box.", "audience": "SECTION", "target_id": pg})
    assert r.status_code == 201 and r.json()["people"] == 1
    await client.post("/api/v1/messages", json={"title": "School closed Monday", "audience": "SCHOOL", "to_staff": True})
    assert (await client.post("/api/v1/messages", json={"title": "Staff only", "audience": "SECTION", "target_id": pg, "to_parents": False, "to_staff": True})).status_code == 422
    fam = await client.post("/api/v1/messages", json={"title": "Please meet the principal", "audience": "FAMILY", "admission_no": "2026-002"})
    assert fam.status_code == 201
    await client.post("/api/v1/auth/logout")
    await _parent_login("03001112223")
    await sign_in(client, "03001112223")
    box = (await client.get("/api/v1/messages")).json()
    assert [n["title"] for n in box["items"]] == ["School closed Monday", "Playgroup trip on Friday"] and box["unread"] == 2
    await client.post("/api/v1/messages/read", json={"ids": [box["items"][0]["id"]]})
    assert (await client.get("/api/v1/messages/unread")).json() == {"unread": 1}
    assert (await client.post("/api/v1/messages", json={"title": "x x x", "audience": "SCHOOL"})).status_code == 403
    # a teacher sees the staff notice, not the section's parents' one
    await client.post("/api/v1/auth/logout")
    await make_user(username="EMP-0003", roles=("TEACHER",))
    await sign_in(client, "EMP-0003")
    assert [n["title"] for n in (await client.get("/api/v1/messages")).json()["items"]] == ["School closed Monday"]


async def test_absent_today_and_fee_reminders_tell_the_family(client, school, monkeypatch, sent):
    import app.attendance.router as ar
    import app.fees.challans as ch
    import app.fees.payments as pm
    import app.students.router as sr
    for m, n in ((ar, "school_today"), (ch, "school_today"), (pm, "school_today"), (sr, "today")):
        monkeypatch.setattr(m, n, lambda: date(2026, 12, 14))
    from tests.test_challans import _school_with_fees
    await _school_with_fees(client, school)
    pg = school["places"][("Main", "Playgroup")]
    a = await _admit(client, pg, dob="2019-01-01")
    b = await _admit(client, pg, name="Sara Raza", b_form="17301-1234567-2", dob="2020-06-01")
    await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-14", "marks": {b["id"]: "A"}})
    await client.put(f"/api/v1/attendance/sections/{pg}", json={"on": "2026-12-14", "marks": {b["id"]: "A"}})       # saved again: told once
    await client.post("/api/v1/fees/challans/make", json={"month": "2026-12"})
    for m, n in ((ar, "school_today"), (ch, "school_today"), (pm, "school_today"), (sr, "today")):
        monkeypatch.setattr(m, n, lambda: date(2026, 12, 23))      # the challans (made on the 14th) were due on the 21st
    r = (await client.post("/api/v1/messages/fee-reminders", json={})).json()
    assert r["families"] == 1                                                                   # brother and sister: one reminder
    await client.post("/api/v1/auth/logout")
    await _parent_login("03001112223")
    await sign_in(client, "03001112223")
    items = (await client.get("/api/v1/messages")).json()["items"]
    kinds = [(n["kind"], n["title"]) for n in items]
    assert kinds == [("FEE", "Fee reminder: Rs 9,500 is due"), ("ABSENT", "Sara Raza is absent today")]
    assert "Ali Raza" in items[0]["body"] and "Sara Raza" in items[0]["body"]
    assert a["id"]


async def test_push_devices_get_the_notice(client, school, sent):
    pg = school["places"][("Main", "Playgroup")]
    await _admit(client, pg)
    await client.post("/api/v1/auth/logout")
    await _parent_login("03001112223")
    await sign_in(client, "03001112223")
    key = (await client.get("/api/v1/messages/push-key")).json()["key"]
    assert len(key) > 80
    from app.messages import webpush
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    phone = ec.generate_private_key(ec.SECP256R1())
    p256 = webpush.b64u(phone.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
    dev = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "p256dh": p256, "auth": webpush.b64u(b"0123456789abcdef")}
    assert (await client.post("/api/v1/messages/devices", json=dev)).status_code == 200
    assert (await client.post("/api/v1/messages/devices/test")).json() == {"devices": 1}
    await client.post("/api/v1/auth/logout")
    await sign_in(client, "admin")
    r = (await client.post("/api/v1/messages", json={"title": "Sports day", "audience": "SCHOOL"})).json()
    assert r["pushed"] == 1
    import asyncio
    await asyncio.sleep(0.05)
    assert sent and sent[-1][0][0][0] == dev["endpoint"] and b"Sports day" in sent[-1][1]


def test_webpush_encryption_can_be_read_by_the_device():
    """RFC 8291: what the server encrypts, the browser (holding the private key and auth secret) can decrypt."""
    import os
    import struct

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    from app.messages import webpush as wp
    ua = ec.generate_private_key(ec.SECP256R1())
    ua_pub = ua.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth = os.urandom(16)
    blob = wp.encrypt(b'{"title":"Hi"}', wp.b64u(ua_pub), wp.b64u(auth))
    salt, rs, idlen = blob[:16], struct.unpack("!I", blob[16:20])[0], blob[20]
    as_pub, ct = blob[21:21 + idlen], blob[21 + idlen:]
    assert rs == 4096 and idlen == 65
    shared = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    ikm = wp._hmac(wp._hmac(auth, shared), b"WebPush: info\x00" + ua_pub + as_pub + b"\x01")
    prk = wp._hmac(salt, ikm)
    cek, nonce = wp._hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16], wp._hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    assert AESGCM(cek).decrypt(nonce, ct, None) == b'{"title":"Hi"}\x02'
    pem, pub = wp.new_keys()
    h = wp.headers("https://fcm.googleapis.com/fcm/send/x", pem, pub)
    assert h["Authorization"].startswith("vapid t=") and h["Content-Encoding"] == "aes128gcm"
