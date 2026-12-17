# Đặc tả Các Tầng Cấu hình & Từ điển Đặc trưng (`LAYERS.md`)

## 1. Tám lớp hệ thống (System Layers: L1–L8)

| Lớp | Vai trò | Đầu vào → Đầu ra | Tham số hiệu lực | Bắt buộc |
|---|---|---|---|---|
| **L1 Mô phỏng** | Sinh sự kiện tổng hợp theo seed | `TopologyConfig + Seed` → `SyntheticEvent[]` | `seed`, `max_ticks`, `profile`, `scenario` | Có |
| **L2 Thu thập** | Chuẩn hóa, gom lô, loại trùng | `SyntheticEvent[]` → `NormalizedRecord[]` | `enabled`, `batch_size`, `dedup_window_ticks` | Tùy chọn |
| **L3 Phát hiện** | Điểm bất thường trượt EWMA | `NormalizedRecord[]` → `DetectionScore[]` | `enabled`, `window_size`, `threshold` | Tùy chọn |
| **L4 Bộ nhớ** | Truy xuất cosine trên kinh nghiệm đã xác minh | `FeatureVector` → `MemoryQueryResult` | `enabled`, `top_k` (1–3), `min_similarity`, `ttl_ticks` | Tùy chọn |
| **L5 Quyết định** | Đề xuất hành động Blue | `Observation + Memory` → `BlueProposal` | `mode` (`rules`/`ppo`), `model_id`, `ai_explain_mode` | Có |
| **L6 Kiểm soát** | Cổng rủi ro & phê duyệt con người | `BlueProposal + Context` → `ControlOutcome` | `approval_risk_threshold`, `approval_ttl_seconds` | **Không thể tắt** |
| **L7 Phản ứng** | Thực thi enum mô phỏng lên trạng thái giả lập | `AuthorizedAction` → `AssetRuntimeState` | `isolation_duration_ticks`, `cooldown_ticks` | Có |
| **L8 Đánh giá** | Tổng hợp chỉ số và ghi Audit bất biến | `StepOutcome` → `Metrics + AuditLog` | `aggregate_every_ticks`, `chart_window` | **Không thể tắt** |

Quy trình quản lý phiên bản: `Draft → Validate → Diff → Approve (Admin != Author) → Activate → Rollback (tạo phiên bản mới)`. Mọi phiên mô phỏng chụp bản sao bất biến `config_snapshot` kèm SHA-256 chuẩn hóa; chỉnh sửa cấu hình khi đang chạy chỉ ảnh hưởng tới run mới.

---

## 2. Cấu hình mạng PPO (Model Layers)

- Cấu hình YAML tại `configs/models/{small,base,deep}.yaml`.
- Ánh xạ trực tiếp sang Stable-Baselines3 `policy_kwargs={"net_arch": {"pi": actor_hidden, "vf": critic_hidden}, "activation_fn": ACTIVATION_MAP[activation]}`.
- Danh sách hàm kích hoạt cho phép (allowlist): `Tanh`, `ReLU`. **Không dùng `eval`, không import động từ chuỗi.**
- Ràng buộc kiểm chứng: 1–4 lớp ẩn mỗi nhánh, 8–256 nơ-ron/lớp, `learning_rate > 0`, `0 < gamma <= 1`, `batch_size > 1`, `(n_steps * n_envs) % batch_size == 0`, `device = cpu`, `n_envs = 1`.
- Kiểm chứng số tham số độc lập cho từng lớp `nn.Linear`: `params = (in_features + 1) * out_features`, đối chiếu bằng tổng `sum(p.numel() for p in policy.parameters() if p.requires_grad)`.

---

## 3. Topology logic (Network Layers) & Luật tính độ khả dụng dịch vụ

- 4 vùng mặc định: `user` (VLAN 10, `10.10.10.0/24`), `app` (VLAN 20, `10.10.20.0/24`), `data` (VLAN 30, `10.10.30.0/24`), `monitoring` (VLAN 40, `10.10.40.0/24`).
- 7 tài sản giả lập: `ws-01`, `ws-02`, `web-01`, `api-01`, `db-01` (**critical**), `file-01`, `siem-01`.
- Chỉ mô phỏng logic, **không xử lý frame L2 hay gói tin L3 thật**.
- **Luật tính độ khả dụng dịch vụ L7 (NetworkX):**
  1. Một nút khỏe mạnh khi `health >= 0.5` và không ở trạng thái `isolated`.
  2. Một dịch vụ L7 khả dụng khi nút điểm vào và toàn bộ các nút phụ thuộc trong đồ thị L7 đều khỏe mạnh, đồng thời mọi cạnh phụ thuộc đều có đường đi hợp lệ trên đồ thị L3 đang hoạt động (không đi qua nút bị cô lập).
  3. Nếu bất kỳ nút tham gia nào ở trạng thái `restricted`, công suất dịch vụ giảm còn `50%` (`0.5`); nếu mất đường đi/cô lập/suy giảm sức khỏe `< 0.5`, công suất bằng `0%` (`0.0`).
  4. Độ khả dụng toàn hệ thống = tổng có trọng số `Σ(weight_i * capacity_i) / Σ(weight_i)`.

---

## 4. Từ điển đặc trưng đầu vào Blue (Observation Space – 96 chiều `float32`, `[0.0, 1.0]`)

> **Tách biệt nhãn thật (AC13):** Các trường `ground_truth`, `malicious`, `compromise_level`, `incident_id` tuyệt đối không xuất hiện trong vector quan sát của Blue hoặc prompt AI.

| Khối | Số chiều | Chi tiết từng đặc trưng |
|---|---|---|
| **Trạng thái 8 slot tài sản** | `8 × 9 = 72` | Với mỗi slot: `anomaly_score`, `event_rate_norm`, `priv_anomaly`, `error_rate`, `health`, `is_restricted`, `is_isolated`, `criticality_norm` (`0.25/0.5/0.75/1.0`), `slot_mask` (`1.0` nếu tồn tại, `0.0` nếu padding) |
| **Toàn cục** | `2` | `tick_frac` (`tick / max_ticks`), `availability` (`0.0–1.0`) |
| **Khối bộ nhớ miễn dịch** | `22` | 3 slot top-k × (`similarity` + one-hot 5 hành động = 6 chiều) = `18`, cộng `hit_mask` (`3`), cộng cờ `memory_enabled` (`1`). Khi bộ nhớ tắt hoặc bị che (Condition B / C-off), toàn bộ 22 chiều = `0.0`. |

**Không gian hành động (Action Space):** `Discrete(40)` = `8 slot tài sản × 5 hành động enum` (`MONITOR`, `FLAG`, `RESTRICT_TEMP`, `ISOLATE_LOGICAL`, `RESTORE`). Slot padding không có tài sản ánh xạ thành no-op kèm phạt nhỏ `0.15`.

---

## 5. Công thức phần thưởng tách thành phần (Reward – AC16)

$$r_t = \text{clip}\Big(w_{\text{protect}}\cdot C_t - w_{\text{miss}}\cdot E_t - w_{\text{fp}}\cdot FP_t - w_{\text{disrupt}}\cdot(1 - A_t) - w_{\text{cost}}\cdot \sum \text{cost}(a_t),\; -10,\; 10\Big)$$

Trọng số mặc định (`configs/profiles/*.yaml`):
- `w_protect = 2.5` (số sự cố độc hại được ngăn chặn ở tick `t`)
- `w_miss = 2.0` (số sự cố leo thang do bỏ sót)
- `w_fp = 0.9` (số hành động can thiệp lên tài sản không có sự cố)
- `w_disrupt = 1.8` (tác động gián đoạn dịch vụ `1 - availability`)
- `w_cost = 0.2` (chi phí hành động: `MONITOR=0.0`, `FLAG=0.1`, `RESTRICT_TEMP=0.4`, `ISOLATE_LOGICAL=1.0`, `RESTORE=0.2`)
