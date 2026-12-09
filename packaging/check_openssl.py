"""Stop a build whose Python has an OpenSSL older than 3.5.

OpenSSL 3.5 brings hybrid post-quantum key exchange (X25519MLKEM768) and turns it on by default, so
the HTTPS that Craft Conductor serves and makes gets it with no code change (#416). PyInstaller bundles
the building Python's OpenSSL, so this checks the Python that builds: run it with that Python.
"""
import ssl
import sys

NEEDED = (3, 5)


def main() -> int:
    print(ssl.OPENSSL_VERSION)
    if ssl.OPENSSL_VERSION_INFO[:2] < NEEDED:
        print(f"::error::this Python's {ssl.OPENSSL_VERSION} has no post-quantum key exchange: build with a Python "
              f"that brings OpenSSL {NEEDED[0]}.{NEEDED[1]} or later (#416)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
