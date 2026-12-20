from app_paths import CONFIG_DIR
import json
import logging
import subprocess


BACKUP = CONFIG_DIR / "dns_session.json"
TARGETS = ("1.1.1.1", "1.0.0.1")
DOH_UNAVAILABLE = (
    "Системный DNS-over-HTTPS недоступен в этой версии Windows. "
    "Текущие настройки DNS оставлены без изменений. NetworkAccess не включает шифрование DNS."
)


class DNSManager:
    def __init__(self):
        self.warning = None

    def execute(self, command):
        result = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "$ErrorActionPreference='Stop'; "
                "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); "
                "$OutputEncoding = [Console]::OutputEncoding; "
                + command,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8-sig",
            errors="replace",
            timeout=30,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"PowerShell: {result.returncode}")
        return result.stdout.strip()

    def supports_native_doh(self):
        # Check capabilities rather than guessing from the reported OS version.
        result = self.execute(
            "$required = @('Get-DnsClientDohServerAddress',"
            "'Set-DnsClientDohServerAddress','Clear-DnsClientCache'); "
            "$missing = @($required | Where-Object { "
            "-not (Get-Command -Name $_ -ErrorAction SilentlyContinue) }); "
            "if ($missing.Count -eq 0) { 'DOH_SUPPORTED' } "
            "else { 'DOH_UNSUPPORTED' }"
        )
        if result == "DOH_SUPPORTED":
            return True
        if result == "DOH_UNSUPPORTED":
            return False
        raise RuntimeError("Не удалось определить поддержку системного DoH.")

    def status(self):
        return self.execute(
            "ConvertTo-Json -InputObject @(Get-DnsClientDohServerAddress | "
            "Select-Object ServerAddress,AutoUpgrade,AllowFallbackToUdp,DohTemplate) -Depth 4"
        )

    @staticmethod
    def _records(text):
        records = json.loads(text)
        if isinstance(records, dict):
            records = [records]
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise ValueError("Повреждена резервная копия DNS.")
        result = {}
        for row in records:
            ip = row.get("ServerAddress")
            if ip in TARGETS:
                if (
                    ip in result
                    or type(row.get("AutoUpgrade")) is not bool
                    or type(row.get("AllowFallbackToUdp")) is not bool
                ):
                    raise ValueError("Некорректная запись резервной копии DNS.")
                result[ip] = row
        return result

    def save_original(self):
        if self.has_backup():
            raise RuntimeError("DNS session backup already exists")
        snapshot = self.status()
        if set(self._records(snapshot)) != set(TARGETS):
            raise RuntimeError("В системе отсутствуют необходимые записи DoH. DNS не изменён.")
        temporary = BACKUP.with_suffix(".tmp")
        temporary.write_text(snapshot, encoding="utf-8")
        temporary.replace(BACKUP)
        logging.info("DNS settings saved")
        return True

    def has_backup(self):
        return BACKUP.is_file()

    def enable(self):
        self.warning = None
        if self.has_backup():
            raise RuntimeError("DNS session backup already exists")
        if not self.supports_native_doh():
            self.warning = DOH_UNAVAILABLE
            logging.warning(self.warning)
            return False

        self.save_original()
        try:
            self.execute(
                "foreach ($ip in @('1.1.1.1','1.0.0.1')) { "
                "Set-DnsClientDohServerAddress -ServerAddress $ip "
                "-AutoUpgrade $true -AllowFallbackToUdp $false }; Clear-DnsClientCache"
            )
            logging.info("Secure DNS enabled")
            return True
        except Exception:
            self.restore()
            raise

    def restore(self):
        if not self.has_backup():
            self.warning = None
            return True
        records = self._records(BACKUP.read_text(encoding="utf-8-sig"))
        if not records:
            raise RuntimeError("В резервной копии DNS нет восстанавливаемых записей.")
        if not self.supports_native_doh():
            raise RuntimeError(
                "Невозможно восстановить предыдущие настройки DoH. "
                "Нужные команды недоступны. Резервная копия сохранена."
            )
        # Legacy backups may contain only one target. Restore all saved targets.
        for ip, row in records.items():
            upgrade = "$true" if row["AutoUpgrade"] else "$false"
            fallback = "$true" if row["AllowFallbackToUdp"] else "$false"
            self.execute(
                f"Set-DnsClientDohServerAddress -ServerAddress '{ip}' "
                f"-AutoUpgrade {upgrade} -AllowFallbackToUdp {fallback}"
            )
        self.execute("Clear-DnsClientCache")
        BACKUP.unlink()
        self.warning = None
        logging.info("DNS settings restored")
        return True
