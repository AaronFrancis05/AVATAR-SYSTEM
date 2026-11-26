"""Make the C2PA signing certificate for batch videos (FR-SAF-02) and keep it in .env.local.

    uv run --with cryptography==44.0.2 python tools/c2pa/make_cert.py

Writes C2PA_CERT_CHAIN_B64 (leaf then CA, PEM) and C2PA_KEY_B64 (PKCS#8 PEM) to .env.local, base64
so each fits on one line, and prints nothing secret. Does nothing if they are already there.

The CA is our own, so verifiers report the signer as untrusted (signingCredential.untrusted) while
the manifest and its hashes still validate. Before customers rely on it, replace both values with a
certificate from a CA on the C2PA trust list (a purchase: Aaron's decision).
"""
import base64
import datetime as dt
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ENV = Path(__file__).resolve().parents[2] / ".env.local"


def name(common):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Remwa Avatars")])


def main():
    text = ENV.read_text(encoding="utf-8") if ENV.exists() else ""
    if "C2PA_CERT_CHAIN_B64=" in text:
        print("already in .env.local; nothing changed")
        return
    now = dt.datetime.now(dt.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = (x509.CertificateBuilder().subject_name(name("Remwa Avatars C2PA CA")).issuer_name(name("Remwa Avatars C2PA CA"))
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=3650))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (x509.CertificateBuilder().subject_name(name("Remwa Avatars video signing")).issuer_name(ca.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=730))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION]), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    chain = leaf.public_bytes(serialization.Encoding.PEM) + ca.public_bytes(serialization.Encoding.PEM)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    with ENV.open("a", encoding="utf-8", newline="\n") as f:
        f.write("\n# C2PA signing for batch videos (tools/c2pa/make_cert.py): own test CA, not yet trusted\n")
        f.write(f"C2PA_CERT_CHAIN_B64={base64.b64encode(chain).decode()}\n")
        f.write(f"C2PA_KEY_B64={base64.b64encode(pem).decode()}\n")
    print(f"written to .env.local; certificate valid until {leaf.not_valid_after_utc:%Y-%m-%d}")


if __name__ == "__main__":
    main()
