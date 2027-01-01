"""Which certificates secure connections are checked against.

Python's own choice on Windows also loads the store of intermediate certificates. An old, expired one that a PC still keeps there
makes good sites fail with "certificate has expired". So: Mozilla's list (cacert.pem, from the certifi package, Mozilla Public
License 2.0), plus Windows' own root certificates, which virus scanners and company networks may need.
Certificates and site names are always checked.
"""
import ssl
from pathlib import Path

LIST = Path(__file__).with_name("cacert.pem")


def context():
    made = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # checks the certificate and the site's name
    try:
        made.load_verify_locations(cafile=str(LIST))
    except OSError:  # also ssl.SSLError
        return ssl.create_default_context()
    try:
        roots = ssl.enum_certificates("ROOT")
    except (AttributeError, OSError):  # not Windows
        roots = []
    for data, kind, trust in roots:
        if kind == "x509_asn" and (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust):
            try:
                made.load_verify_locations(cadata=data)
            except (ssl.SSLError, ValueError):
                pass  # one unreadable certificate doesn't matter
    return made


def install():
    """For every https address the app opens with urllib, in add-ons too."""
    ssl._create_default_https_context = context
