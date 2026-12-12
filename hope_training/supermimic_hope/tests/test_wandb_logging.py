"""TrainCfg.logger="wandb": the rows of metrics.jsonl / TensorBoard also go to W&B, named and configured like the PPO runs."""

from pathlib import Path
from types import SimpleNamespace
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from supermimic_hope.core.wandb_logging import WandbLogger, make_logger  # noqa: E402


class FakeWandb:
    def __init__(self):
        self.init_kwargs, self.logged, self.saved, self.finished = None, [], [], None

    def init(self, **kwargs):
        self.init_kwargs = kwargs
        return SimpleNamespace(id="abc123", name=kwargs["name"], project=kwargs["project"],
                               entity=kwargs["entity"], url="https://wandb.example/run")

    def log(self, data, step):
        self.logged.append((data, step))

    def save(self, path, base_path, policy):
        self.saved.append(Path(path).name)

    def finish(self, exit_code):
        self.finished = exit_code


@pytest.fixture
def out(tmp_path):
    d = tmp_path / "2026-12-12_04-00-00_table_ab_on"
    d.mkdir()
    (d / "config.json").write_text("{}")
    (d / "physics_receipt.json").write_text("{}")
    return d


def test_run_is_named_after_the_log_dir_and_carries_the_config(out, monkeypatch):
    for var in ("WANDB_PROJECT", "WANDB_USERNAME", "WANDB_ENTITY"):
        monkeypatch.delenv(var, raising=False)
    fake = FakeWandb()
    cfg = {"num_envs": 4096, "task": {"table_penetration": -10.0}}
    WandbLogger(cfg, out, project="hope_supermimic", tags=("table_ab",), wandb_module=fake)
    kw = fake.init_kwargs
    assert kw["name"] == "2026-12-12_04-00-00_table_ab_on"
    assert kw["project"] == "hope_supermimic" and kw["entity"] is None and kw["tags"] == ["table_ab"]
    assert kw["config"]["task"]["table_penetration"] == -10.0 and kw["config"]["log_dir"].endswith(out.name)
    assert sorted(fake.saved) == ["config.json", "physics_receipt.json"]
    assert json.loads((out / "wandb_run.json").read_text())["id"] == "abc123"


def test_environment_picks_project_and_entity_like_the_ppo_runner(out, monkeypatch):
    monkeypatch.setenv("WANDB_PROJECT", "override")
    monkeypatch.setenv("WANDB_USERNAME", "someone")
    fake = FakeWandb()
    WandbLogger({}, out, project="hope_supermimic", wandb_module=fake)
    assert fake.init_kwargs["project"] == "override" and fake.init_kwargs["entity"] == "someone"


def test_logs_the_same_scalars_as_tensorboard_and_finishes(out):
    fake = FakeWandb()
    wb = WandbLogger({}, out, project="p", wandb_module=fake)
    row = {"task/hit_rate": 0.4, "collect/reward_per_s": 12.0, "policy/imagined_reward_per_s": 9.0,
           "wm/loss": 0.01, "task/table_penetration_depth_m": 0.002, "iteration": 40, "wm/val": None}
    wb.log(row, 40)
    data, step = fake.logged[0]
    assert step == 40 and "wm/val" not in data  # non-finite values become None in metrics.jsonl and are skipped
    assert data == {k: v for k, v in row.items() if v is not None}
    wb.finish(failed=True)
    assert fake.finished == 1


def test_tensorboard_is_the_default_and_a_typo_fails():
    cfg = SimpleNamespace(logger="tensorboard")
    assert make_logger(cfg, {}, Path(".")) is None
    with pytest.raises(ValueError, match="logger"):
        make_logger(SimpleNamespace(logger="wandbb"), {}, Path("."))


def test_train_cfg_defaults_keep_wandb_off():
    pytest.importorskip("torch")
    pytest.importorskip("mujoco_warp")
    from supermimic_hope.core.trainer import TrainCfg

    cfg = TrainCfg()
    assert cfg.logger == "tensorboard" and cfg.wandb_project == "hope_supermimic"
