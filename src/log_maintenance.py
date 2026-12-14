from pathlib import Path


def rotate_runtime_log(path, max_bytes=5 * 1024 * 1024, backups=3):
    path = Path(path)

    if not path.exists():
        return False

    if path.stat().st_size < max_bytes:
        return False

    oldest = path.with_name(path.name + f".{backups}")
    oldest.unlink(missing_ok=True)

    for index in range(backups - 1, 0, -1):
        source = path.with_name(path.name + f".{index}")
        target = path.with_name(path.name + f".{index + 1}")

        if source.exists():
            source.replace(target)

    path.replace(path.with_name(path.name + ".1"))

    return True
