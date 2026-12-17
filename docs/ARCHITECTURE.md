# Kiến trúc Hệ thống CyberImmune (`ARCHITECTURE.md`)

## 1. Kiến trúc tổng thể (Simulation – Local Single-Port)

```mermaid
flowchart LR
    UI["React + TypeScript + Vite + React Flow (Port 8000 SPA)"]
    API["FastAPI REST /api/v1 & WebSocket /ws"]
    AUTH["JWT HS256 + Argon2 + RBAC (Viewer/Analyst/Admin)"]
    PIPE["8-Layer Pipeline (L1 -> L8) + RunManager"]
    SIM["SimulationEngine + RedSyntheticGenerator + NetworkX Topology"]
    MEM["Immune MemoryBank (NumPy Cosine)"]
    RL["SB3 PPO + PyTorch Inspector + Spawn Training Worker"]
    CTRL["L6 Control Gate + Atomic SQLite/PG Approval Service"]
    AI["AIProvider (Mock / OpenAI-Compat HTTPS + Redaction + Cache + Fallback)"]
    DB["SQLite WAL / Optional PostgreSQL + Alembic"]
    CKPT["artifacts/checkpoints (SHA-256 Verified)"]

    UI <--> API
    API --> AUTH
    API --> PIPE
    API --> RL
    API --> AI
    PIPE --> SIM
    PIPE --> MEM
    PIPE --> CTRL
    PIPE --> DB
    CTRL --> DB
    RL --> SIM
    RL --> CKPT
    AI --> DB
```

## 2. Sơ đồ quan hệ dữ liệu (ERD)

```mermaid
erDiagram
    USERS {
        string id PK
        string username UK
        string password_hash
        string role
    }
    ZONES ||--o{ ASSETS : contains
    ZONES {
        string id PK
        string name
        int vlan_id
        string cidr
    }
    ASSETS {
        string id PK
        string zone_id FK
        string ip
        string criticality
        int version
        float health
        string status
    }
    CONFIG_VERSIONS {
        string id PK
        string kind
        int version
        string status
        string sha256
        string author
        string approver
    }
    RUNS ||--o{ STEP_RECORDS : emits
    RUNS ||--o{ APPROVAL_REQUESTS : creates
    RUNS {
        string id PK
        string owner_username
        boolean shared
        string status
        int seed
        json config_snapshot
    }
    STEP_RECORDS {
        string id PK
        string run_id FK
        int seq
        int tick
        string event_id
        string trace_id
        string asset_id
    }
    APPROVAL_REQUESTS {
        string id PK
        string run_id FK
        string asset_id
        int asset_version_at_request
        string action
        string status
        string idempotency_key UK
    }
    MEMORIES {
        string id PK
        string encoder_version
        string approved_action
        string status
        int support_count
    }
    TRAINING_JOBS ||--o| MODEL_CHECKPOINTS : produces
    TRAINING_JOBS {
        string id PK
        string status
        int total_timesteps
        int current_timesteps
        string model_id
    }
    MODEL_CHECKPOINTS {
        string id PK
        string status
        string checksum
        string feature_schema_hash
    }
    AUDIT_LOGS {
        string id PK
        string actor
        string action_type
        string resource_id
        string decision_source
        string trace_id
    }
```

## 3. Biểu đồ tuần tự phê duyệt hành động rủi ro cao (Human-in-the-Loop)

```mermaid
sequenceDiagram
    participant Sim as L1-L5 Simulation & Blue
    participant L6 as L6 Control Gate
    participant DB as SQLite/PG (Atomic Transaction)
    participant Admin as SOC Admin (UI)
    participant L7 as L7 Simulated Response
    participant Mem as L4 Immune Memory

    Sim->>L6: BlueProposal(asset=db-01, action=ISOLATE_LOGICAL)
    L6->>DB: INSERT approval_requests (status=pending, asset_version=v, TTL, idempotency_key)
    Note over L6,Admin: Tài sản trọng yếu hoặc hành động cô lập luôn chờ người duyệt
    Admin->>DB: POST /api/v1/approvals/{id}/approve (actor != proposer)
    DB->>DB: Check asset.version == asset_version_at_request
    DB->>DB: Atomic UPDATE WHERE id=? AND status='pending' AND expires_at>now
    alt rowcount == 0 (đồng thời / hết hạn)
        DB-->>Admin: 409 APPROVAL_CONFLICT (không đổi trạng thái)
    else rowcount == 1
        DB->>DB: INSERT audit_logs (before/after, actor, decision_source=human, trace_id)
        DB-->>Admin: 200 APPROVED (hoặc STALE nếu version tài sản đã đổi)
        L7->>DB: Tick tiếp theo đọc approval APPROVED chưa áp dụng
        L7->>L7: Thực thi trên AssetRuntimeState giả lập + tăng asset.version
        L7->>Mem: Nếu availability >= 0.5 -> lưu kinh nghiệm VERIFIED
    end
```

## 4. Phân tách phần nhóm tự phát triển và thư viện mã nguồn mở

- **Thư viện tái sử dụng trực tiếp:** Gymnasium (chuẩn interface RL), Stable-Baselines3 (thuật toán PPO), PyTorch (mạng MLP & kiểm tra tham số), NetworkX (đồ thị hướng tính đường đi L3/phụ thuộc L7), React Flow (hiển thị topology tương tác), FastAPI/SQLAlchemy/Alembic (REST, WebSocket, ORM, migration), NumPy (tính cosine).
- **Phần nhóm tự thiết kế và lập trình:** Toàn bộ `SimulationEngine`, catalog sự kiện tổng hợp Red + chia split chống rò rỉ dữ liệu, kiến trúc 8 System Layers có thống kê runtime và luồng phiên bản cấu hình bất biến, `MemoryBank` (xác minh, loại trùng, phát hiện mâu thuẫn, TTL, đóng băng), cổng kiểm soát L6 và phê duyệt đồng thời an toàn, hàm reward tách thành phần, cổng kiểm tra checksum checkpoint, `AIProvider` ẩn danh hóa + quota + fallback, harness thực nghiệm luận án và toàn bộ giao diện SOC tiếng Việt.
