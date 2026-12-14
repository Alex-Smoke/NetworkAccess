from app_paths import ROOT as APP_ROOT
from profile_memory import ProfileMemory

ROOT = APP_ROOT
PROFILE_DIR = ROOT / "profiles"


class ProfileSelector:
    def get_candidates(self):
        memory = ProfileMemory()

        youtube = {
            name: latency
            for name, latency, mode in memory.get_working("youtube")
            if mode == "doh" and latency is not None
        }

        discord = {
            name: latency
            for name, latency, mode in memory.get_working("discord")
            if mode == "doh" and latency is not None
        }

        candidates = []

        for name in youtube.keys() & discord.keys():
            if not (PROFILE_DIR / (name + ".bat")).is_file():
                continue

            candidates.append(
                {
                    "name": name,
                    "youtube_ms": round(youtube[name], 2),
                    "discord_ms": round(discord[name], 2),
                    "score": round(youtube[name] + discord[name], 2),
                }
            )

        return sorted(candidates, key=lambda item: (item["score"], item["name"]))

    def select_best(self):
        candidates = self.get_candidates()
        return candidates[0] if candidates else None


if __name__ == "__main__":
    selector = ProfileSelector()

    print("WORKING PROFILES:")
    for item in selector.get_candidates():
        print(item)

    print("\nBEST PROFILE:")
    print(selector.select_best())
