"""
Envoie une notification aux navigateurs abonnés (Web Push : RFC 8030, 8291 et 8292). Lancé par superviseur.py avec le Python
de psa_car_controller, le seul des deux à avoir `cryptography` et `requests`.

  pousser.py cle      → {"cle": clé privée, "publique": clé publique}
  pousser.py envoyer  ← {"cle", "abonnements": [...], "message": {...}}  → {"codes": [201, 410, 0, ...]}   0 : injoignable

Le texte est chiffré pour le seul navigateur destinataire : Google, Mozilla ou Apple le transportent sans pouvoir le lire.
"""
import base64
import json
import os
import sys
import time
from urllib.parse import urlparse

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

CONTACT = "mailto:webpush@example.com"       # le protocole en demande un ; aucune adresse personnelle n'est donnée
DUREE = 600                                  # secondes : un téléphone éteint ne reçoit pas une alerte périmée


def b64(o):
    return base64.urlsafe_b64encode(o).rstrip(b"=").decode()


def debase(t):
    return base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))


def point(cle):
    return cle.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def privee(texte):
    return ec.derive_private_key(int.from_bytes(debase(texte), "big"), ec.SECP256R1())


def nouvelle():
    c = ec.generate_private_key(ec.SECP256R1())
    return {"cle": b64(c.private_numbers().private_value.to_bytes(32, "big")), "publique": b64(point(c))}


def deriver(sel, secret, info, n):
    return HKDF(hashes.SHA256(), n, sel, info).derive(secret)


def chiffrer(clair, p256dh, auth, ephemere=None, sel=None):
    """aes128gcm, un seul bloc (RFC 8188 et 8291)."""
    ephemere, sel = ephemere or ec.generate_private_key(ec.SECP256R1()), sel or os.urandom(16)
    lui, moi = debase(p256dh), point(ephemere)
    commun = ephemere.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), lui))
    ikm = deriver(debase(auth), commun, b"WebPush: info\0" + lui + moi, 32)
    cle, nonce = deriver(sel, ikm, b"Content-Encoding: aes128gcm\0", 16), deriver(sel, ikm, b"Content-Encoding: nonce\0", 12)
    return sel + (4096).to_bytes(4, "big") + bytes([len(moi)]) + moi + AESGCM(cle).encrypt(nonce, clair + b"\x02", None)


def signer(cle, adresse, t=None):
    """L'en-tête Authorization (VAPID) : prouve au service que c'est bien ce serveur que l'appareil a autorisé."""
    u = urlparse(adresse)
    corps = ".".join(b64(json.dumps(x, separators=(",", ":")).encode()) for x in (
        {"typ": "JWT", "alg": "ES256"}, {"aud": f"{u.scheme}://{u.netloc}", "exp": int(t or time.time()) + 12 * 3600, "sub": CONTACT}))
    r, s = decode_dss_signature(cle.sign(corps.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={corps}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={b64(point(cle))}"


def envoyer(x):
    import requests
    cle, clair, codes = privee(x["cle"]), json.dumps(x["message"], ensure_ascii=False).encode(), []
    for a in x["abonnements"]:
        try:
            r = requests.post(a["endpoint"], data=chiffrer(clair, a["p256dh"], a["auth"]), timeout=10, allow_redirects=False, headers={
                "Authorization": signer(cle, a["endpoint"]), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                "TTL": str(DUREE), "Urgency": "high", "Topic": "recharge", "User-Agent": "webpush"})
            codes.append(r.status_code)
        except (requests.RequestException, ValueError):
            codes.append(0)
    return {"codes": codes}


if __name__ == "__main__":
    print(json.dumps(nouvelle() if sys.argv[1] == "cle" else envoyer(json.load(sys.stdin))))
