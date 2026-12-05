"""CPU regressions for the analytic table-penetration barrier (no Isaac runtime needed)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest
import torch

_ROOT = Path(__file__).resolve().parents[1]
_PKG = _ROOT / "source/whole_body_tracking/whole_body_tracking/tasks"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tc = _load("hope_table_clearance", _PKG / "tracking/mdp/table_clearance.py")

NEAR_X, SURFACE_Z = 0.5, 0.76


def _depth(points, margin=0.0, **kw):
    return tc.table_penetration_depth(
        torch.as_tensor(points, dtype=torch.float32), margin, NEAR_X, SURFACE_Z, **kw
    )


def test_constants_match_table_tennis_geometry():
    geom = _load("hope_tt_geometry", _PKG / "table_tennis/geometry.py")
    assert tc.TABLE_LENGTH == geom.TABLE_LENGTH
    assert tc.TABLE_WIDTH == geom.TABLE_WIDTH


def test_clear_points_cost_nothing():
    points = [
        [0.0, 0.0, 0.70],   # in front of the near edge, below the surface (robot side)
        [1.0, 0.0, 0.90],   # above the table
        [1.0, 1.0, 0.70],   # beside the table
        [1.0, 0.0, 0.30],   # under the table, below the apron (legal knee space)
        [3.5, 0.0, 0.70],   # past the far edge
    ]
    assert torch.all(_depth(points, 0.04) == 0.0)


def test_depth_is_distance_to_nearest_face():
    # 3 cm below the surface, well inside in x/y: exits through the top.
    torch.testing.assert_close(_depth([[1.0, 0.0, 0.73]]), torch.tensor([0.03]))
    # 2 cm past the near edge, deep below the surface: exits back through the near edge.
    torch.testing.assert_close(_depth([[0.52, 0.0, 0.70]]), torch.tensor([0.02]))


def test_margin_inflates_the_point():
    above = [[1.0, 0.0, SURFACE_Z + 0.05]]
    assert _depth(above, 0.04).item() == 0.0
    torch.testing.assert_close(_depth(above, 0.075), torch.tensor([0.025]))


def test_per_point_margins_and_batch_shape():
    pts = torch.tensor([[[1.0, 0.0, 0.80], [1.0, 0.0, 0.80]]] * 4)
    margin = torch.tensor([[0.075, 0.04]])
    depth = tc.table_penetration_depth(pts, margin, NEAR_X, SURFACE_Z)
    assert depth.shape == (4, 2)
    torch.testing.assert_close(depth[0], torch.tensor([0.035, 0.0]))


def test_depth_is_bounded_by_slab():
    depth = _depth([[1.0, 0.0, SURFACE_Z - 0.075]], 0.0, slab_depth=0.15)
    torch.testing.assert_close(depth, torch.tensor([0.075]))
    with pytest.raises(ValueError):
        _depth([[1.0, 0.0, 0.7]], slab_depth=0.0)


@pytest.mark.parametrize("clip", ["hope_forehand", "hope_backhand"])
def test_reference_clips_never_touch_the_table(clip):
    """The forehand/backhand references (root at the env origin) are clean, so the barrier
    must be silent on them and cannot fight the imitation reward."""
    path = _ROOT.parent / "motions/preprocessed" / f"{clip}.npz"
    pos = torch.from_numpy(np.load(path)["body_pos_w"]).float()  # (T, bodies, 3)
    assert torch.all(_depth(pos, 0.075) == 0.0)


def test_table_penetration_reaches_wandb_under_every_profile():
    logging = _load("table_pen_wandb_logging", _ROOT / "source/whole_body_tracking/whole_body_tracking/utils/wandb_logging.py")
    for profile in ("core_v1", "hitter_pingpong_v1"):
        assert logging.wandb_metric_allowed("Episode_Reward/table_penetration", profile)
