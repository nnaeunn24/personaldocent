"""Stage only the existing Hybrid files needed by the optional hosted generator."""

from pathlib import Path
from shutil import copy2


SURVEY = Path(__file__).resolve().parent
PROJECT = SURVEY.parent
FILES = [
    "adaptive_generation.py", "generator.py", "selector.py", "structured_candidates.py",
    "data/docent_packets.json", "prompts/adaptive_survey_hybrid.txt",
    "prompts/adaptive_context_adaptation.txt",
]
for artwork in ("The Bedroom", "The Starry Night"):
    FILES.extend(f"data/{artwork}/{name}" for name in
                 ("artwork.json", "description.txt", "knowledge.json", "relations.json"))

for name in FILES:
    destination = SURVEY / "runtime" / name
    destination.parent.mkdir(exist_ok=True, parents=True)
    copy2(PROJECT / name, destination)
