from profile_memory import ProfileMemory


def store_results(profile_name, results):
    if profile_name == "BASELINE":
        return 0

    memory = ProfileMemory()
    saved = 0

    for result in results:
        resource = result["site"].lower()

        if resource not in ("youtube", "discord"):
            continue

        mode = result["mode"].lower()

        if mode not in ("normal", "doh", "quic"):
            continue

        try:
            latency = float(result["seconds"]) * 1000
        except (ValueError, TypeError):
            latency = None

        memory.save_result(profile_name, resource, result["result"], latency, mode)

        saved += 1

    return saved
