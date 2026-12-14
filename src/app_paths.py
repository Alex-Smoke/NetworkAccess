import os
import sys
from pathlib import Path

IS_FROZEN = getattr(sys, "frozen", False)

if IS_FROZEN:
    ROOT = Path(sys.executable).resolve().parent
    USER_ROOT = Path(os.environ["LOCALAPPDATA"]) / "NetworkAccess"
else:
    ROOT = Path(__file__).resolve().parent.parent
    USER_ROOT = ROOT

DATA_DIR = USER_ROOT / "data"
CONFIG_DIR = USER_ROOT / "configs"
LOG_DIR = USER_ROOT / "logs"

PROFILE_DIR = ROOT / "profiles"
ENGINE_DIR = ROOT / "engine_v72"
ASSETS_DIR = ROOT / "assets"
TEST_RESULTS_DIR = USER_ROOT / "test_results" if IS_FROZEN else ENGINE_DIR

for directory in (DATA_DIR, CONFIG_DIR, LOG_DIR, TEST_RESULTS_DIR):
    directory.mkdir(parents=True, exist_ok=True)
