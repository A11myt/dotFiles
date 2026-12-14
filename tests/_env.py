"""Gemeinsames Test-Setup: feste Zeitzone mit Sommerzeit und Importpfad der Quickshell-Skripte."""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Tests laden die Werkzeuge aus bin/.local/bin als Module – ohne das landete dort ein __pycache__, den stow
# nach ~/.local/bin verlinkt
sys.dont_write_bytecode = True
# Skripte der Oberfläche melden ihren Stand nach $XDG_STATE_HOME/quickshell/quellen (scripts/quelle.py) –
# Tests sollen den echten Stand nie überschreiben
os.environ["XDG_STATE_HOME"] = tempfile.mkdtemp(prefix="dotfiles-test-state-")


def setup() -> None:
    """Vor dem Import der Skripte aufrufen (ical_events liest die Ortszeit beim Import)."""
    os.environ["TZ"] = "Europe/Berlin"
    time.tzset()
    p = str(ROOT / "quickshell/.config/quickshell/scripts")
    if p not in sys.path:
        sys.path.insert(0, p)
