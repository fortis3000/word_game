"""Cache stamping of static asset URLs, using temporary files only."""

import hashlib

import pytest

from scripts import stamp_cache

INDEX_HTML = """<link href="/css/theme.css?h=__THEME_CSS_HASH__">
<link href="/css/style.css?h=__CSS_HASH__">
<script src="/js/theme.js?h=__THEME_JS_HASH__"></script>
<script src="/js/translations.js?h=__TRANSLATIONS_HASH__"></script>
<script src="/js/app.js?h=0000"></script>
<script src="/js/duel.js?h=__DUEL_HASH__"></script>
"""


@pytest.fixture
def static_site(tmp_path, monkeypatch):
    """Point the script at a temporary index file and assets."""
    assets = {}
    for name, info in stamp_cache.ASSETS.items():
        path = tmp_path / name
        path.write_text(f"content of {name}")
        assets[name] = {"path": path, "pattern": info["pattern"]}
    index = tmp_path / "index.html"
    index.write_text(INDEX_HTML)
    monkeypatch.setattr(stamp_cache, "ASSETS", assets)
    monkeypatch.setattr(stamp_cache, "INDEX_FILE", index)
    return index


def short_md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()[:8]


def test_stamps_all_assets_and_replaces_placeholders(static_site):
    stamp_cache.main()

    html = static_site.read_text()
    for name in ("theme.css", "style.css", "theme.js", "app.js", "duel.js", "translations.js"):
        assert f"{name}?h={short_md5(f'content of {name}')}" in html
    assert "__" not in html


def test_stamping_twice_changes_nothing(static_site):
    stamp_cache.main()
    stamped = static_site.read_text()

    stamp_cache.main()

    assert static_site.read_text() == stamped


def test_missing_asset_is_stamped_as_not_found(static_site):
    stamp_cache.ASSETS["app.js"]["path"].unlink()

    stamp_cache.main()

    assert "app.js?h=notfound" in static_site.read_text()


def test_index_without_asset_references_is_left_alone(static_site):
    static_site.write_text("<html></html>")

    stamp_cache.main()

    assert static_site.read_text() == "<html></html>"


def test_missing_index_is_not_created(static_site):
    static_site.unlink()

    stamp_cache.main()

    assert not static_site.exists()
