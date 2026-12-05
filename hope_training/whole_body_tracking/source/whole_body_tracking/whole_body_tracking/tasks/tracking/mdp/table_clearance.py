"""Analytic robot<->table penetration math (pure torch, no Isaac imports).

Training has no PhysX table collider: the table bounce is code-authoritative (virtual_ball /
PhysicalBallManager) and a PhysX slab would add a second contact authority that can push the
robot. Without a collider the robot's arms and racket pass through the table for free, and the
``undesired_contacts`` sensor penalty can never see it. This module supplies the geometry for a
REWARD-side table barrier instead.

The table top is modelled as an axis-aligned box in the ENV-LOCAL frame (the same frame as
``vb_table_near_x`` / ``vb_table_surface_z``):

    x in [near_x, near_x + TABLE_LENGTH]
    y in [-TABLE_WIDTH / 2, +TABLE_WIDTH / 2]
    z in [surface_z - slab_depth, surface_z]

``slab_depth`` covers the playing surface plus the apron, not the floor below it, so knees or
feet that end up under the table (which is legal on a real table) are not charged.

Each query point is inflated by ``margin`` (its own radius: link volume, or the racket blade).
The returned value is the penetration depth of the inflated point into the box, i.e. the
distance it would have to move to get out through the nearest face. It is exactly 0 when the
point is clear, grows linearly from the moment of contact, and is bounded by half the smallest
box extent, so a single bad step can never produce an unbounded penalty.
"""

from __future__ import annotations

import torch

# ITTF table dimensions; mirror tasks/table_tennis/geometry.py (kept local so this module stays
# importable without the table_tennis package; tests assert the two agree).
TABLE_LENGTH = 2.74
TABLE_WIDTH = 1.525


def table_penetration_depth(
    points: torch.Tensor,
    margin: torch.Tensor | float,
    near_x: float,
    surface_z: float,
    slab_depth: float = 0.15,
    table_length: float = TABLE_LENGTH,
    table_width: float = TABLE_WIDTH,
) -> torch.Tensor:
    """Penetration depth (m) of inflated points into the table-top box.

    Args:
        points: ``(..., 3)`` positions in the env-local frame.
        margin: point radius (m); a scalar or a tensor broadcastable to ``points[..., 0]``.
        near_x: env-local x of the table's near edge (``vb_table_near_x``).
        surface_z: env-local z of the playing surface (``vb_table_surface_z``).
        slab_depth: vertical extent of the solid region below the surface (top + apron).

    Returns:
        ``points.shape[:-1]`` tensor, ``>= 0``.
    """
    if slab_depth <= 0.0:
        raise ValueError(f"table slab_depth must be positive, got {slab_depth}")
    x, y, z = points[..., 0], points[..., 1], points[..., 2]
    m = torch.as_tensor(margin, dtype=points.dtype, device=points.device)
    if torch.any(m < 0):
        raise ValueError("table penetration margin must be non-negative")
    far_x = near_x + table_length
    half_w = table_width / 2.0
    # Distance from the inflated point to each face, positive on the inside.
    faces = torch.stack(
        (
            x - (near_x - m),                 # past the near edge
            (far_x + m) - x,                  # before the far edge
            (half_w + m) - y.abs(),           # within the width
            (surface_z + m) - z,              # below the playing surface
            z - (surface_z - slab_depth - m),  # above the underside of the apron
        ),
        dim=-1,
    )
    return torch.clamp(faces.min(dim=-1).values, min=0.0)
