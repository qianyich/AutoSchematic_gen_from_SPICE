"""Locate the unchanged layout configuration in a checkout or installed wheel."""
from pathlib import Path


def default_layout_config() -> Path:
    """Prefer the canonical checkout file; installed packages use its bundled copy."""
    checkout = Path(__file__).resolve().parents[2] / "configs" / "layout.json"
    if checkout.is_file():
        return checkout
    return Path(__file__).resolve().parent / "_data" / "layout.json"
