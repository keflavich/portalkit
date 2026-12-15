"""jwst_roman: JWST-GC Treasury x Roman 1054 matched-catalog explorer.

Source: ``gctreasury10678_x_roman1054v4.parquet`` written by
``jwst-gc-pipeline/scripts/analysis/build_jwst_roman_matched_catalog.py`` -- one row per
Roman 1054 v4 object (Gaia-tied, block-adjusted), carrying the nearest JWST joint-catalog
source within 0.15" plus the count of JWST sources inside 0.15" and 0.30", and the JWST
fluxes summed over the Roman PSF core (``j_*_sum_mag``).

Why Roman is the row catalog: Roman WFI has 0.11" pixels and a ~0.12-0.2" PSF; NIRCam F212N
has a 0.07" PSF, so a Roman object is often a blend of several JWST sources.  One row per
Roman object keeps the table at 4.7M rows (not 20.5M) and states the blending in the data
(``match_class``, ``j_n_within_*``) rather than hiding it.  The cross-band diagrams use the
JWST *summed* magnitudes, so both bands describe the same blend.

Every magnitude is AB.  The filter registry stores NIRCam and WFI as Vega, so the
FilterSetSpec overrides ``system``/``zp_jy`` to AB / 3631 Jy: without it the SED pane would
treat these AB columns as Vega.

Tier A only.  Nothing is computed here; positions are the catalogs' own (no shift applied).
"""

from __future__ import annotations

import os
import statistics
from pathlib import Path

import numpy as np

from portalkit.spec import (CatalogSpec, ColumnSpec, DensitySpec, ExtinctionSpec, FilterSetSpec,
                            Group, HipsSpec, PageSpec, Preset, ReadmeSpec, TemplateSpec,
                            TierUnavailable, VirtualDim)

MATCHED = Path(os.environ.get(
    "JWST_ROMAN_MATCHED",
    "/orange/adamginsburg/jwst/gc-treasury/catalogs_joint_roman/2026-12-14_roman1054v4/"
    "gctreasury10678_x_roman1054v4.parquet"))

AVM = "https://starformation.astro.ufl.edu/avm_images/"


def _frame_check_path() -> Path:
    return MATCHED.with_name("frame_check.json")

#: Roman WFI bands in the matched catalog -> registry filter keys
ROMAN = {"f062": "Roman/WFI.F062", "f087": "Roman/WFI.F087", "f106": "Roman/WFI.F106",
         "f129": "Roman/WFI.F129", "f146": "Roman/WFI.F146", "f158": "Roman/WFI.F158",
         "f184": "Roman/WFI.F184", "f213": "Roman/WFI.F213"}
JWST = {"f212n": "JWST/NIRCam.F212N", "f480m": "JWST/NIRCam.F480M"}

#: reddening law: Chiar & Tielens 2006 GC average (never Fritz+2011, which bakes in ice).
#: dust_extinction defines it for lambda >= 1.24 um, so reddening vectors exist for F129 and
#: redder only (every default diagram axis is F129 or redder).
EXTINCTION_LAW = "CT06_MWGC"

MATCH_LEVELS = ["isolated (1 JWST)", "blend (2+ JWST)", "no JWST match"]
QUALITY_LEVELS = ["reference", "confused", "other"]

AXES = {
    "roman_cmd": ("r_f158-r_f213", "r_f213"),
    "roman_ccd": ("r_f129-r_f158", "r_f158-r_f213"),
    "joint_cmd": ("r_f213-j_f480m_sum_mag", "r_f213"),
    "joint_ccd": ("r_f129-r_f213", "r_f213-j_f480m_sum_mag"),
    "jwst_cmd": ("j_f212n_sum_mag-j_f480m_sum_mag", "j_f212n_sum_mag"),
    "calib": ("r_f213-j_f212n_sum_mag", "r_f213"),
}

#: colors that appear on an axis or are useful as extra dims
COLOR_PAIRS = [("r_f129", "r_f158"), ("r_f129", "r_f184"), ("r_f129", "r_f213"),
               ("r_f158", "r_f184"), ("r_f158", "r_f213"), ("r_f184", "r_f213"),
               ("r_f213", "j_f480m_sum_mag"), ("r_f158", "j_f480m_sum_mag"),
               ("r_f129", "j_f480m_sum_mag"), ("j_f212n_sum_mag", "j_f480m_sum_mag"),
               ("r_f213", "j_f212n_sum_mag"), ("r_f184", "j_f480m_sum_mag")]

README = """# JWST-GC Treasury x Roman matched-catalog portal

Color-magnitude and color-color diagrams of the Roman 1054 v4 catalog matched to the JWST
Galactic Center Treasury (program 10678) NIRCam joint catalog.  Brush a region of a diagram to
see those stars on the sky; select on the sky to see them on the diagrams.

## What a row is

One row is one **Roman** object (Roman WFI, 0.11" pixels).  The nearest JWST source within
0.15" is attached, with the number of JWST sources inside 0.15" (`j_n_within_radius`) and
0.30" (`j_n_within_crowd`).  Roman has about 0.7 objects per square arcsec.  The JWST joint
catalog has about 8 per square arcsec counting all 20.5M rows, or about 2.2 counting only the 5.7M
`cmd_default` rows (density over the 0.20 deg2 it occupies, from 3-12" occupied cells).  So many Roman
objects are blends of several JWST stars.

- `match_class`: **isolated (1 JWST)** = exactly one JWST source within 0.30"; **blend (2+
  JWST)** = more than one; **no JWST match** = none within 0.15".
- `j_f212n_sum_mag`, `j_f480m_sum_mag`: AB magnitudes of the JWST flux **summed** over every
  JWST source within 0.15".  The cross-band diagrams use these so both bands describe the
  same blend.  `j_f212n_mag`, `j_f480m_mag` are the single nearest source.

## Astrometry and photometry

- Roman: v4 band-merged catalog, Gaia DR3 tied by block adjustment using only the F129, F158,
  F184 and F213 positions (`pos_from_astro_bands`); epoch 2026.778.
- JWST: 2026-12-01 joint catalog (m8_dedup, roll-corrected), tied to VIRAC2 / Gaia.
- **Neither catalog is shifted.**  The Roman-vs-JWST frame agreement was checked per Galactic
  longitude block with the offset-histogram estimator (never a nearest-neighbour median);
  results are in `frame_check.json` beside the catalog.
{frame_section}- All magnitudes are **AB**.  The Roman v4 magnitudes are catalog values, not re-measured.
- Reddening vectors use the Chiar & Tielens (2006) Galactic-Center average law
  (`CT06_MWGC`), defined for wavelengths of 1.24 um and longer, so vectors exist for F129 and
  redder only.

## Caveats

- This is a **prerelease** build: the JWST side is the 2026-12-01 `m8_dedup` joint catalog, which
  is not release-ready.  Roman program 1054 data are public.
- `r_f213 - j_f212n_sum_mag` (the `calib` axes) is about **+0.17 mag** for isolated stars, flat
  in colour (Roman F158-F213 from 0.5 to 3.5) and for F213 = 16-20.  That is zero-point-like, not a
  bandpass effect (F212N is narrow, F213 wide).  Its cause is not yet identified, and it is not
  corrected here.
- The JWST joint catalog covers only l = -0.25 to +0.76; Roman objects to the west have no JWST
  match by construction (`match_class` = "no JWST match").
- A JWST source inside a Roman PSF can be missed from the sum when more than 8 lie inside
  0.15"; `j_sum_truncated` flags those rows.
"""


def _frame_section() -> str:
    """README paragraph quoting the Roman-vs-JWST frame check written beside the catalog."""
    import json

    path = _frame_check_path()
    if not path.is_file():
        return ("- The frame check (`frame_check.json`) is **not present** for this build: the "
                "Roman-vs-JWST agreement was not verified.\n")
    fc = json.loads(path.read_text(encoding="utf-8"))
    ok = [b for b in fc.get("blocks", []) if b.get("ok") and b.get("off_mas") is not None]
    pooled = fc.get("pooled") or {}
    if not ok:
        return "- The frame check measured no block with a significant peak.\n"
    offs = sorted(b["off_mas"] for b in ok)
    med = statistics.median(offs)
    pooled_txt = ("" if not pooled.get("ok") else f"; pooled over the footprint {pooled['off_mas']:.1f} mas")
    return (f"- Frame check: {len(ok)} Galactic-longitude blocks with a significant peak, "
            f"Roman-vs-JWST offset {offs[0]:.1f} to {offs[-1]:.1f} mas (median "
            f"{med:.1f} mas){pooled_txt}, against a {fc.get('tol_mas', 40):.0f} mas "
            "tolerance.  The histogram peak against a dense reference can carry a few-mas bias, "
            "so this detects a gross frame problem; it is not a measurement of the tie.\n")


def _expr(t, e: str) -> np.ndarray:
    parts = e.split("-")
    out = np.asarray(t[parts[0]], dtype=np.float64)
    for p in parts[1:]:
        out = out - np.asarray(t[p], dtype=np.float64)
    return out


def _range(v: np.ndarray, lo_pct=0.5, hi_pct=99.5, pad=0.05):
    g = v[np.isfinite(v)]
    if g.size == 0:
        return (0.0, 1.0)
    lo, hi = (float(x) for x in np.percentile(g, [lo_pct, hi_pct]))
    if hi - lo < 1e-3:                      # a constant axis would be an empty density range
        lo, hi = lo - 0.5, hi + 0.5
    w = hi - lo
    return (round(lo - pad * w, 3), round(hi + pad * w, 3))


def _read(ctx) -> "Table":  # noqa: F821
    import pyarrow.parquet as pq
    from astropy.table import Table

    if not MATCHED.is_file():
        raise FileNotFoundError(
            f"jwst_roman: matched catalog not found: {MATCHED} "
            "(build it with jwst-gc-pipeline scripts/analysis/build_jwst_roman_matched_catalog.py)")
    ctx.inputs.add(MATCHED)
    if _frame_check_path().is_file():
        ctx.inputs.add(_frame_check_path())
    pa_t = pq.read_table(MATCHED)
    n = pa_t.num_rows
    if ctx.limit is not None and ctx.limit < n:
        # a fixture must contain matched, blended and unmatched rows: take a third of the limit
        # from each class, in file order
        matched = np.asarray(pa_t.column("j_matched").to_numpy(zero_copy_only=False), dtype=bool)
        crowd = np.asarray(pa_t.column("j_n_within_crowd").to_numpy(zero_copy_only=False))
        per = max(1, ctx.limit // 3)
        take = np.concatenate([np.flatnonzero(matched & (crowd == 1))[:per],
                               np.flatnonzero(matched & (crowd > 1))[:per],
                               np.flatnonzero(~matched)[:per]])
        pa_t = pa_t.take(np.sort(take))
    t = Table()
    for name in pa_t.column_names:
        col = pa_t.column(name)
        if str(col.type) in ("string", "large_string"):
            t[name] = np.asarray(col.fill_null("").to_pylist(), dtype=str)
        else:
            t[name] = col.to_numpy(zero_copy_only=False)
    return t


def _catalog(ctx) -> CatalogSpec:
    t = _read(ctx)
    n = len(t)

    t["id"] = np.array([f"R{int(i)}" for i in t["roman_id"]])
    crowd = np.asarray(t["j_n_within_crowd"])
    matched = np.asarray(t["j_matched"], dtype=bool)
    cls = np.full(n, MATCH_LEVELS[2], dtype=object)
    cls[matched & (crowd == 1)] = MATCH_LEVELS[0]
    cls[matched & (crowd > 1)] = MATCH_LEVELS[1]
    t["match_class"] = cls.astype(str)
    q = np.full(n, QUALITY_LEVELS[2], dtype=object)
    q[np.asarray(t["r_ref_ok"], dtype=bool)] = QUALITY_LEVELS[0]
    q[np.asarray(t["confused"], dtype=bool)] = QUALITY_LEVELS[1]     # confused always wins
    t["roman_quality"] = q.astype(str)
    t["j_cmd_ok"] = np.where(np.asarray(t["j_cmd_default"], dtype=bool), "yes", "no")
    tile = np.asarray(t["j_tile"], dtype=str)
    t["j_tile"] = np.where(tile == "", "none", tile)

    cols = [ColumnSpec("id", "id"),
            ColumnSpec("match_class", "category", label="JWST match class", levels=MATCH_LEVELS,
                       colors={MATCH_LEVELS[0]: "#67d5b5", MATCH_LEVELS[1]: "#ff8ac4",
                               MATCH_LEVELS[2]: "#8a8f98"},
                       note="isolated: one JWST source within 0.30\"; blend: more than one"),
            ColumnSpec("roman_quality", "category", label="Roman quality", levels=QUALITY_LEVELS,
                       note="reference: not confused, positions from the astrometric bands, "
                            ">= 3 astrometric detections"),
            ColumnSpec("j_cmd_ok", "category", label="JWST cmd_default", levels=["yes", "no"],
                       note="nearest JWST source passes oksep_pass and has >= 2 independent filters"),
            ColumnSpec("j_tile", "category", label="JWST joint tile")]

    for b, key in ROMAN.items():
        cols.append(ColumnSpec(f"r_{b}", "mag", label=f"Roman {b.upper()}", unit="mag (AB)",
                               filter=key, err=f"r_{b}_err", step=0.01, invert=True, group="roman"))
        cols.append(ColumnSpec(f"r_{b}_err", "error", label=f"Roman {b.upper()} err",
                               unit="mag", group="roman", exact=False))
    for b, key in JWST.items():
        cols.append(ColumnSpec(f"j_{b}_sum_mag", "mag", label=f"JWST {b.upper()} (summed in Roman core)",
                               unit="mag (AB)", filter=key, step=0.01, invert=True, group="jwst",
                               note="AB magnitude of the flux summed over every JWST source within 0.15\""))
        cols.append(ColumnSpec(f"j_{b}_mag", "mag", label=f"JWST {b.upper()} (nearest)",
                               unit="mag (AB)", err=f"j_{b}_mag_err", step=0.01, invert=True, group="jwst"))
        cols.append(ColumnSpec(f"j_{b}_mag_err", "error", label=f"JWST {b.upper()} (nearest) err",
                               unit="mag", group="jwst", exact=False))
        cols.append(ColumnSpec(f"j_{b}_qfit", "value", label=f"JWST {b.upper()} qfit", group="jwst"))
    cols += [
        ColumnSpec("j_n_within_radius", "value", label="JWST sources within 0.15\"", group="match", step=1),
        ColumnSpec("j_n_within_crowd", "value", label="JWST sources within 0.30\"", group="match", step=1),
        ColumnSpec("j_sep_arcsec", "value", label="Nearest JWST separation", unit="arcsec",
                   group="match", fmt=".3f"),
        ColumnSpec("min_nn_dist_arcsec", "value", label="Nearest Roman neighbor", unit="arcsec", group="match"),
        ColumnSpec("n_brighter_within_0p4", "value", label="Brighter Roman neighbors within 0.4\"",
                   group="match", step=1),
        ColumnSpec("j_matched", "flag", label="Has JWST match (< 0.15\")"),
        ColumnSpec("confused", "flag", label="Roman confused", note="Roman v4 `confused` flag"),
        ColumnSpec("r_ref_ok", "flag", label="Roman reference quality",
                   note="not confused, positions from the astrometric bands, >= 3 astrometric detections"),
        ColumnSpec("pos_from_astro_bands", "flag", label="Roman position from astrometric bands"),
        ColumnSpec("j_sum_truncated", "flag", label="JWST sum truncated",
                   note="more than 8 JWST sources inside 0.15\"; the summed flux omits the faintest"),
        ColumnSpec("n_astro", "value", label="Roman astrometric detections", group="roman", step=1),
        ColumnSpec("ra_err_mas", "value", label="Roman RA error", unit="mas", group="roman"),
        ColumnSpec("dec_err_mas", "value", label="Roman Dec error", unit="mas", group="roman"),
        ColumnSpec("l", "value", label="Galactic l", unit="deg", fmt=".5f", group="position"),
        ColumnSpec("b", "value", label="Galactic b", unit="deg", fmt=".5f", group="position"),
        ColumnSpec("ra", "ra", label="RA", unit="deg"),
        ColumnSpec("dec", "dec", label="Dec", unit="deg"),
    ]

    # shorter names for the portal: r_f158_mag -> r_f158
    for b in ROMAN:
        t.rename_column(f"r_{b}_mag", f"r_{b}")
        t.rename_column(f"r_{b}_mag_err", f"r_{b}_err")
    keep = {c.key for c in cols}
    for name in list(t.colnames):
        if name not in keep:
            t.remove_column(name)

    virt = [VirtualDim(f"{a}-{b}", label=f"{_lab(a)} - {_lab(b)}", unit="mag (AB)", group="colors")
            for a, b in COLOR_PAIRS]
    groups = [Group("roman", "Roman", [c.key for c in cols if c.group == "roman" and c.role == "mag"]),
              Group("jwst", "JWST", [c.key for c in cols if c.group == "jwst" and c.role == "mag"]),
              Group("colors", "Colors", [v.key for v in virt]),
              Group("match", "Match / crowding", [c.key for c in cols if c.group == "match"])]

    presets = [Preset(k, lab, "axes", {"x": AXES[k][0], "y": AXES[k][1]}) for k, lab in
               (("joint_cmd", "CMD: F213 vs F213 - JWST F480M"),
                ("joint_ccd", "CCD: (F129-F213) vs (F213 - JWST F480M)"),
                ("roman_cmd", "Roman CMD: F213 vs F158 - F213"),
                ("roman_ccd", "Roman CCD: (F129-F158) vs (F158-F213)"),
                ("jwst_cmd", "JWST CMD: F212N vs F212N - F480M (summed)"),
                ("calib", "Calibration: F213 vs F213 - JWST F212N"))]
    presets += [
        Preset("matched", "JWST-matched only", "filter",
               {"filters": {"cats": {"match_class": [MATCH_LEVELS[2]]}}}),
        Preset("isolated", "Isolated 1:1 only", "filter",
               {"filters": {"cats": {"match_class": [MATCH_LEVELS[1], MATCH_LEVELS[2]]}}}),
        Preset("reference", "Isolated, Roman reference quality", "filter",
               {"filters": {"cats": {"match_class": [MATCH_LEVELS[1], MATCH_LEVELS[2]],
                                     "roman_quality": [QUALITY_LEVELS[1], QUALITY_LEVELS[2]]}}}),
    ]
    dens = [DensitySpec(k, x, y, xr=_range(_expr(t, x)), yr=_range(_expr(t, y)))
            for k, (x, y) in AXES.items()]

    cat = CatalogSpec(
        key="src", table=t, id="id", columns=cols, ra="ra", dec="dec", virtual=virt, groups=groups,
        presets=presets, density=dens, title=f"Roman 1054 v4 x JWST-GC Treasury ({n:,} Roman objects)",
        caveats=["One row per Roman object; JWST columns describe the nearest JWST source within "
                 "0.15\" and the flux summed over all JWST sources inside that radius.",
                 "All magnitudes are AB.  Neither catalog's astrometry is shifted.",
                 f"Reddening vectors use {EXTINCTION_LAW} (Chiar & Tielens 2006), defined for "
                 "wavelengths of 1.24 um and longer."],
        noun=("Roman object", "Roman objects"))
    if ctx.limit is not None:
        cat.caveats.append(f"Fixture build: {n:,} rows (a third each isolated, blended, unmatched).")
    return cat


def _lab(k: str) -> str:
    if k.startswith("r_"):
        return f"Roman {k[2:].upper()}"
    if k.startswith("j_"):
        return "JWST " + k[2:].split("_")[0].upper()
    return k


def _hips() -> HipsSpec:
    base = [{"id": "jwst_rgb", "name": "JWST Treasury RGB (F480M / mean / F212N)",
             "url": f"{AVM}gctreasury_mosaic_RGB_480-mean-212_hips/", "default": True},
            {"id": "roman_first_look", "name": "Roman first look (Galactic Center)",
             "url": f"{AVM}Roman_FirstLook_GalacticCenter_hips/", "default": False},
            {"id": "jwst_roman_rgb", "name": "JWST + Roman RGB (F480M / F212N / Roman F184)",
             "url": f"{AVM}GCTreasury_Roman_RGB_480-212-184_hips/", "default": False}]
    return HipsSpec(base=base, target={"ra": 266.4168, "dec": -29.0078, "fov": 1.2})


class JwstRomanAdapter:
    name = "jwst_roman"
    tiers = ("A",)

    def datasets(self, ctx):
        if ctx.tier not in self.tiers:
            raise TierUnavailable(f"jwst_roman implements tier A only, not {ctx.tier}")
        cat = _catalog(ctx)
        ab = {"system": "AB", "zp_jy": 3631.0}
        keys = sorted({c.filter for c in cat.columns if c.filter})
        return {"src": cat, "hips": _hips(), "tpl": TemplateSpec(),
                "ext": ExtinctionSpec(law=EXTINCTION_LAW, rv=(3.1,)),
                "flt": FilterSetSpec(keys=keys, extra={k: dict(ab) for k in keys}),
                "readme": ReadmeSpec(markdown=README.replace("{frame_section}", _frame_section()))}

    def pages(self, ctx, ds):
        from portalkit.caps import overlay_slug

        # the vector layer is named after the law (SHARED_EXTINCTION_VECTOR is the G23 one)
        ov = [f"{overlay_slug(EXTINCTION_LAW)}_vector"]
        phys = ["tpl", "flt", "ext"]
        n = len(ds["src"].table)
        presets = {p.key: p for p in ds["src"].presets}

        def explorer(ax1, ax2):
            return {"row": [
                {"col": [{"pane": "sky", "dataset": "src", "options": {"hips": "hips"}},
                         {"pane": "list", "dataset": "src"}], "size": 430},
                {"col": [{"pane": "scatter", "id": "cmd", "dataset": "src",
                          "options": {"x": AXES[ax1][0], "y": AXES[ax1][1], "overlays": ov}},
                         {"pane": "scatter", "id": "ccd", "dataset": "src",
                          "options": {"x": AXES[ax2][0], "y": AXES[ax2][1], "overlays": ov}},
                         {"pane": "hist", "id": "h_ncrowd", "dataset": "src", "collapsed": True,
                          "options": {"expr": "j_n_within_crowd", "brush": True}}]},
                {"col": [{"pane": "detail", "dataset": "src"}, {"pane": "sed", "dataset": "src"}],
                 "size": 380}]}

        cards = [{"page": "joint", "text": f"{n:,} Roman objects with JWST: Roman-F213 vs the "
                                           "F213-F480M color, and color-color."},
                 {"page": "roman", "text": "Roman-only CMD and CCD, every object (JWST-unmatched included)."},
                 {"page": "jwst", "text": "JWST F212N vs F212N-F480M, flux summed over the Roman core."}]
        return [
            PageSpec(id="index", archetype="landing", title="JWST-GC x Roman portal", datasets=["readme"],
                     layout={"pane": "landing", "options": {"cards": cards, "counts": True, "search": True}}),
            PageSpec(id="joint", archetype="explorer", title="JWST + Roman CMD/CCD",
                     datasets=["src", "hips"] + phys, layout=explorer("joint_cmd", "joint_ccd"),
                     subtitle="linked sky / CMD / CCD, JWST-matched",
                     state={"filters:src": presets["matched"].data["filters"]}),
            PageSpec(id="roman", archetype="explorer", title="Roman CMD/CCD",
                     datasets=["src", "hips"] + phys, layout=explorer("roman_cmd", "roman_ccd"),
                     subtitle="every Roman object"),
            PageSpec(id="jwst", archetype="explorer", title="JWST summed CMD",
                     datasets=["src", "hips"] + phys, layout=explorer("jwst_cmd", "calib"),
                     subtitle="JWST flux summed in the Roman PSF core",
                     state={"filters:src": presets["matched"].data["filters"]}),
        ]


ADAPTER = JwstRomanAdapter()
