"""Analytic robot<->table penetration (pure torch; ported from whole_body_tracking's ``table_clearance``).

SuperMimic's simulator has no table (``a3.REMOVE_GEOMS``), so the robot passes through it for free. The existing
``table_keepout`` term only watches the blade, handle and hand against the half-space below the top beyond the near
edge. This module supplies the geometry of a whole-body barrier instead: the table is a union of axis-aligned boxes
in the station frame (x towards the table, floor at z = 0, the table's near edge at ``near_x``):

* TOP: ``x in [near_x, near_x + L]``, ``y in [center_y - W/2, center_y + W/2]``,
  ``z in [top_z - slab_depth, top_z]``: the playing surface plus the apron.
* FOUR LEGS: square posts of side ``leg_size`` from the floor to the underside of the top, their outer faces
  ``leg_inset_end`` in from the near/far edges and ``leg_inset_side`` in from the sides (venue table).

The space under the top is free, so shins and feet may step under the table as long as they miss legs and apron.
Each query point is inflated by its own radius. Its depth into a box is the distance to exit through the nearest
face; the depth into the table is the maximum over the boxes: exactly 0 when clear, linear from first contact, and
bounded by the box half-extents.
"""

from __future__ import annotations

import torch

TABLE_LENGTH = 2.74
TABLE_WIDTH = 1.525
LEG_INSET_END = 0.26
LEG_INSET_SIDE = 0.29
LEG_SIZE = 0.06


def table_boxes(top_z: float, slab_depth: float = 0.15, legs: bool = True, leg_inset_end: float = LEG_INSET_END,
                leg_inset_side: float = LEG_INSET_SIDE, leg_size: float = LEG_SIZE, center_y: float = 0.0,
                table_length: float = TABLE_LENGTH, table_width: float = TABLE_WIDTH) -> torch.Tensor:
    """Table boxes ``(B, 2, 3)`` of ``[lo, hi]`` corners with the near edge at x = 0 (shift x by the edge)."""
    if slab_depth <= 0.0:
        raise ValueError(f"table slab_depth must be positive, got {slab_depth}")
    if slab_depth >= top_z:
        raise ValueError("table slab_depth must be smaller than the table height")
    half_w = table_width / 2.0
    under_z = top_z - slab_depth
    boxes = [[[0.0, center_y - half_w, under_z], [table_length, center_y + half_w, top_z]]]
    if legs:
        if leg_size <= 0.0:
            raise ValueError(f"table leg_size must be positive, got {leg_size}")
        if 2.0 * (leg_inset_side + leg_size) > table_width or 2.0 * (leg_inset_end + leg_size) > table_length:
            raise ValueError("table leg insets do not fit inside the table footprint")
        for x_lo in (leg_inset_end, table_length - leg_inset_end - leg_size):
            for y_lo in (center_y - half_w + leg_inset_side, center_y + half_w - leg_inset_side - leg_size):
                boxes.append([[x_lo, y_lo, 0.0], [x_lo + leg_size, y_lo + leg_size, under_z]])
    return torch.tensor(boxes, dtype=torch.float32)


def box_penetration_depth(points: torch.Tensor, margin: torch.Tensor | float, boxes: torch.Tensor) -> torch.Tensor:
    """Max penetration depth (m) of inflated ``(..., 3)`` points into a union of ``(B, 2, 3)`` boxes."""
    m = torch.as_tensor(margin, dtype=points.dtype, device=points.device)
    p = points.unsqueeze(-2)                                   # (..., 1, 3)
    m = m.unsqueeze(-1).unsqueeze(-1)                          # (..., 1, 1)
    lo, hi = boxes[:, 0], boxes[:, 1]                          # (B, 3)
    faces = torch.cat((p - (lo - m), (hi + m) - p), dim=-1)    # distance to each face, positive inside: (..., B, 6)
    return faces.min(dim=-1).values.clamp_min(0.0).max(dim=-1).values


def sample_segments(chains: torch.Tensor, samples: int) -> torch.Tensor:
    """Every joint of ``(N, C, J, 3)`` chains plus ``samples`` interior points per link: ``(N, C * (J + (J-1) S), 3)``,
    per chain the joints first, then the interior points link by link."""
    if samples < 0:
        raise ValueError(f"segment samples must be >= 0, got {samples}")
    n, c, j, _ = chains.shape
    if samples == 0 or j < 2:
        return chains.reshape(n, c * j, 3)
    t = torch.arange(1, samples + 1, dtype=chains.dtype, device=chains.device) / (samples + 1)
    a, b = chains[:, :, :-1].unsqueeze(-2), chains[:, :, 1:].unsqueeze(-2)   # (N, C, J-1, 1, 3)
    interior = a + (b - a) * t.view(1, 1, 1, -1, 1)                           # (N, C, J-1, S, 3)
    return torch.cat((chains, interior.reshape(n, c, -1, 3)), dim=2).reshape(n, -1, 3)


def chain_point_margins(joints: int, samples: int, leg_margin: float, foot_margin: float) -> list[float]:
    """Margins of one chain of :func:`sample_segments`: joints (the last one, the ankle, ``foot_margin``),
    then the interior link samples (``leg_margin``)."""
    if joints < 1:
        return []
    return [leg_margin] * (joints - 1) + [foot_margin] + [leg_margin] * ((joints - 1) * samples)
