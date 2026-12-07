"""Analytic robot<->table penetration math (pure torch, no Isaac imports).

Training has no PhysX table collider: the table bounce is code-authoritative (virtual_ball /
PhysicalBallManager) and a PhysX slab would add a second contact authority that can push the
robot. Without a collider the robot passes through the table for free, and the
``undesired_contacts`` sensor penalty can never see it. This module supplies the geometry for a
REWARD-side table barrier instead.

The table is a standard ITTF table modelled as a union of axis-aligned boxes in the ENV-LOCAL
frame (the same frame as ``vb_table_near_x`` / ``vb_table_surface_z``; the floor is at
``surface_z - table_height``):

* TOP: ``x in [near_x, near_x + L]``, ``y in [-W/2, W/2]``,
  ``z in [surface_z - slab_depth, surface_z]`` -- the playing surface plus the apron.
* FOUR LEGS: square posts of side ``leg_size`` from the floor up to the underside of the top.
  Their outer faces sit ``leg_inset_end`` in from the near/far edges and ``leg_inset_side`` in
  from the side edges (measured on the venue table: ~0.26 m and ~0.29 m).

Everything else under the top is free space, so the robot's shins and feet may step under the
table (short balls) as long as they clear the legs and the apron.

Each query point is inflated by ``margin`` (its own radius: link volume, foot, or racket blade).
Its depth into one box is the distance it would have to move to exit through the nearest face;
the depth into the table is the maximum over the boxes. It is exactly 0 when the point is clear,
grows linearly from the moment of contact, and is bounded by the box half-extents, so a single
bad step never produces an unbounded penalty.
"""

from __future__ import annotations

import torch

# ITTF table dimensions; mirror tasks/table_tennis/geometry.py (kept local so this module stays
# importable without the table_tennis package; tests assert the two agree).
TABLE_LENGTH = 2.74
TABLE_WIDTH = 1.525
TABLE_HEIGHT = 0.76

# Venue table legs (outer face to table edge) and post size.
LEG_INSET_END = 0.26
LEG_INSET_SIDE = 0.29
LEG_SIZE = 0.06


def table_boxes(
    near_x: float,
    surface_z: float,
    slab_depth: float = 0.15,
    legs: bool = True,
    leg_inset_end: float = LEG_INSET_END,
    leg_inset_side: float = LEG_INSET_SIDE,
    leg_size: float = LEG_SIZE,
    table_length: float = TABLE_LENGTH,
    table_width: float = TABLE_WIDTH,
    table_height: float = TABLE_HEIGHT,
) -> torch.Tensor:
    """Axis-aligned table boxes as a ``(B, 2, 3)`` tensor of ``[lo, hi]`` corners (env-local)."""
    if slab_depth <= 0.0:
        raise ValueError(f"table slab_depth must be positive, got {slab_depth}")
    if slab_depth >= table_height:
        raise ValueError("table slab_depth must be smaller than the table height")
    far_x = near_x + table_length
    half_w = table_width / 2.0
    under_z = surface_z - slab_depth
    boxes = [[[near_x, -half_w, under_z], [far_x, half_w, surface_z]]]
    if legs:
        if leg_size <= 0.0:
            raise ValueError(f"table leg_size must be positive, got {leg_size}")
        if 2.0 * (leg_inset_side + leg_size) > table_width or 2.0 * (leg_inset_end + leg_size) > table_length:
            raise ValueError("table leg insets do not fit inside the table footprint")
        floor_z = surface_z - table_height
        for x_lo in (near_x + leg_inset_end, far_x - leg_inset_end - leg_size):
            for y_lo in (-half_w + leg_inset_side, half_w - leg_inset_side - leg_size):
                boxes.append([[x_lo, y_lo, floor_z], [x_lo + leg_size, y_lo + leg_size, under_z]])
    return torch.tensor(boxes, dtype=torch.float32)


def box_penetration_depth(
    points: torch.Tensor, margin: torch.Tensor | float, boxes: torch.Tensor
) -> torch.Tensor:
    """Max penetration depth (m) of inflated ``(..., 3)`` points into a union of ``(B, 2, 3)`` boxes."""
    m = torch.as_tensor(margin, dtype=points.dtype, device=points.device)
    if torch.any(m < 0):
        raise ValueError("table penetration margin must be non-negative")
    boxes = boxes.to(dtype=points.dtype, device=points.device)
    p = points.unsqueeze(-2)                                   # (..., 1, 3)
    m = m.unsqueeze(-1).unsqueeze(-1)                          # (..., 1, 1)
    lo, hi = boxes[:, 0], boxes[:, 1]                          # (B, 3)
    # Distance to each face of each inflated box, positive on the inside: (..., B, 6).
    faces = torch.cat((p - (lo - m), (hi + m) - p), dim=-1)
    depth_per_box = torch.clamp(faces.min(dim=-1).values, min=0.0)
    return depth_per_box.max(dim=-1).values


def table_penetration_depth(
    points: torch.Tensor,
    margin: torch.Tensor | float,
    near_x: float,
    surface_z: float,
    slab_depth: float = 0.15,
    legs: bool = True,
    leg_inset_end: float = LEG_INSET_END,
    leg_inset_side: float = LEG_INSET_SIDE,
    leg_size: float = LEG_SIZE,
    table_length: float = TABLE_LENGTH,
    table_width: float = TABLE_WIDTH,
    table_height: float = TABLE_HEIGHT,
) -> torch.Tensor:
    """Penetration depth (m) of inflated points into the table (top + apron + legs).

    Args:
        points: ``(..., 3)`` positions in the env-local frame.
        margin: point radius (m); a scalar or a tensor broadcastable to ``points[..., 0]``.
        near_x: env-local x of the table's near edge (``vb_table_near_x``).
        surface_z: env-local z of the playing surface (``vb_table_surface_z``).
        slab_depth: vertical extent of the solid top below the surface (top + apron).
        legs: include the four leg posts.

    Returns:
        ``points.shape[:-1]`` tensor, ``>= 0``.
    """
    boxes = table_boxes(
        near_x, surface_z, slab_depth, legs, leg_inset_end, leg_inset_side, leg_size,
        table_length, table_width, table_height,
    )
    return box_penetration_depth(points, margin, boxes)


def sample_segments(chains: torch.Tensor, samples: int) -> torch.Tensor:
    """Points along kinematic chains: every joint plus ``samples`` interior points per link.

    Args:
        chains: ``(N, C, J, 3)`` joint positions (C chains of J joints each, e.g. hip-knee-ankle).
        samples: interior points per link (0 = joints only).

    Returns:
        ``(N, C * (J + (J - 1) * samples), 3)``.
    """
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
    """Margins matching one chain of :func:`sample_segments` output: joints first (the last joint,
    the ankle, gets ``foot_margin``), then the interior link samples (``leg_margin``)."""
    if joints < 1:
        return []
    return [leg_margin] * (joints - 1) + [foot_margin] + [leg_margin] * ((joints - 1) * samples)
