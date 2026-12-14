from app_paths import ROOT as APP_ROOT
import hashlib

ROOT = APP_ROOT
BIN_DIR = ROOT / "engine_v72" / "bin"

EXPECTED = {
    "winws.exe": "31D68A175ABEBAB19F7F39BF6D0845EC5C18AB653EEEEA6EE830B22D799B7E55",
    "WinDivert.dll": "C1E060EE19444A259B2162F8AF0F3FE8C4428A1C6F694DCE20DE194AC8D7D9A2",
    "WinDivert64.sys": "8DA085332782708D8767BCACE5327A6EC7283C17CFB85E40B03CD2323A90DDC2",
    "cygwin1.dll": "103104A52E5293CE418944725DF19E2BF81AD9269B9A120D71D39028E821499B",
}


class EngineIntegrity:
    def check(self):
        results = {}

        for name, expected in EXPECTED.items():
            path = BIN_DIR / name

            if not path.is_file():
                results[name] = "MISSING"
                continue

            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest().upper()

                results[name] = "OK" if digest == expected else "HASH_MISMATCH"

            except OSError:
                results[name] = "READ_ERROR"

        return results

    def is_valid(self):
        return all(status == "OK" for status in self.check().values())


if __name__ == "__main__":
    checker = EngineIntegrity()

    for name, status in checker.check().items():
        print(f"{name}: {status}")

    print("ENGINE INTEGRITY:", checker.is_valid())
