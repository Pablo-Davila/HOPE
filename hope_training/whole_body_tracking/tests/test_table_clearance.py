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
    assert tc.TABLE_HEIGHT == geom.TABLE_HEIGHT


def test_clear_points_cost_nothing():
    points = [
        [0.0, 0.0, 0.70],   # in front of the near edge, below the surface (robot side)
        [1.0, 0.0, 0.90],   # above the table
        [1.0, 1.0, 0.70],   # beside the table
        [1.0, 0.0, 0.30],   # under the table, below the apron (legal knee space)
        [0.6, 0.0, 0.05],   # foot under the near edge, between the legs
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
    assert _depth([[1.0, 0.0, 0.3]] , 0.0).item() == 0.0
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


# Near-left leg post: outer faces 0.26 m from the near edge and 0.29 m from the side.
LEG_X0 = NEAR_X + 0.26
LEG_Y0 = -1.525 / 2 + 0.29
LEG_CENTRE = [LEG_X0 + 0.03, LEG_Y0 + 0.03]


def test_boxes_are_top_plus_four_inset_legs():
    boxes = tc.table_boxes(NEAR_X, SURFACE_Z)
    assert boxes.shape == (5, 2, 3)
    legs = boxes[1:]
    torch.testing.assert_close(legs[:, 0, 2], torch.zeros(4))             # floor
    torch.testing.assert_close(legs[:, 1, 2], torch.full((4,), 0.61))      # apron underside
    torch.testing.assert_close(legs[:, 0, 0].min(), torch.tensor(LEG_X0))
    torch.testing.assert_close(legs[:, 1, 0].max(), torch.tensor(NEAR_X + 2.74 - 0.26))
    torch.testing.assert_close(legs[:, 0, 1].min(), torch.tensor(LEG_Y0))
    torch.testing.assert_close(legs[:, 1, 1].max(), torch.tensor(1.525 / 2 - 0.29))
    assert tc.table_boxes(NEAR_X, SURFACE_Z, legs=False).shape == (1, 2, 3)


def test_feet_and_shins_hit_the_legs_but_not_the_gap_beside_them():
    foot_in_leg = [[*LEG_CENTRE, 0.05]]
    assert _depth(foot_in_leg, 0.0).item() > 0.0
    assert _depth(foot_in_leg, 0.0, legs=False).item() == 0.0
    # Foot 5 cm in front of the leg's front face: clear bare, touching with a 10 cm foot margin.
    toe_gap = [[LEG_X0 - 0.05, LEG_CENTRE[1], 0.05]]
    assert _depth(toe_gap, 0.0).item() == 0.0
    torch.testing.assert_close(_depth(toe_gap, 0.10), torch.tensor([0.05]))
    # Between the two near legs, under the table: free.
    assert _depth([[LEG_X0 + 0.03, 0.0, 0.3]], 0.10).item() == 0.0


def test_segment_samples_catch_a_shin_straddling_a_leg():
    knee = [LEG_CENTRE[0] - 0.15, LEG_CENTRE[1], 0.45]
    ankle = [LEG_CENTRE[0] + 0.15, LEG_CENTRE[1], 0.10]
    chains = torch.tensor([[[knee, ankle]]])                              # (N=1, C=1, J=2, 3)
    joints_only = tc.sample_segments(chains, 0)
    assert torch.all(_depth(joints_only, 0.04) == 0.0)
    sampled = tc.sample_segments(chains, 3)
    assert sampled.shape == (1, 2 + 3, 3)
    assert _depth(sampled, 0.04).max().item() > 0.0


def test_sample_segments_order_matches_chain_margins():
    chains = torch.arange(2 * 3 * 3, dtype=torch.float32).reshape(1, 2, 3, 3)   # 2 chains, 3 joints
    pts = tc.sample_segments(chains, 2)
    margins = tc.chain_point_margins(3, 2, 0.06, 0.10)
    assert pts.shape[1] == 2 * len(margins)
    # Per chain: hip, knee, ankle, then 2 samples on each of the 2 links.
    torch.testing.assert_close(pts[0, :3], chains[0, 0])
    torch.testing.assert_close(pts[0, 7:10], chains[0, 1])
    assert margins == [0.06, 0.06, 0.10, 0.06, 0.06, 0.06, 0.06]


@pytest.mark.parametrize("clip", ["hope_forehand", "hope_backhand"])
def test_reference_clips_clear_the_full_table_with_leg_margins(clip):
    path = _ROOT.parent / "motions/preprocessed" / f"{clip}.npz"
    pos = torch.from_numpy(np.load(path)["body_pos_w"]).float()
    assert torch.all(_depth(pos, 0.10) == 0.0)


def test_invalid_leg_geometry_fails_loudly():
    with pytest.raises(ValueError):
        tc.table_boxes(NEAR_X, SURFACE_Z, leg_inset_side=0.8)
    with pytest.raises(ValueError):
        tc.table_boxes(NEAR_X, SURFACE_Z, leg_size=0.0)
