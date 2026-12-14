from app_paths import CONFIG_DIR
from app_paths import ROOT as APP_ROOT
import subprocess
import logging
import json

ROOT = APP_ROOT
BACKUP = CONFIG_DIR / "dns_session.json"


class DNSManager:
    def execute(self, command):
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$ErrorActionPreference='Stop'; " + command,
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip())
        return result.stdout.strip()

    def status(self):
        return self.execute(
            "Get-DnsClientDohServerAddress | Select-Object ServerAddress,AutoUpgrade,AllowFallbackToUdp,DohTemplate | ConvertTo-Json -Depth 4"
        )

    def save_original(self):
        if BACKUP.exists():
            raise RuntimeError("DNS session backup already exists")
        temporary = BACKUP.with_suffix(".tmp")
        temporary.write_text(self.status(), encoding="utf-8")
        temporary.replace(BACKUP)
        logging.info("DNS settings saved")
        return True

    def has_backup(self):
        return BACKUP.is_file()

    def enable(self):
        self.save_original()
        try:
            self.execute(
                "foreach ($ip in @('1.1.1.1','1.0.0.1')) { Set-DnsClientDohServerAddress -ServerAddress $ip -AutoUpgrade $true -AllowFallbackToUdp $false }; Clear-DnsClientCache"
            )
            logging.info("Secure DNS enabled")
            return True
        except Exception:
            self.restore()
            raise

    def restore(self):
        if not self.has_backup():
            return True
        records = json.loads(BACKUP.read_text(encoding="utf-8"))
        for row in records:
            ip = row["ServerAddress"]
            if ip not in ("1.1.1.1", "1.0.0.1"):
                continue
            upgrade = "$true" if row["AutoUpgrade"] else "$false"
            fallback = "$true" if row["AllowFallbackToUdp"] else "$false"
            self.execute(
                f"Set-DnsClientDohServerAddress -ServerAddress '{ip}' -AutoUpgrade {upgrade} -AllowFallbackToUdp {fallback}"
            )
        self.execute("Clear-DnsClientCache")
        BACKUP.unlink()
        logging.info("DNS settings restored")
        return True
