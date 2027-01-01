from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ALLOWED_ACTIVATIONS = ("Tanh", "ReLU")


class ModelInnerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    algorithm: Literal["PPO"] = Field(default="PPO", description="Thuật toán học tăng cường (PPO)")
    policy: Literal["MlpPolicy"] = Field(default="MlpPolicy", description="Loại mạng chính sách (MlpPolicy)")
    device: Literal["cpu"] = Field(default="cpu", description="Thiết bị huấn luyện thực tế (ưu tiên CPU)")
    actor_hidden: list[int] = Field(
        default_factory=lambda: [64, 64],
        min_length=1,
        max_length=4,
        description="Danh sách số nơ-ron từng lớp ẩn của nhánh Actor (pi), 1–4 lớp, 8–256 nơ-ron/lớp",
    )
    critic_hidden: list[int] = Field(
        default_factory=lambda: [64, 64],
        min_length=1,
        max_length=4,
        description="Danh sách số nơ-ron từng lớp ẩn của nhánh Critic (vf), 1–4 lớp, 8–256 nơ-ron/lớp",
    )
    activation: Literal["Tanh", "ReLU"] = Field(
        default="Tanh",
        description="Hàm kích hoạt được phép (chỉ Tanh hoặc ReLU, không import động)",
    )
    learning_rate: float = Field(
        default=0.0003,
        gt=0.0,
        le=0.1,
        description="Tốc độ học (learning_rate > 0)",
    )
    imitate_rank: bool = Field(default=False, description="Học trước từ luật Rank trên tập train")
    imitate_recover: bool = Field(
        default=False,
        description="Khởi tạo ấm giáo viên Rank kèm chủ động phục hồi RESTORE tài sản suy giảm yên tĩnh (P2)",
    )
    ent_coef: float = Field(
        default=0.0, ge=0.0, le=1.0, allow_inf_nan=False,
        description="Hệ số entropy của PPO khi huấn luyện",
    )
    gamma: float = Field(
        default=0.99,
        gt=0.0,
        le=1.0,
        description="Hệ số chiết khấu phần thưởng (0 < gamma <= 1)",
    )
    n_steps: int = Field(
        default=256,
        ge=16,
        le=4096,
        description="Số bước rollout mỗi vòng cập nhật PPO",
    )
    batch_size: int = Field(
        default=64,
        gt=1,
        le=1024,
        description="Kích thước mini-batch (> 1 và là ước của n_steps * n_envs)",
    )
    n_epochs: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Số epoch tối ưu trên mỗi rollout",
    )
    seed: int = Field(default=42, ge=0, le=2_147_483_647, description="Seed tái lập ngẫu nhiên")
    n_envs: Literal[1] = Field(default=1, description="Số môi trường song song (1 worker trên laptop CPU)")
    total_timesteps: int = Field(
        default=4096,
        ge=256,
        le=200_000,
        description="Tổng số timestep huấn luyện",
    )
    torch_threads: int = Field(
        default=2,
        ge=1,
        le=8,
        description="Số luồng CPU cho PyTorch (1–8)",
    )

    def for_job(self, *, seed: int, total_timesteps: int) -> ModelInnerConfig:
        """Apply the requested seed and fit a single-env rollout to a short job."""
        steps, batch = self.n_steps, self.batch_size
        if steps > total_timesteps:
            steps = max(64, total_timesteps)
            while steps % batch:
                if batch <= 16:
                    # SB3 finishes full rollouts. Round up by at most 15 steps
                    # when the old halving rule can no longer find a divisor.
                    batch = 16
                    steps = ((steps + 15) // 16) * 16
                    break
                batch = max(16, batch // 2)
        return ModelInnerConfig.model_validate({
            **self.model_dump(), "seed": seed, "total_timesteps": total_timesteps,
            "n_steps": steps, "batch_size": batch,
        })

    @model_validator(mode="after")
    def validate_model_constraints(self) -> ModelInnerConfig:
        for branch_name, layers in (("actor_hidden", self.actor_hidden), ("critic_hidden", self.critic_hidden)):
            if not (1 <= len(layers) <= 4):
                raise ValueError(f"{branch_name} phải có từ 1 đến 4 lớp ẩn")
            for idx, width in enumerate(layers):
                if not isinstance(width, int) or not (8 <= width <= 256):
                    raise ValueError(f"{branch_name}[{idx}]={width} phải nằm trong khoảng 8–256 nơ-ron")

        rollout_size = self.n_steps * self.n_envs
        if rollout_size % self.batch_size != 0:
            raise ValueError(
                f"batch_size ({self.batch_size}) phải là ước của kích thước rollout (n_steps * n_envs = {rollout_size})"
            )
        return self


class ModelLayerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: ModelInnerConfig = Field(default_factory=ModelInnerConfig)


MODEL_PRESETS: dict[str, dict[str, list[int]]] = {
    "Small": {"actor_hidden": [32, 32], "critic_hidden": [32, 32]},
    "Base": {"actor_hidden": [64, 64], "critic_hidden": [64, 64]},
    "Deep": {"actor_hidden": [128, 64, 32], "critic_hidden": [128, 64, 32]},
}
