"""TaskCfg.table_penetration: the whole-body table barrier (top, apron and legs), ported from the PPO trainer."""

from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from supermimic_hope.core import table_clearance as tc  # noqa: E402

TOP = 0.76


def depth(points, margin=0.0, edge=0.0, **kw):
    pts = torch.as_tensor(points, dtype=torch.float32) - torch.tensor([edge, 0.0, 0.0])
    return tc.box_penetration_depth(pts, margin, tc.table_boxes(TOP, **kw))


def test_clear_points_cost_nothing():
    points = [
        [-0.1, 0.0, 0.70],   # in front of the near edge, below the top (robot side)
        [0.5, 0.0, 0.90],    # above the table
        [0.5, 1.0, 0.70],    # beside the table
        [0.5, 0.0, 0.30],    # under the table, below the apron (knee space)
        [0.1, 0.0, 0.05],    # foot under the near edge, between the legs
        [2.9, 0.0, 0.70],    # past the far edge
    ]
    assert torch.all(depth(points, 0.04) == 0.0)


def test_depth_is_the_distance_to_the_nearest_face_and_follows_the_edge():
    torch.testing.assert_close(depth([[0.5, 0.0, 0.73]]), torch.tensor([0.03]))        # out through the top
    torch.testing.assert_close(depth([[0.02, 0.0, 0.70]]), torch.tensor([0.02]))       # back through the near edge
    torch.testing.assert_close(depth([[0.60, 0.0, 0.70]], edge=0.58), torch.tensor([0.02]))
    assert depth([[0.55, 0.0, 0.70]], edge=0.58).item() == 0.0


def test_margin_inflates_the_point_and_depth_is_bounded():
    above = [[0.5, 0.0, TOP + 0.05]]
    assert depth(above, 0.04).item() == 0.0
    torch.testing.assert_close(depth(above, 0.075), torch.tensor([0.025]))
    torch.testing.assert_close(depth([[0.5, 0.0, TOP - 0.075]]), torch.tensor([0.075]))  # middle of a 15 cm slab
    with pytest.raises(ValueError):
        tc.table_boxes(TOP, slab_depth=0.0)


LEG_X0, LEG_Y0 = 0.26, -1.525 / 2 + 0.29   # near-right leg post (robot faces +x, table centred on the station)
LEG_CENTRE = [LEG_X0 + 0.03, LEG_Y0 + 0.03]


def test_boxes_are_the_top_plus_four_inset_legs():
    boxes = tc.table_boxes(TOP)
    assert boxes.shape == (5, 2, 3)
    torch.testing.assert_close(boxes[1:, 0, 2], torch.zeros(4))
    torch.testing.assert_close(boxes[1:, 1, 2], torch.full((4,), 0.61))
    torch.testing.assert_close(boxes[1:, 0, 0].min(), torch.tensor(LEG_X0))
    torch.testing.assert_close(boxes[1:, 0, 1].min(), torch.tensor(LEG_Y0))
    assert tc.table_boxes(TOP, legs=False).shape == (1, 2, 3)
    shifted = tc.table_boxes(TOP, center_y=-0.2)
    torch.testing.assert_close(shifted[..., 1], boxes[..., 1] - 0.2)
    with pytest.raises(ValueError):
        tc.table_boxes(TOP, leg_inset_side=0.8)


def test_feet_hit_the_legs_but_not_the_gap_beside_them():
    foot = [[*LEG_CENTRE, 0.05]]
    assert depth(foot).item() > 0.0
    assert depth(foot, legs=False).item() == 0.0
    toe = [[LEG_X0 - 0.05, LEG_CENTRE[1], 0.05]]
    assert depth(toe).item() == 0.0
    torch.testing.assert_close(depth(toe, 0.10), torch.tensor([0.05]))
    assert depth([[LEG_X0 + 0.03, 0.0, 0.3]], 0.10).item() == 0.0


def test_segment_samples_catch_a_shin_straddling_a_leg_and_match_the_margins():
    knee = [LEG_CENTRE[0] - 0.15, LEG_CENTRE[1], 0.45]
    ankle = [LEG_CENTRE[0] + 0.15, LEG_CENTRE[1], 0.10]
    chains = torch.tensor([[[knee, ankle]]])
    assert torch.all(depth(tc.sample_segments(chains, 0), 0.04) == 0.0)
    assert depth(tc.sample_segments(chains, 3), 0.04).max().item() > 0.0
    chains = torch.arange(18, dtype=torch.float32).reshape(1, 2, 3, 3)
    pts = tc.sample_segments(chains, 2)
    margins = tc.chain_point_margins(3, 2, 0.06, 0.10)
    assert pts.shape[1] == 2 * len(margins) and margins == [0.06, 0.06, 0.10, 0.06, 0.06, 0.06, 0.06]
    torch.testing.assert_close(pts[0, 7:10], chains[0, 1])


# --- the term inside FourStrokeTask (needs MuJoCo and the Git LFS clip assets) ------------------------------------

def _task(**cfg):
    pytest.importorskip("mujoco")
    from supermimic_hope import a3
    from supermimic_hope.core.task import WBT, FourStrokeTask, TaskCfg

    task_cfg = TaskCfg(**cfg)
    if (WBT / task_cfg.assets / "physical_tuple_bank.npz").stat().st_size < 1024:
        pytest.skip("Git LFS clip assets not pulled")
    model, _ = a3.build_model()
    sim = SimpleNamespace(model=model, device="cpu", N=8, cfg=SimpleNamespace(pd_scale=(0.85, 1.15)),
                          set_state=lambda ids, s: None, ctx=torch.zeros(8, 1))
    task = FourStrokeTask(sim, task_cfg)
    task.reset(torch.arange(8), initial=True)
    return task


def test_reference_clips_clear_the_table():
    """The four stroke clips at the 0.58 m station never touch the table, so the barrier cannot fight imitation."""
    from supermimic_hope.core.task import FAMILIES

    task = _task(table_penetration=-10.0)
    for f in range(len(FAMILIES)):
        s = task.clip[f]
        bodies = task.kin(s)
        rpos = task.racket(bodies, torch.ones(len(s)))[0]
        pen = task.table_penetration_depth(bodies, rpos, torch.full((len(s),), task.cfg.table_edge_x))
        assert torch.all(pen == 0.0), FAMILIES[f]


def test_term_is_on_by_default_and_penalises_a_robot_walked_into_the_table():
    a = torch.zeros(8, 31)
    from supermimic_hope.core.task import TaskCfg

    assert TaskCfg().table_penetration == -10.0
    off = _task(table_penetration=0.0)
    tape = off.tape()
    s = tape["ref"].clone()
    s[:, 0] += 0.75  # 17 cm past the near edge: thighs and shins inside the apron
    _, info = off.reward(s, a, a, tape, detail=True)
    assert torch.all(info["terms"]["table_penetration"] == 0.0) and torch.all(info["table_penetration"] > 0.0)

    on = _task(table_penetration=-10.0)
    tape = on.tape()
    _, clean = on.reward(tape["ref"].clone(), a, a, tape, detail=True)
    assert torch.all(clean["terms"]["table_penetration"] == 0.0)
    s = tape["ref"].clone()
    s[:, 0] += 0.75
    s.requires_grad_(True)
    r_on = on.reward(s, a, a, tape)
    _, hit = on.reward(s.detach(), a, a, tape, detail=True)
    bodies = on.kin(s.detach())
    pen = on.table_penetration_depth(bodies, on.racket(bodies, tape["sign"])[0], tape["table_edge"])
    torch.testing.assert_close(hit["terms"]["table_penetration"], -10.0 * pen.sum(-1))
    assert torch.all(hit["terms"]["table_penetration"] < 0.0)
    r_on.sum().backward()
    assert torch.all(s.grad[:, 0] < 0.0)  # the gradient pushes the robot back out of the table


def test_both_arms_log_the_penetration_to_the_training_metrics():
    """metrics.jsonl and TensorBoard take task.metrics(): the depth is measured with the term off as well."""
    for weight in (0.0, -10.0):
        task = _task(table_penetration=weight)
        tape = task.tape()
        a = torch.zeros(8, 31)
        s = tape["ref"].clone()
        s[:4, 0] += 0.75
        _, info = task.reward(s, a, a, tape, detail=True)
        no = torch.zeros(8, dtype=torch.bool)
        task.observe(s, tape, None, info, no, no)
        m = task.metrics()
        assert float(m["task/table_penetration_tick_rate"]) == pytest.approx(0.5)
        assert float(m["task/table_penetration_depth_m"]) > 0.0
        assert "reward/table_penetration" in m
        assert (float(m["reward/table_penetration"]) < 0.0) == (weight < 0.0)
