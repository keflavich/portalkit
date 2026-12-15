"""Browser acceptance for the jwst_roman family: brush a diagram, see the same rows on the sky.

Builds a fixture portal from a synthetic matched catalog (same column names as the real
``gctreasury10678_x_roman1054v4.parquet``; no /orange needed) with ``--vendor-assets`` and drives the
``joint`` page through the DevServer with ``?pktest=1``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.e2e

REPO = Path(__file__).resolve().parents[2]
FAM = "jwst_roman"


def _plugin():
    return sys.modules["pk_conftest_browser"]


def _synth_writer():
    spec = importlib.util.spec_from_file_location("_jr_adapter_test", REPO / "tests/adapters/test_jwst_roman.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._write_matched


N = 1500
CMD = ("r_f213-j_f480m_sum_mag", "r_f213")


@pytest.fixture(scope="module")
def matched_parquet(tmp_path_factory) -> Path:
    pytest.importorskip("pyarrow")
    data = tmp_path_factory.mktemp("matched") / "matched.parquet"
    _synth_writer()(data, n=N)
    return data


@pytest.fixture(scope="module")
def portal_dir(tmp_path_factory, matched_parquet) -> Path:
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    from adapters import jwst_roman as mod
    from portalkit import cli
    from portalkit.deploy import ExposureMap
    stage = tmp_path_factory.mktemp("stage")
    mp = pytest.MonkeyPatch()
    mp.setattr(mod, "MATCHED", matched_parquet)
    mp.setattr(cli, "_emap", lambda: ExposureMap(roots={}, url_prefixes={}))
    try:
        rc = cli.main(["build", FAM, "--stage-root", str(stage), "--vendor-assets", "--allow-tmp-inputs"])
    finally:
        mp.undo()
    assert rc == 0
    found = sorted(stage.glob(f"{FAM}/*/{FAM}/portal.json"))
    assert found, "build staged no portal"
    return found[-1].parent


@pytest.fixture(scope="module")
def server(portal_dir):
    from portalkit.deploy.devserver import DevServer
    srv = DevServer(portal_dir.parent).start()
    yield srv
    srv.stop()


@pytest.fixture(scope="module")
def runs(browser, server):
    opened = []

    def open_(page: str, **kw):
        r = _plugin().open_run(browser, server, f"{FAM}/{page}.html", **kw)
        opened.append(r)
        return r
    yield open_
    for r in opened:
        r.close()


def _table(path: Path):
    import pyarrow.parquet as pq
    t = pq.read_table(path).to_pandas()
    x = (t["r_f213_mag"] - t["j_f480m_sum_mag"]).to_numpy(dtype=float)
    y = t["r_f213_mag"].to_numpy(dtype=float)
    return t, x, y


def _ready(run):
    """Wait until the cmd scatter has drawn its filtered rows."""
    run.page.wait_for_function(
        "() => { const h = window.__pk.app.layout.pane('cmd'); const s = h && h.stats(); return !!(s && s.shown > 0); }",
        timeout=60000)
    return run


def _no_errors(run):
    errs = run.errors(allow=(_plugin().ABORTED_LOAD,))
    assert not errs, errs


def test_joint_page_opens_on_jwst_matched_rows_only(runs, matched_parquet):
    t, _, _ = _table(matched_parquet)
    run = _ready(runs("joint"))
    sections = run.ev("() => [...document.querySelectorAll('section.pk-pane')].map(s => s.dataset.paneId)")
    assert {"sky", "list", "cmd", "ccd", "detail", "sed"} <= set(sections)
    n_matched = int(t["j_matched"].sum())
    assert 0 < n_matched < N
    assert run.pane_stats("cmd")["shown"] == n_matched
    _no_errors(run)


def test_roman_page_shows_every_roman_object(runs):
    run = _ready(runs("roman"))
    assert run.pane_stats("cmd")["n"] == N
    _no_errors(run)


def test_brush_on_the_cmd_selects_the_same_rows_on_the_sky(runs, matched_parquet):
    t, x, y = _table(matched_parquet)
    drawable = t["j_matched"].to_numpy(dtype=bool) & np.isfinite(x) & np.isfinite(y)
    x0, x1 = np.percentile(x[drawable], [25, 70])
    y0, y1 = np.percentile(y[drawable], [20, 60])
    want = int((drawable & (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)).sum())
    assert want > 50
    run = _ready(runs("joint"))
    shape = {"kind": "rect", "x0": float(x0), "x1": float(x1), "y0": float(y0), "y1": float(y1)}
    got = run.ev("async (s) => window.__pk.brush('cmd', s, 'replace')", shape)
    # columns are stored quantized; a row sitting on the rectangle edge may fall either way
    assert abs(got - want) <= max(3, want // 50), (got, want)
    run.page.wait_for_function("() => window.__pk.app.layout.pane('sky').stats().markers.selected > 0", timeout=30000)
    sky = run.pane_stats("sky")["markers"]
    assert sky["selected"] == got
    assert run.pane_stats("cmd")["selected"] == got
    assert run.ev("async () => (await window.__pk.app.selectionFor('src')).count") == got
    _no_errors(run)


def test_brush_replace_then_clear_empties_the_sky_selection(runs, matched_parquet):
    t, x, y = _table(matched_parquet)
    drawable = t["j_matched"].to_numpy(dtype=bool) & np.isfinite(x) & np.isfinite(y)
    run = _ready(runs("joint"))
    box = {"kind": "rect", "x0": float(np.percentile(x[drawable], 10)), "x1": float(np.percentile(x[drawable], 90)),
           "y0": float(np.percentile(y[drawable], 10)), "y1": float(np.percentile(y[drawable], 90))}
    assert run.ev("async (s) => window.__pk.brush('cmd', s, 'replace')", box) > 0
    nowhere = {"kind": "rect", "x0": 1e6, "x1": 1e6 + 1, "y0": 1e6, "y1": 1e6 + 1}
    assert run.ev("async (s) => window.__pk.brush('cmd', s, 'replace')", nowhere) == 0
    run.page.wait_for_function("() => window.__pk.app.layout.pane('sky').stats().markers.selected === 0", timeout=30000)
