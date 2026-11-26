"""Packaging resources preserve the canonical production configuration."""
import json
from pathlib import Path
from schemgen import config


def test_bundled_layout_is_byte_identical_to_canonical_file():
    root = Path(__file__).resolve().parents[1]
    bundled = Path(config.__file__).parent / '_data/layout.json'
    assert bundled.read_bytes() == (root/'configs/layout.json').read_bytes()
    data = json.loads(bundled.read_text())
    assert data['solver']['use_rel'] is False
    assert data['solver']['gate_side'] == 'wire'


def test_checkout_keeps_original_config_location():
    assert config.default_layout_config() == Path(__file__).resolve().parents[1]/'configs/layout.json'


def test_installed_layout_path_fallback_without_checkout(tmp_path, monkeypatch):
    module = tmp_path/'Lib/site-packages/schemgen/config.py'
    monkeypatch.setattr(config, '__file__', str(module))
    assert config.default_layout_config() == module.parent/'_data/layout.json'
