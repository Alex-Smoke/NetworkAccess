from app_paths import ROOT as APP_ROOT
import hashlib
import logging


ROOT = APP_ROOT
ENGINE_DIR = ROOT / "engine"

EXPECTED_HASHES = {
    "cygwin1.dll": "ED9D5379061E5DE79C3375CC62246C2142EA1C97D94F4D16BFBEA6FB1B7FC889",
    "WinDivert.dll": "C1E060EE19444A259B2162F8AF0F3FE8C4428A1C6F694DCE20DE194AC8D7D9A2",
    "WinDivert64.sys": "8DA085332782708D8767BCACE5327A6EC7283C17CFB85E40B03CD2323A90DDC2",
    "winws.exe": "1FADDE2F8EFB79B99E702DD701FEDA2FE827913A5E031EE9C8590AB077D49647",
}


class IntegrityChecker:
    def calculate_hash(self, path):
        digest = hashlib.sha256()

        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(65536), b""):
                digest.update(chunk)

        return digest.hexdigest().upper()

    def check(self):
        results = {}

        for name, expected in EXPECTED_HASHES.items():
            path = ENGINE_DIR / name

            if not path.is_file():
                results[name] = "MISSING"
                continue

            try:
                actual = self.calculate_hash(path)

                results[name] = "OK" if actual == expected else "HASH_MISMATCH"

            except OSError as error:
                results[name] = "READ_ERROR"
                logging.error("Integrity check failed: %s", error)

        return results

    def is_valid(self):
        results = self.check()

        return all(status == "OK" for status in results.values())


if __name__ == "__main__":
    checker = IntegrityChecker()
    results = checker.check()

    print("NETWORKACCESS INTEGRITY CHECK")
    print("=" * 40)

    for name, status in results.items():
        print(f"{name}: {status}")

    valid = all(status == "OK" for status in results.values())

    print("=" * 40)
    print("INTEGRITY:", "OK" if valid else "FAILED")

    raise SystemExit(0 if valid else 1)
