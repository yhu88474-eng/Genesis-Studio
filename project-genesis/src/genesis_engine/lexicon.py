"""Static prompt vocabulary and artwork text. No external files or requests."""
import json
from pathlib import Path

ZH = json.loads((Path(__file__).parent / "locale" / "zh.json").read_text(encoding="utf-8"))
