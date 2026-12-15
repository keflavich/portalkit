"""Contract tests for the jwst_roman adapter (JWST-GC Treasury x Roman 1054 matched catalog).

The matched parquet is synthesized in ``tmp_path`` with the real column names, so the suite
needs no /orange mount.  What it pins down: the match/quality classes, that every magnitude
is declared AB to the filter registry (the registry stores these bands as Vega), that the
GC reddening law is CT06 (never Fritz+2011), that the fixture build keeps all three match
classes, and that a build passes the G2 gate.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import numpy as np
import pytest

REPO = Path(__file__).resolve().parents[2]
FAMILY = "jwst_roman"

if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")
from adapters import jwst_roman as mod  # noqa: E402

from portalkit.build import build_family, check_build  # noqa: E402
from portalkit.context import BuildContext, load_site  # noqa: E402
from portalkit.deploy import ExposureMap  # noqa: E402
from portalkit.spec import (CatalogSpec, ExtinctionSpec, FilterSetSpec, HipsSpec, PageSpec,  # noqa: E402
                            TierUnavailable)

SITE = load_site(FAMILY)
pytestmark = pytest.mark.adapters

N = 900


def _write_matched(path: Path, n: int = N, seed: int = 5) -> None:
    rng = np.random.default_rng(seed)
    cls = np.arange(n) % 3                      # 0 isolated, 1 blend, 2 unmatched
    matched = cls < 2
    crowd = np.where(cls == 0, 1, np.where(cls == 1, 2 + (np.arange(n) // 3) % 2, 0)).astype("i2")
    t = {"roman_id": np.arange(n, dtype="i8") + 100,
         "ra": 266.4 + rng.uniform(-0.02, 0.02, n), "dec": -29.0 + rng.uniform(-0.02, 0.02, n),
         "l": rng.uniform(-0.1, 0.1, n), "b": rng.uniform(-0.1, 0.1, n),
         "ra_err_mas": rng.uniform(2, 30, n).astype("f4"), "dec_err_mas": rng.uniform(2, 30, n).astype("f4"),
         "n_astro": rng.integers(1, 9, n).astype("i2"),
         "pos_from_astro_bands": rng.random(n) > 0.1, "confused": rng.random(n) > 0.8,
         "r_ref_ok": rng.random(n) > 0.5, "n_det": rng.integers(1, 9, n).astype("i2"),
         "n_visits": np.ones(n, "i2"), "mjd_mean": np.full(n, 61300.0),
         "min_nn_dist_arcsec": rng.uniform(0.1, 3, n).astype("f4"),
         "nb_sep_arcsec": rng.uniform(0.1, 3, n).astype("f4"),
         "nb_saturated": rng.random(n) > 0.95,
         "n_brighter_within_0p4": rng.integers(0, 3, n).astype("i2"),
         "j_matched": matched, "j_sep_arcsec": np.where(matched, 0.05, np.nan).astype("f4"),
         "j_n_within_radius": np.where(matched, 1, 0).astype("i2"), "j_n_within_crowd": crowd,
         "j_isolated": crowd == 1, "j_sum_truncated": np.zeros(n, bool),
         "j_ra": np.where(matched, 266.4, np.nan), "j_dec": np.where(matched, -29.0, np.nan),
         "j_tile": np.where(matched, "tile01", None), "j_n_merged": np.ones(n, "i1"),
         "j_n_filt_independent": np.full(n, 2, "i1"), "j_cmd_default": matched.copy(),
         "j_oksep_pass": matched.copy(), "j_spike_artifact": np.zeros(n, bool)}
    f213 = rng.uniform(14, 21, n)
    for i, b in enumerate(mod.ROMAN):
        t[f"r_{b}_mag"] = (f213 + (7 - i) * 0.4).astype("f4")
        t[f"r_{b}_mag_err"] = rng.uniform(0.005, 0.2, n).astype("f4")
        t[f"r_{b}_n"] = np.ones(n, "i2")
    for b, dm in (("f212n", 0.0), ("f480m", 0.8)):
        m = np.where(matched, f213 + dm + rng.normal(0, 0.1, n), np.nan)
        t[f"j_{b}_mag"] = m.astype("f4")
        t[f"j_{b}_mag_err"] = np.where(matched, 0.02, np.nan).astype("f4")
        t[f"j_{b}_qfit"] = np.where(matched, 0.1, np.nan).astype("f4")
        t[f"j_{b}_sky_clean"] = matched.copy()
        t[f"j_{b}_saturated"] = np.zeros(n, bool)
        t[f"j_{b}_sum_mag"] = m.astype("f4")
    pq.write_table(pa.table(t), path)


@pytest.fixture
def matched(tmp_path, monkeypatch):
    p = tmp_path / "matched.parquet"
    _write_matched(p)
    monkeypatch.setattr(mod, "MATCHED", p)
    return p


def _ctx(tier, staging, limit=None):
    return BuildContext(family=FAMILY, site=SITE, staging=staging, tier=tier, limit=limit,
                        log=lambda m: None, allow_tmp_inputs=True)


def test_import_has_no_side_effects(tmp_path):
    import subprocess
    code = ("import sys; sys.path.insert(0, %r); import adapters.jwst_roman as m; "
            "assert m.ADAPTER.name == 'jwst_roman'" % str(REPO))
    subprocess.run([sys.executable, "-c", code], cwd=tmp_path, check=True, timeout=60)
    assert list(tmp_path.iterdir()) == []


def test_tier_b_unavailable(matched, tmp_path):
    with pytest.raises(TierUnavailable):
        mod.ADAPTER.datasets(_ctx("B", tmp_path))


def test_missing_catalog_names_the_builder(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "MATCHED", tmp_path / "absent.parquet")
    with pytest.raises(FileNotFoundError, match="build_jwst_roman_matched_catalog"):
        mod.ADAPTER.datasets(_ctx("A", tmp_path))


def test_match_classes_follow_crowd_count(matched, tmp_path):
    ds = mod.ADAPTER.datasets(_ctx("A", tmp_path))
    t = ds["src"].table
    crowd, matchedm = np.asarray(t["j_n_within_crowd"]), np.asarray(t["j_matched"], dtype=bool)
    cls = np.asarray(t["match_class"])
    assert set(cls) == set(mod.MATCH_LEVELS)
    assert np.all(cls[matchedm & (crowd == 1)] == mod.MATCH_LEVELS[0])
    assert np.all(cls[matchedm & (crowd > 1)] == mod.MATCH_LEVELS[1])
    assert np.all(cls[~matchedm] == mod.MATCH_LEVELS[2])
    assert "none" in set(np.asarray(t["j_tile"]))      # unmatched rows get a level, not an empty string
    assert "" not in set(np.asarray(t["j_tile"]))


def test_blend_class_starts_at_two_sources(matched, tmp_path):
    t = mod.ADAPTER.datasets(_ctx("A", tmp_path))["src"].table
    crowd = np.asarray(t["j_n_within_crowd"])
    assert {2, 3} <= set(crowd.tolist())                 # the fixture exercises the threshold itself
    cls = np.asarray(t["match_class"])
    assert np.all(cls[crowd == 2] == mod.MATCH_LEVELS[1])
    assert np.all(cls[crowd == 1] == mod.MATCH_LEVELS[0])


def test_roman_quality_levels_are_exact(matched, tmp_path):
    """reference = r_ref_ok and not confused; confused wins over r_ref_ok; everything else is other."""
    t = mod.ADAPTER.datasets(_ctx("A", tmp_path))["src"].table
    conf, ref = np.asarray(t["confused"], dtype=bool), np.asarray(t["r_ref_ok"], dtype=bool)
    assert (conf & ref).any() and (ref & ~conf).any() and (~conf & ~ref).any()   # all branches populated
    qual = np.asarray(t["roman_quality"])
    assert set(qual) == set(mod.QUALITY_LEVELS)
    assert np.all(qual[conf] == mod.QUALITY_LEVELS[1])
    assert np.all(qual[ref & ~conf] == mod.QUALITY_LEVELS[0])
    assert np.all(qual[~conf & ~ref] == mod.QUALITY_LEVELS[2])


def _visible(t, preset):
    """Rows a filter preset leaves visible: ``cats`` lists the levels that are switched OFF."""
    keep = np.ones(len(t), dtype=bool)
    for col, hidden in preset.data["filters"]["cats"].items():
        keep &= ~np.isin(np.asarray(t[col]), hidden)
    return keep


def test_filter_presets_keep_the_rows_they_name(matched, tmp_path):
    cat = mod.ADAPTER.datasets(_ctx("A", tmp_path))["src"]
    t, presets = cat.table, {p.key: p for p in cat.presets}
    cls, qual = np.asarray(t["match_class"]), np.asarray(t["roman_quality"])
    assert np.array_equal(_visible(t, presets["matched"]), cls != mod.MATCH_LEVELS[2])
    assert np.array_equal(_visible(t, presets["isolated"]), cls == mod.MATCH_LEVELS[0])
    ref = _visible(t, presets["reference"])
    assert np.array_equal(ref, (cls == mod.MATCH_LEVELS[0]) & (qual == mod.QUALITY_LEVELS[0]))
    assert 0 < ref.sum() < (cls == mod.MATCH_LEVELS[0]).sum()


def test_every_magnitude_filter_is_declared_ab(matched, tmp_path):
    ds = mod.ADAPTER.datasets(_ctx("A", tmp_path))
    flt = ds["flt"]
    assert isinstance(flt, FilterSetSpec)
    filt_cols = [c for c in ds["src"].columns if c.filter]
    assert filt_cols and {c.filter for c in filt_cols} == set(flt.keys)
    for k in flt.keys:
        assert flt.extra[k]["system"] == "AB" and flt.extra[k]["zp_jy"] == 3631.0, k
    assert not any(c.unit == "mag (Vega)" for c in ds["src"].columns)


def test_reddening_law_is_ct06_not_fritz(matched, tmp_path):
    ext = mod.ADAPTER.datasets(_ctx("A", tmp_path))["ext"]
    assert isinstance(ext, ExtinctionSpec) and ext.law == "CT06_MWGC"
    assert "F11" not in ext.law


def test_axes_are_defined_for_the_reddening_law():
    # CT06_MWGC is defined for lambda >= 1.24 um: no default-axis band may be bluer than F129
    for x, y in mod.AXES.values():
        for expr in (x, y):
            for part in expr.split("-"):
                assert part not in ("r_f062", "r_f087", "r_f106"), (x, y)


def test_virtual_dims_and_density_axes_are_stored_columns(matched, tmp_path):
    cat = mod.ADAPTER.datasets(_ctx("A", tmp_path))["src"]
    stored = set(cat.table.colnames)
    for v in cat.virtual:
        assert set(v.key.split("-")) <= stored, v.key
    for d in cat.density:
        for e in (d.x, d.y):
            assert set(e.split("-")) <= stored | {v.key for v in cat.virtual}, e


def test_pages_reference_known_datasets(matched, tmp_path):
    ctx = _ctx("A", tmp_path)
    ds = mod.ADAPTER.datasets(ctx)
    pages = mod.ADAPTER.pages(ctx, ds)
    assert {p.id for p in pages} == {"index", "joint", "roman", "jwst"}
    for p in pages:
        assert isinstance(p, PageSpec)
        for k in p.datasets:
            assert k in ds, (p.id, k)
    assert isinstance(ds["hips"], HipsSpec)
    # the joint pages open on JWST-matched rows only; the Roman-only page shows everything
    byid = {p.id: p for p in pages}
    assert byid["joint"].state["filters:src"]["cats"]["match_class"] == [mod.MATCH_LEVELS[2]]
    assert byid["jwst"].state["filters:src"]["cats"]["match_class"] == [mod.MATCH_LEVELS[2]]   # JWST-only: matched rows
    assert "filters:src" not in byid["roman"].state


def test_fixture_limit_keeps_every_class(matched, tmp_path):
    t = mod.ADAPTER.datasets(_ctx("A", tmp_path, limit=60))["src"].table
    assert len(t) == 60
    assert set(np.asarray(t["match_class"])) == set(mod.MATCH_LEVELS)


def test_fixture_build_passes_check(matched):
    with tempfile.TemporaryDirectory() as td:
        stage = Path(td)
        mp = pytest.MonkeyPatch()
        mp.setenv("PK_STAGE_ROOT", str(stage))
        mp.setenv("PK_CACHE_DIR", str(stage / "cache"))
        try:
            res = build_family(FAMILY, limit=60, stage_root=stage, log=lambda m: None,
                               allow_tmp_inputs=True, emap=ExposureMap(roots={}, url_prefixes={}))
        finally:
            mp.undo()
        assert res.ok, res.report.get("errors")
        rep = check_build(res.staging, gate="G2")
        assert rep.ok, rep.errors


def test_density_range_survives_a_constant_axis():
    lo, hi = mod._range(np.full(50, 0.8))
    assert lo < 0.8 < hi
    assert mod._range(np.array([np.nan, np.nan])) == (0.0, 1.0)


def test_reddening_vector_overlay_is_named_for_ct06(matched, tmp_path):
    ctx = _ctx("A", tmp_path)
    pages = mod.ADAPTER.pages(ctx, mod.ADAPTER.datasets(ctx))
    overlays = {o for p in pages if p.layout for pane in _panes(p.layout)
                for o in pane.get("options", {}).get("overlays", [])}
    assert overlays == {"ct06_mwgc_vector"}


def _panes(node):
    if isinstance(node, dict):
        if "pane" in node:
            yield node
        for v in node.values():
            yield from _panes(v)
    elif isinstance(node, list):
        for v in node:
            yield from _panes(v)


def _frame_check(path: Path, offs) -> None:
    import json
    blocks = [{"ok": True, "off_mas": float(o)} for o in offs]
    path.write_text(json.dumps({"blocks": blocks, "pooled": {"ok": True, "off_mas": 2.7}}), encoding="utf-8")


def test_frame_check_is_a_registered_input(matched, tmp_path):
    _frame_check(matched.with_name("frame_check.json"), [2.0, 3.0])
    ctx = _ctx("A", tmp_path)
    mod.ADAPTER.datasets(ctx)
    assert matched.with_name("frame_check.json") in ctx.inputs
    assert matched in ctx.inputs


def test_readme_quotes_the_true_median_of_the_frame_blocks(matched, tmp_path):
    # six blocks: the median is the mean of the middle two (2.4), not the upper middle element (2.5)
    _frame_check(matched.with_name("frame_check.json"), [2.1, 2.3, 2.5, 3.9, 3.9, 2.1])
    md = mod.ADAPTER.datasets(_ctx("A", tmp_path))["readme"].markdown
    assert "median 2.4 mas" in md and "median 2.5 mas" not in md
    assert "2.1 to 3.9 mas" in md and "pooled over the footprint 2.7 mas" in md


def test_readme_says_so_when_the_frame_check_is_missing(matched, tmp_path):
    assert not matched.with_name("frame_check.json").exists()
    md = mod.ADAPTER.datasets(_ctx("A", tmp_path))["readme"].markdown
    assert "**not present**" in md
