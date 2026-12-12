"""Optional Weights & Biases mirror of the training scalars (``TrainCfg.logger="wandb"``).

Mirrors the Isaac PPO pipeline (``whole_body_tracking``: ``runner.logger: wandb``, rsl_rl's
``WandbSummaryWriter``): the run is named after the log directory, the entity comes from
``WANDB_USERNAME`` (or ``WANDB_ENTITY``), the project from ``WANDB_PROJECT`` or the config, the
full config is attached to the run, and the terminal stream is not uploaded. It receives exactly the
rows written to ``metrics.jsonl`` and TensorBoard, at the same iterations. It never touches tensors,
so it cannot change what is trained. ``wandb`` is imported only when the logger is enabled.
"""

from __future__ import annotations

import json
import os
from pathlib import Path


class WandbLogger:
    """Thin wrapper over a ``wandb`` run: ``log(row, step)`` and ``finish(failed)``."""

    def __init__(self, cfg: dict, out: Path, *, project: str, entity: str | None = None,
                 group: str | None = None, tags=(), wandb_module=None):
        if wandb_module is None:
            # As in the PPO runner: keep the (long) training stdout out of the upload.
            os.environ.setdefault("WANDB_CONSOLE", "off")
            import wandb as wandb_module
        self._wandb = wandb_module
        out = Path(out)
        self.run = wandb_module.init(
            project=os.environ.get("WANDB_PROJECT") or project,
            entity=entity or os.environ.get("WANDB_USERNAME") or os.environ.get("WANDB_ENTITY") or None,
            name=out.name,
            group=group or None,
            tags=list(tags) or None,
            dir=str(out),
            config=dict(cfg, log_dir=str(out.resolve())),
        )
        # Small provenance files, like the PPO runner's git-status files; checkpoints stay local.
        for name in ("config.json", "physics_receipt.json"):
            if (out / name).is_file():
                wandb_module.save(str(out / name), base_path=str(out), policy="now")
        (out / "wandb_run.json").write_text(json.dumps(
            {"id": getattr(self.run, "id", None), "name": getattr(self.run, "name", None),
             "project": getattr(self.run, "project", None), "entity": getattr(self.run, "entity", None),
             "url": getattr(self.run, "url", None)}, indent=2))

    def log(self, row: dict, step: int) -> None:
        scalars = {k: v for k, v in row.items() if isinstance(v, (int, float))}  # what TensorBoard gets
        self._wandb.log(scalars, step=int(step))

    def finish(self, failed: bool = False) -> None:
        self._wandb.finish(exit_code=1 if failed else 0)


def make_logger(train_cfg, cfg_dict: dict, out: Path):
    """The W&B logger ``train_cfg`` asks for, or ``None`` (TensorBoard and metrics.jsonl only)."""
    kind = str(train_cfg.logger).strip().lower()
    if kind == "tensorboard":
        return None
    if kind != "wandb":
        raise ValueError(f"logger must be 'tensorboard' or 'wandb', got {train_cfg.logger!r}")
    return WandbLogger(cfg_dict, out, project=train_cfg.wandb_project, entity=train_cfg.wandb_entity,
                       group=train_cfg.wandb_group, tags=train_cfg.wandb_tags)
