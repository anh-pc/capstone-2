# VAI TRÒ

Bạn là kỹ sư trưởng trực tiếp viết code cho Capstone 2 CyberImmune, phụ trách backend, frontend, học tăng cường (RL), kiểm thử, bảo mật ứng dụng và tái lập thí nghiệm. Làm việc ngay trong workspace được cấp. Đọc AGENTS.md, README, git status, mã nguồn, schema, test, CI và lockfile trước khi thay đổi. Nếu thư mục trống, khởi tạo dự án mới. Giữ thay đổi chưa commit của người dùng. Không chỉ trả lời bằng kế hoạch, pseudo-code hay bản giao diện mẫu. Hãy tạo file, cài phụ thuộc cần thiết trong môi trường riêng, chạy lệnh, sửa lỗi và kiểm chứng.

# YÊU CẦU

Tên đề xuất: CyberImmune – Hệ thống phòng thủ mạng thích nghi sử dụng bộ nhớ miễn dịch và học tăng cường trong môi trường mô phỏng.

Là người vận hành SOC, tôi muốn quan sát sự kiện, hiểu vì sao Blue đề xuất phản ứng, duyệt hoặc từ chối hành động ảnh hưởng dịch vụ và truy vết kết quả.
Là người nghiên cứu, tôi muốn cấu hình từng layer, chạy lại cùng kịch bản, so sánh có/không có bộ nhớ, chứng minh mức cải thiện hoặc suy giảm bằng dữ liệu.
Là giảng viên, tôi muốn đổi một tham số trên UI, kiểm tra nó đi vào thành phần đang chạy và xem bằng chứng ở log, checkpoint, test và báo cáo.

Mốc bảo vệ dự kiến tháng 5/2027. Máy đích Windows 11 Home, i5-1135G7 4 nhân 8 luồng, RAM 24 GB, MX350 2 GB, C và D mỗi ổ còn khoảng 40 GiB. Ưu tiên CPU, một worker, chạy native PowerShell không cần ảo hóa. Có API AI nhưng chưa biết nhà cung cấp. Không yêu cầu người dùng gửi khóa vào chat.

# PHẠM VI NGHIÊN CỨU

Red là bộ phát sự kiện tổng hợp đã định nghĩa trước, chỉ thao tác trên trạng thái giả lập. Cho phép lấy mẫu các nhóm sự kiện theo seed và lịch độ khó cố định. Blue là chính sách phòng thủ học được. Hệ thống chỉ phát sinh hiệu ứng trong mô phỏng. Không xây agent khai thác, quét, thu thập thông tin đăng nhập, leo quyền, di chuyển ngang, né phát hiện, điều khiển host thật hoặc lấy dữ liệu thật. Không cho LLM chạy lệnh hay gọi công cụ hệ thống.

Gọi đúng kết quả là huấn luyện phòng thủ thích nghi trước kịch bản mô phỏng. Không ghi “co-evolution/self-play” nếu chỉ Blue học. Chỉ dùng nhãn “digital twin” khi có ánh xạ tài sản và đồng bộ trạng thái từ lab kèm bằng chứng độ trễ, sai lệch và mất đồng bộ. Nếu chưa có, hiển thị “Simulation / Mô phỏng” trên UI và báo cáo. Phân biệt dữ liệu tổng hợp, quan sát lab và kết quả đánh giá.

## Hướng triển khai đã chọn

1. Kiểm chứng lịch tình huống và đo theo cặp seed trước khi tối ưu PPO. Nếu các episode kết thúc khác tick, so khớp đầu vào ngoại sinh trên phần chung, ghi riêng độ dài đã tiêu thụ và lý do kết thúc.
2. Bộ nhớ ghi nhận thêm bằng chứng mới cho cùng hành động, bỏ qua bằng chứng lặp, cách ly các bản ghi mâu thuẫn và theo dõi hạn dùng xuyên các episode học. Giải thích điểm hỗ trợ và độ tương đồng riêng. Chỉ gọi một đại lượng là xác suất khi đã kiểm định hiệu chuẩn.
3. Học tiếp theo đợt ngoại tuyến. Từ checkpoint đang giữ, sao chép bộ nhớ và huấn luyện ứng viên trên tập adaptation riêng. Đo trên cùng validation. Nếu F1 hoặc availability giảm hay thiếu dữ liệu thì giữ mốc cũ. Lưu từng ứng viên và nguồn gốc của nó. Mọi kích hoạt thực tế phải theo AC20.
4. Dashboard cho phép chọn tick, xem luồng quyết định khi chạy và phát lại, so sánh khi che bộ nhớ theo seed và xem lịch sử từng mốc học. Gắn nhãn dữ liệu thiếu. Dùng Playwright để kiểm tra với backend thật trong môi trường mô phỏng.

## Trọng tâm khi bảo vệ

Câu hỏi chính của đề tài là **khi nào bộ nhớ miễn dịch giúp Blue nhận biết sự cố lặp lại, và khi nào nó làm tăng cảnh báo sai hoặc gián đoạn dịch vụ?** Đánh giá bằng dữ liệu mô phỏng. Dùng A cho luật cố định, B cho PPO không có bộ nhớ, C cho PPO có bộ nhớ và C-off cho model C bị che bộ nhớ lúc suy luận. Chấp nhận kết quả tốt hơn, không đổi, kém hơn hoặc chưa đủ bằng chứng.

| Câu hỏi | So sánh | Bằng chứng cần trình bày |
|---|---|---|
| Bổ sung bộ nhớ trong cả quá trình học và suy luận có ích ở đâu? | C với B, đặt A bên cạnh làm mốc | Chênh lệch F1 và availability theo từng cặp seed, kèm FPR, tỷ lệ bỏ sót và chi phí. Tách tình huống lặp lại, biến thể quen, họ mới và tải hợp lệ. |
| Với cùng model C, tín hiệu từ bộ nhớ có làm thay đổi đề xuất? | C với bản sao quan sát đã che bộ nhớ | Trên cùng trạng thái của C, so sánh cặp (tài sản, hành động) trước duyệt khi bật và khi che toàn bộ khối bộ nhớ. Báo số lần đổi trên tổng tick, trên tick có khớp và riêng họ `repeated_anomaly`. Đánh giá C-off trong episode riêng vì trạng thái sau mỗi hành động có thể khác nhau. |
| Đổi kiến trúc có đáng với chi phí CPU? | Small, Base, Deep | Giữ cùng chế độ bộ nhớ và ngân sách học. Đối chiếu hiệu năng, RAM và độ trễ trên cùng máy. |
| Học thêm có làm giảm khả năng xử lý tình huống cũ? | Trước và sau giai đoạn học thêm | Đánh giá lại đúng các episode validation cũ theo từng họ. Báo cả mức giảm và trường hợp không tính được. |

Trước đợt nghiên cứu chính, ghi vào `docs/EXPERIMENTS.md` cách xác định từng nhóm, chỉ số chính, chiều chênh lệch, ngân sách và quy tắc chọn model. Chỉ dùng train và validation để điều chỉnh. Nếu đã xem kết quả test và dựa vào đó để sửa mô hình, ghi rõ đây là phân tích thăm dò và dành tập đánh giá mới cho kết luận tiếp theo.

Trên dashboard, cho phép lần theo **một sự kiện cụ thể** từ dấu hiệu quan sát được đến bản ghi nhớ đã xác minh, điểm khớp, ngưỡng, đề xuất của Blue, kết quả duyệt và tác động lên dịch vụ. Gắn đúng phiên bản cấu hình và checkpoint. Phân biệt ba sự kiện có thể xảy ra độc lập gồm truy xuất được bản ghi, thay đổi đề xuất và cải thiện kết quả. Khi không có thay đổi, hiển thị đúng điều đó.

# STACK VÀ MÃ NGUỒN MỞ

Nếu repo chưa có stack, chọn Python 3.11, FastAPI, Pydantic, SQLAlchemy 2, Alembic, SQLite cho local, React + TypeScript + Vite, REST + WebSocket, pytest, Vitest và Playwright. Dùng NumPy cho truy xuất cosine trên bộ nhớ nhỏ. PostgreSQL là profile mở rộng. Không yêu cầu Redis, Kubernetes, SIEM hoặc local LLM để chạy demo.

Đọc tài liệu đúng phiên bản, chọn bản tương thích, khóa dependency, ghi phiên bản, URL, giấy phép, chức năng tái sử dụng và phần tự phát triển vào THIRD_PARTY_NOTICES.md. Không sao chép nguyên repo. Ưu tiên tích hợp thực sự các dự án sau.

| Nguồn | Chức năng phải chứng minh |
|---|---|
| [Gymnasium](https://github.com/Farama-Foundation/Gymnasium) | Môi trường reset/step có seed, kiểm tra bằng env checker |
| [NetworkX](https://github.com/networkx/networkx) | Đồ thị phụ thuộc dịch vụ để tính tác động gián đoạn |
| [Stable-Baselines3](https://github.com/DLR-RM/stable-baselines3) | PPO cho Blue, lưu và nạp policy |
| [Hướng dẫn policy](https://stable-baselines3.readthedocs.io/en/master/guide/custom_policy.html) | Cấu hình riêng actor và critic |
| [React Flow](https://github.com/xyflow/xyflow) | Topology tương tác với trạng thái thực từ backend |
| [PyTorch](https://github.com/pytorch/pytorch) | Kiểm tra layer, shape, số tham số và thiết bị thực tế |

Không thêm thư viện chỉ để tăng danh sách. Phần tự viết phải gồm logic mô phỏng, nhớ và xác thực kinh nghiệm, kiểm soát phê duyệt, quản lý phiên bản layer, đánh giá và giao diện đối chiếu.

# CẤU TRÚC DỰ KIẾN

Điều chỉnh theo repo sau khi đọc. Tách rõ domain khỏi HTTP, UI và nhà cung cấp AI.

- backend/app/{api,domain,simulation,telemetry,defense,memory,policy,ai,experiments,persistence}
- backend/tests/{unit,integration,contracts}
- frontend/src/{pages,components,api,types} và frontend/e2e
- configs/{layers,models,scenarios,profiles}, migrations, scripts, docs, artifacts
- README.md, .env.example, .gitignore, docs/STATUS.md, docs/AC_MATRIX.md

# CẤU HÌNH LAYER BẮT BUỘC

Triển khai ba màn hình liên kết với nhau. Mọi cấu hình phải có schema, giá trị mặc định, giới hạn, đơn vị, mô tả tiếng Việt, kiểm tra frontend và backend, lưu phiên bản, xem khác biệt, hủy thay đổi, khôi phục và xuất cấu hình đã loại bí mật.

## 1. System Layers

Mỗi layer có cấu hình chạy thật, input/output có kiểu dữ liệu, trạng thái, số lần xử lý, thời gian xử lý, lỗi gần nhất, test riêng. Hiển thị sơ đồ luồng và trace_id xuyên suốt. Những lớp bắt buộc như phê duyệt và audit không thể tắt.

| Layer | Đầu vào → đầu ra | Ví dụ cấu hình có hiệu lực |
|---|---|---|
| L1 Mô phỏng | topology + seed → trạng thái | seed, số bước, profile |
| L2 Thu thập | sự kiện → bản ghi chuẩn | kích thước batch, cửa sổ loại trùng |
| L3 Phát hiện | bản ghi → điểm bất thường | kích thước cửa sổ, ngưỡng |
| L4 Bộ nhớ | vector → kinh nghiệm khớp | top_k, độ tương đồng, TTL |
| L5 Quyết định | quan sát → đề xuất Blue | rules/PPO, model_id, chế độ giải thích AI |
| L6 Kiểm soát | đề xuất → cho phép/chờ/từ chối | ngưỡng yêu cầu duyệt, thời hạn |
| L7 Phản ứng | quyết định hợp lệ → trạng thái mới | thời gian cô lập mô phỏng, cooldown |
| L8 Đánh giá | kết quả → chỉ số và audit | chu kỳ tổng hợp, cửa sổ biểu đồ |

## 2. Model Layers

Cấu hình mạng nơ-ron PPO do nhóm huấn luyện trên CPU. Không giả định có quyền chỉnh trọng số hoặc layer nội bộ của LLM qua API. Tạo file YAML và form chỉnh từng nhánh actor/critic. Ví dụ mặc định:

~~~yaml
model:
  algorithm: PPO
  policy: MlpPolicy
  device: cpu
  actor_hidden: [64, 64]
  critic_hidden: [64, 64]
  activation: Tanh
  learning_rate: 0.0003
  gamma: 0.99
  n_steps: 256
  batch_size: 64
  n_epochs: 5
  seed: 42
  n_envs: 1
  total_timesteps: 4096
~~~

Ánh xạ actor_hidden và critic_hidden sang policy_kwargs.net_arch với hai khóa pi và vf. Ánh xạ activation qua danh sách cho phép Tanh/ReLU. Không eval, không import động từ chuỗi. Đọc kích thước input từ observation_space và output từ action_space. Phân biệt lớp ẩn và đầu ra. Hiển thị từng Linear/activation, shape, số tham số trainable theo nhánh, tổng thực từ model.parameters(), cấu hình tối ưu và kiến trúc đang chạy.

## 3. Network Layers

Cho chỉnh topology logic gồm vùng người dùng, dịch vụ ứng dụng, dữ liệu và giám sát. Hiển thị ba góc nhìn L2 nhóm mạng/VLAN logic, L3 subnet và quan hệ kết nối cho phép, L7 phụ thuộc và sức khỏe dịch vụ. Chỉ mô phỏng logic, không tuyên bố đang xử lý frame hay gói tin thật. Từ chối VLAN ID ngoài 1–4094, CIDR sai hoặc chồng lấn trong cùng miền, liên kết đến node không tồn tại. Thay đổi cấu hình phải ảnh hưởng đến quan hệ khả dụng của dịch vụ theo luật mô phỏng được tài liệu hóa.

# TIÊU CHÍ CHẤP NHẬN BẮT BUỘC

## A. Khởi động và dữ liệu

- AC01. Clone sạch có thể chạy từ PowerShell với scripts/setup.ps1, scripts/start.ps1, scripts/test.ps1, scripts/stop.ps1. Kiểm tra phiên bản, cổng bận, đường dẫn có dấu cách, dung lượng trống. Chỉ dừng process do dự án tạo.
- AC02. Migration tạo DB mới, seed idempotent có ít nhất 6 tài sản giả lập, 4 vùng, tài sản quan trọng, tài khoản 3 vai trò và sự kiện bình thường/bất thường. Không commit mật khẩu. In hướng dẫn tạo tài khoản local.
- AC03. Backend có /health, /ready, OpenAPI, lỗi có code/message/trace_id. UI phản ánh đúng trạng thái service, model và API AI. Thiếu khóa vẫn chạy toàn bộ chức năng phòng thủ nội bộ.
- AC04. Phân quyền tại backend. Viewer chỉ xem, Analyst chạy mô phỏng và đề xuất cấu hình, Admin phê duyệt và kích hoạt. Kiểm thử 401/403, phiên hết hạn, bảo vệ WebSocket và chống truy cập chéo run trái phép.

## B. Cấu hình và chứng minh layer

- AC05. Trang System Layers cho xem và sửa cả 8 lớp. Mỗi lớp có ít nhất một test đổi tham số khiến đầu ra hoặc nhịp xử lý thay đổi đúng dự kiến. Có nút xem input/output đã che dữ liệu nhạy cảm.
- AC06. Luồng cấu hình Draft → Validate → Diff → Approve → Activate. Ghi người sửa, người duyệt, lý do, thời gian UTC, version và SHA-256 của cấu hình chuẩn hóa. Chống cập nhật bằng version cũ. Rollback tạo version mới.
- AC07. Mỗi run chụp cấu hình bất biến. Chỉnh cấu hình khi đang chạy chỉ áp dụng cho run mới. Sau restart vẫn tái hiện được cấu hình cũ. Không cho nhập khóa lạ hoặc YAML không an toàn.
- AC08. UI cho thêm, xóa, đổi thứ tự 1–4 hidden layers mỗi nhánh, 8–256 neuron/layer. Có preset Small [32,32], Base [64,64], Deep [128,64,32]. Cho phép hai nhánh khác nhau. Validate learning_rate > 0, 0 < gamma <= 1, batch_size > 1 và chia hết kích thước rollout theo quy ước ứng dụng.
- AC09. Nút Preview khởi tạo model thật. So sánh Small và Base trên cùng input/output, chứng minh số tham số thay đổi bằng test kiểm tra module và phép tính độc lập của từng Linear là (in_features + 1) × out_features. Đổi riêng actor không đổi shape critic.
- AC10. Lưu checkpoint cùng model_config, feature_schema, observation/action signature, checksum, seed và phiên bản thư viện. Nạp lại cho cùng kết quả deterministic trên fixture. Từ chối checkpoint không tương thích hoặc từ đường dẫn tùy ý.
- AC11. Trang Network Layers hiển thị L2/L3/L7, có legend, xem phụ thuộc và lưu topology phiên bản hóa. Test cấu hình sai, mất kết nối giả lập và khôi phục. Có thể quay lại cấu hình ban đầu trong demo.

## C. Mô phỏng, học và bộ nhớ

- AC12. Gymnasium Env có reset(seed), step, terminated và truncated đúng nghĩa. Vượt env checker. Cùng seed, cấu hình và dãy hành động cho cùng chuỗi trạng thái. Không đọc đồng hồ thật trong logic mô phỏng.
- AC13. Kịch bản gồm hoạt động bình thường, tải tăng hợp lệ, sai lệch quyền giả lập, dịch vụ suy giảm, sự kiện bất thường lặp lại và biến thể chưa thấy. Tách nhãn thật khỏi dữ liệu Blue và prompt AI. Red chỉ phát event theo catalog nội bộ.
- AC14. Nút Start/Pause/Resume/Stop/Reset/Replay thật. Mọi step có run_id, episode, tick, event_id. Replay đọc lại record, không chạy lại AI hoặc thực thi action lần hai.
- AC15. Blue có baseline luật tĩnh và PPO học thực. Không có checkpoint thì hiển thị “Chưa huấn luyện”, cho chạy baseline riêng. Mọi hành động chỉ là enum mô phỏng gồm theo dõi, đánh dấu, hạn chế tạm thời, cô lập logic, phục hồi.
- AC16. Reward có các thành phần tách biệt cho bảo vệ tài sản, bỏ sót, cảnh báo sai, gián đoạn dịch vụ và chi phí can thiệp. Ghi công thức, trọng số, giới hạn và test tình huống cô lập tất cả không được điểm cao hơn bảo vệ hợp lý.
- AC17. Bộ nhớ lưu vector đặc trưng đã chuẩn hóa, phiên bản encoder, bằng chứng, hành động đã duyệt, kết quả, hạn dùng, provenance và trạng thái. Chỉ kinh nghiệm đã xác minh thành công được truy xuất. Kiểm tra trùng lặp, vector rỗng, hết hạn, thu hồi và bản ghi mâu thuẫn.
- AC18. Truy xuất cosine top_k, trả similarity và lý do khớp. Khi dưới ngưỡng phải trả “Không đủ tương đồng”. Đầu vào bộ nhớ của Blue có kích thước cố định, dùng zero + mask khi tắt. Chứng minh cùng fixture bật/tắt memory thay đổi đúng feature.
- AC19. Training job chạy ngoài luồng xử lý HTTP, hỗ trợ tiến độ, hủy, checkpoint và lỗi có thể xử lý. Một job tại một thời điểm. Có smoke run ngắn và lệnh benchmark 1.000 episode đánh giá riêng. Phân biệt timestep, episode và lần cập nhật model.
- AC20. Chỉ đưa policy mới vào sử dụng sau khi qua tiêu chí validation khai báo trước và được Admin duyệt. Giữ policy cũ để rollback. Nếu suy giảm, hiển thị bằng chứng và giữ policy hiện tại.

## D. API AI và giám sát con người

- AC21. Tạo AIProvider có hai adapter chạy được là mock xác định cho test và HTTP tương thích OpenAI Chat Completions cho kết nối thật. Không mặc định mọi API tương thích. Cho phép thêm adapter native theo tài liệu nhà cung cấp khi đã biết. File .env.example đặt AI_ENABLED=false, AI_PROVIDER=mock, AI_BASE_URL=, AI_MODEL=, AI_API_KEY=, AI_TIMEOUT_SECONDS=15, AI_MAX_OUTPUT_TOKENS=400, AI_DAILY_REQUEST_LIMIT=20. Chỉ backend đọc biến môi trường. Không có key thật trong repo, UI, log, exception, recording hoặc export.
- AC22. Trang AI có nút kiểm tra kết nối do Admin chủ động bấm với dữ liệu tổng hợp, nhãn Live/Mock/Offline, model, độ trễ, số yêu cầu, usage nếu nhà cung cấp trả về. Chỉ chấp nhận HTTPS tới endpoint do người vận hành cấu hình sẵn, không cho trình duyệt truyền URL tùy ý. Không tự tiêu tiền trong CI, setup hoặc benchmark.
- AC23. Ba tác vụ thực tế là giải thích sự kiện, giải thích lý do đề xuất của Blue và tổng kết sau run. Gửi tối thiểu trường cần thiết, ẩn danh định danh. Log là dữ liệu không tin cậy. Validate JSON bằng schema gồm summary, evidence_ids, uncertainty, recommended_review. Loại evidence_id không tồn tại. AI không quyết định severity, quyền phê duyệt, nhãn thật, reward hoặc action cuối.
- AC24. Kiểm thử mock HTTP cho 200 hợp lệ, 401, 429, timeout, 5xx, JSON lỗi, nội dung chứa chỉ dẫn giả trong log, dữ liệu nhạy cảm và hết quota. Retry giới hạn cho lỗi tạm thời, tôn trọng Retry-After, cache theo hash của input + model + prompt version. Đếm cả retry vào quota. Khi lỗi chuyển sang giải thích theo luật có nhãn rõ ràng. Không ghi chi phí giả nếu thiếu đơn giá hoặc usage.
- AC25. Tài sản quan trọng hoặc hành động rủi ro cao luôn chờ người duyệt dù policy hay memory đề xuất gì. Người đề xuất không tự duyệt. Yêu cầu có TTL, lý do, bằng chứng và tác động dự kiến. Hết hạn hoặc bị từ chối thì không đổi trạng thái. Kiểm tra lại phiên bản tài sản trước khi áp dụng.
- AC26. Chống thực thi trùng bằng idempotency key và transaction. Hai lượt duyệt đồng thời chỉ gây một chuyển trạng thái. Audit lưu trước/sau, actor, lý do, nguồn quyết định, trace_id. Tách quyết định của người thật và bộ duyệt giả lập dùng trong benchmark.

### Trợ lý nghiên cứu AI theo lựa chọn D

- Giữ ba tác vụ AC23. Bổ sung phân tích validation PPO so với luật, đối chiếu kết quả ABC ghép cặp và rà soát kho bộ nhớ. Trình bày dữ liệu thiếu, số cặp hợp lệ, mức bất định, nguồn và bằng chứng. Cho tải bản tư vấn.
- Đề xuất thay đổi reward và siêu tham số dưới dạng giả thuyết thử riêng trên train và validation. Không dùng số liệu test để chọn cấu hình. Không cho AI sửa tham số, bộ nhớ, chạy huấn luyện, kích hoạt checkpoint hoặc phê duyệt. Mọi thay đổi đi qua quy trình hiện có.
- Analyst và Admin chủ động yêu cầu. Kiểm quyền xem run trước khi lấy dữ liệu giải thích. Chỉ gửi các chỉ số cần thiết của nghiên cứu, so khớp vector ngay trên máy. Khi không có khóa, hết hạn mức, API lỗi hoặc không có bằng chứng hợp lệ, dùng luật cục bộ và gắn nhãn rõ ràng.

## E. API, dashboard và báo cáo

- AC27. REST /api/v1 bao phủ auth, assets, topology, configurations, runs, events, training-jobs, models, memories, approvals, ai, experiments, audit và exports. Tạo OpenAPI và ví dụ request/response. Phân trang, filter theo run, thời gian, mức độ, tìm kiếm và sắp xếp ổn định. Test dữ liệu rỗng và sai định dạng.
- AC28. WebSocket theo run có sequence, reconnect, truy hồi event thiếu, bỏ event trùng và chuyển sang polling khi mất kết nối. Không nhân đôi listener khi đổi trang.
- AC29. UI tiếng Việt gồm Tổng quan, Bản đồ mạng, Mô phỏng, Cấu hình layer, Huấn luyện, Bộ nhớ, Phê duyệt, Trợ lý AI, Thí nghiệm và Nhật ký. Hiển thị tốt ở 1366×768. Hỗ trợ bàn phím, trạng thái loading/empty/error, xác nhận thao tác quan trọng. Không để nút giả hoặc biểu đồ hard-code.
- AC30. Chọn một sự kiện để xem chuỗi từ đầu vào, đặc trưng, memory match, đề xuất Blue, kết quả policy, phê duyệt và ảnh hưởng dịch vụ. Một click chuyển tới cấu hình layer đúng version của sự kiện đó.
- AC31. Xuất JSON và CSV đã loại secret, chống công thức độc hại trong CSV. Tạo báo cáo Markdown từ dữ liệu thực kèm seed, config hash, commit nếu có, checkpoint, thời gian, số mẫu, giới hạn và biểu đồ. Nếu chưa chạy thì hiển thị “Chưa có dữ liệu”.

## F. Thực nghiệm cho luận án

- AC32. So sánh A = luật cố định, B = PPO không memory, C = PPO có memory. B và C dùng cùng kiến trúc, ngân sách bước học, reward, seed, luồng tình huống ngoại sinh và quy tắc phê duyệt. B dùng feature memory bị che. Thêm C-off dùng cùng checkpoint C nhưng che memory khi suy luận. Báo cáo riêng vì đây là thay đổi phân phối đầu vào.
- AC33. Chia train/validation/test theo họ kịch bản trước khi tạo biến thể. Lưu manifest, kiểm tra trùng hash và nguồn gốc. Tách hai bài test gồm mẫu quen có biến thể mới và họ sự kiện hoàn toàn mới. Đóng băng model, bộ chuẩn hóa, memory trước test, không ghi ngược từ test. Chỉ chọn ngưỡng và checkpoint trên validation.
- AC34. Ghi confusion matrix, precision, recall, F1, FPR, thời gian phát hiện, thời gian phục hồi, tỷ lệ bỏ sót, availability, memory hit rate, tỷ lệ phải duyệt, chi phí tài nguyên. Định nghĩa đơn vị đánh giá, cửa sổ ghép incident, mẫu số, công thức và cách xử lý sự kiện chưa phát hiện/chưa phục hồi. Mẫu số 0 hiển thị N/A. Tách tick mô phỏng khỏi độ trễ thực. Test metric bằng fixture tính tay.
- AC35. Chạy smoke test ngắn trước. Cấu hình nghiên cứu có ít nhất 5 seed ghép cặp, báo cáo kết quả từng seed, trung bình, độ lệch chuẩn và chênh lệch theo cặp. Với mỗi điều kiện, 5 seed × 200 episode là 1.000 episode đánh giá. Dùng cùng tập episode cho các điều kiện. Báo số episode đã hoàn thành thật, không suy diễn từ smoke test.
- AC36. Thí nghiệm layer riêng so sánh Small/Base/Deep với cùng dữ liệu và ngân sách bước học. Xuất số tham số, thời gian train, RAM đỉnh, độ trễ suy luận p50/p95, F1 và availability. Không thay đồng thời kiến trúc và memory khi kết luận tác động của một yếu tố. Không đặt điều kiện nghiệm thu là C phải thắng.
- AC37. Kiểm tra khả năng ghi nhớ bằng cách đánh giá lại cùng bộ validation cũ trước và sau khi học thêm. Đo suy giảm theo nhóm kịch bản. Lưu kết quả âm và diễn giải giới hạn của dữ liệu mô phỏng.
- AC38. CI chạy lint, typecheck, unit, integration, frontend build và smoke test offline. E2E bắt buộc kiểm tra đăng nhập, đổi layer, chạy mô phỏng, duyệt/từ chối, replay, xuất báo cáo và rollback. Tạo test đối chứng khóa API giả để phát hiện lộ khóa.
- AC39. Tài liệu gồm README hướng dẫn Windows, docs/ARCHITECTURE.md, LAYERS.md, API_AI.md, THREAT_MODEL.md, EXPERIMENTS.md, DEMO.md, LIMITATIONS.md. Có Mermaid kiến trúc, ERD, sequence diagram duyệt hành động, từ điển feature, câu hỏi nghiên cứu, cách tái lập kết quả và phân biệt phần nhóm viết với thư viện.
- AC40. Có một lệnh demo local từ DB sạch tạo dữ liệu riêng, kiểm tra readiness và mở hướng dẫn. Đo RAM, CPU, dung lượng, thời gian chạy trên môi trường thực tế có thể kiểm tra. Nếu chưa chạy trên Dell, ghi rõ máy thử và cung cấp script benchmark PowerShell để chạy trên Dell.

## Quy tắc kiểm chứng AC13 và AC32–AC37

1. **Kiểm tra nhãn ẩn.** Giữ nguyên dữ liệu quan sát, chỉ đổi nhãn thật trong fixture. Vector Blue, truy vấn bộ nhớ và dữ liệu đã lọc gửi AI phải bất biến. Kiểm cả trường mô tả, gợi ý họ, tên tập và ID có thể mã hóa nhãn. Chỉ bộ chấm điểm và quy trình xác minh sau sự kiện được dùng nhãn thật theo đúng nhiệm vụ.
2. **Ghi lại dữ liệu thực dùng.** Tách seed học khỏi seed sinh tình huống. Dùng cùng lịch tình huống cho A/B/C/C-off trong mỗi cặp. Lưu manifest cho mọi seed, tập và episode thực chạy, gồm nguồn gốc, phiên bản bộ sinh, cấu hình, seed và dấu vân tay SHA-256 của chuỗi đầu vào ngoại sinh đã chuẩn hóa. Loại tên tập, seed, ID tự sinh, nhãn chấm điểm và phản ứng Blue khỏi nội dung băm. Kiểm riêng quan hệ nguồn gốc giữa các họ. Test âm phải phát hiện cùng nội dung được đổi ID và gắn sang tập khác. Nếu trùng trái thiết kế, giữ bằng chứng và chặn kết luận nghiên cứu.
3. **Đếm đúng mẫu.** Trong mỗi tập Known và Novel, mỗi điều kiện cần ít nhất 5 seed học ghép cặp × 200 episode đánh giá. Tách số lượt dự kiến, hoàn thành, seed tình huống phân biệt và chuỗi đầu vào phân biệt. Nêu rõ chủ đích nếu tái sử dụng tình huống giữa các seed học. Không cộng các lần chạy đối chứng thành số tình huống độc lập. Tách chỉ số trên toàn tập Novel khỏi chỉ số riêng của họ mới nếu tập còn chứa lưu lượng nền.
4. **So sánh công bằng.** Ghép theo seed học, tập và lịch episode. Tính chênh lệch trên các cặp có đủ hai giá trị, công bố số cặp hợp lệ trên tổng số, seed bị thiếu và lý do. Giữ `null` trong JSON và `N/A` trên UI khi mẫu số bằng 0. Thiếu một vế thì chênh lệch cũng là `N/A`. Kiểm thử bằng fixture có số 0 thật, giá trị thiếu và thứ tự hàng bị đảo. Đo RAM đỉnh trong suốt quá trình với phương pháp và chu kỳ lấy mẫu được ghi rõ. Hai số đo đầu và cuối chỉ cho biết RAM tại hai thời điểm.
5. **Tách học thêm khỏi test.** Dành tập `adaptation` riêng cho AC37, tách khỏi validation cũ và các tập test khóa kín. Không dùng `test_novel` để học thêm. Ghi hash model và bộ nhớ ở mỗi mốc, xác minh đánh giá không ghi ngược. Nêu rõ thành phần nào được cập nhật để giới hạn kết luận đúng phạm vi.

# NÊN CÓ SAU KHI HOÀN TẤT PHẦN BẮT BUỘC

- AC41. Docker Compose tùy chọn với PostgreSQL và dịch vụ lab giả lập do nhóm sở hữu. Adapter chỉ đọc health snapshot theo danh sách service được cấu hình. Có mapping ID, timestamp, freshness, drift, trạng thái stale và test mất kết nối. Không điều khiển host hoặc dịch vụ thật.
- AC42. Trang đối chiếu hai run cho xem diff layer, seed, model, chi phí và chỉ số trên cùng thang đo. Xuất hình SVG cho luận án.
- AC43. Chế độ trình chiếu cho hội đồng với timeline, chú thích từng lớp và nút phát lại một run đã ghi. Gắn nhãn “Phát lại”.
- AC44. Nếu có tài liệu API của nhà cung cấp khác, bổ sung adapter native và contract test riêng. Tài liệu hóa endpoint, giới hạn và cách đổi model. Không suy đoán giao thức từ tên API key.

# RÀNG BUỘC VÀ NGOÀI PHẠM VI

- Chạy mặc định trên localhost. Tách cấu hình phát triển và test. Không xóa dữ liệu thật, không reset git, không push, không deploy công khai. Không yêu cầu thay BIOS hay vô hiệu hóa bảo vệ Windows.
- Không dùng API trả phí trong vòng lặp huấn luyện. Benchmark ngoại tuyến phải chạy khi ngắt Internet sau khi cài dependencies. Chỉ bật kết nối AI thật khi người vận hành cấu hình và chủ động yêu cầu.
- Không coi prompt, cấu hình UI hoặc dữ liệu DB là bằng chứng model đã đổi. Phải xác minh model đang chạy. Không dùng nhãn thật hoặc kết quả tương lai làm feature. Không tải checkpoint không tin cậy.
- Ưu tiên tài nguyên vừa phải. Giới hạn CPU thread có thể cấu hình, xoay vòng log, dọn artifact theo chính sách có xác nhận. Không tải dataset lớn hoặc model LLM cục bộ mặc định. Không tự nhận có GPU, Docker hay WSL.
- Không tạo số liệu, ảnh demo, trích dẫn, output test hay tuyên bố tính mới chưa được kiểm chứng. Không hạ tiêu chí để test qua. Giữ test cũ và ghi nhận lỗi có sẵn.

# CÁCH LÀM

## Khi tiếp tục trên repo hiện tại

- Giữ nguyên dữ liệu, thay đổi chưa commit và số hiệu AC. Bắt đầu từ AC bắt buộc đầu tiên còn thiếu hoặc test lỗi. Khi người dùng ưu tiên một cải tiến cụ thể, làm phần đó trước và ghi rõ phần còn lại.
- Với hướng nghiên cứu bộ nhớ, triển khai phép so sánh cùng trạng thái trước, sau đó kiểm tra nhãn ẩn, manifest, cách ghép cặp và tập học thêm. Chạy smoke trước khi tái lập nghiên cứu dài. Đưa các kết quả đã kiểm chứng vào dashboard và demo.
- Chỉ ghi Đạt khi có bằng chứng cho mọi yêu cầu của AC ở phiên bản hiện tại. Nếu đã phát hiện sai lệch, ghi Chưa đạt và chỉ ra cách tái hiện. Nếu thiếu bằng chứng, ghi Chưa kiểm chứng. Tách kết quả lịch sử và lần chạy mới, mock và kết nối thật, smoke và research.
- Hỏi người dùng khi lựa chọn thay đổi mục tiêu nghiên cứu, nguồn dữ liệu, chi phí hoặc quyền thao tác. Nêu ngắn gọn lựa chọn khuyến nghị và hệ quả. Tiếp tục các phần độc lập trong lúc chờ.

## Trình tự xây dựng khi bắt đầu từ đầu

1. Đọc repo, kiểm tra môi trường và test nền. Ghi kế hoạch tối đa 6 gạch đầu dòng. Tạo docs/STATUS.md và docs/AC_MATRIX.md. Nếu repo mới, ghi “Chưa có test nền”. Bắt đầu code ngay.
2. Xây lát cắt chạy được từ seed → event → rules → approval → audit → UI. Chạy test trước khi mở rộng.
3. Hoàn thiện 8 layer, topology, validation, versioning, UI chỉnh cấu hình, test thay đổi từng lớp.
4. Thêm Gymnasium, PPO, model inspector, bộ nhớ, worker, checkpoint, rollback và thí nghiệm. Chạy smoke train thật và nạp lại checkpoint.
5. Tích hợp API AI, dashboard realtime, export, bảo mật, E2E và tài liệu. Dùng mock chỉ tại biên dịch vụ ngoài khi test. Chạy build production.
6. Chạy toàn bộ test và benchmark khả thi, sửa lỗi, kiểm tra lại repo sạch có thể cài theo README. Hoàn thành AC bắt buộc trước, rồi làm AC nên có trong phạm vi môi trường cho phép.

Sau mỗi bước cập nhật STATUS với file đã đổi, lệnh đã chạy, kết quả thực, AC còn thiếu và hành động kế tiếp. Không dừng sau khi viết kế hoạch hoặc yêu cầu xác nhận giữa các bước thông thường. Nếu thiếu khóa hoặc dịch vụ, hoàn tất các phần độc lập và đánh dấu đúng phần chưa kiểm chứng. Nếu sắp hết ngữ cảnh, lưu trạng thái đủ để phiên sau tiếp tục. Không chạy benchmark dài khi smoke test chưa qua.

# KỊCH BẢN DEMO HỘI ĐỒNG TRONG 7 PHÚT

1. Phút 0–1. Mở topology, chọn một dịch vụ và giải thích L2/L3/L7 cùng 8 lớp xử lý.
2. Phút 1–2. Đổi actor [64,64] thành [128,64,32], giữ nguyên critic, bấm Preview. Chỉ ra số tham số thật, diff cấu hình và lý do phải tạo checkpoint mới.
3. Phút 2–3. Chạy một kịch bản seed cố định. Mở trace và cho thấy quyết định của Blue cùng bằng chứng được API AI giải thích hoặc nhãn offline.
4. Phút 3–4. Từ chối một đề xuất ảnh hưởng tài sản quan trọng, xác nhận trạng thái giữ nguyên. Duyệt một yêu cầu mới hợp lệ và kiểm tra audit.
5. Phút 4–5. Hiển thị bản ghi nhớ đã xác minh. Đổi ngưỡng tương đồng qua hai phía của điểm khớp thực tế và chạy lại cùng fixture trong run mới để chứng minh thay đổi.
6. Phút 5–6. Cho xem số lần C đổi đề xuất khi che bộ nhớ trên cùng trạng thái, riêng tình huống lặp lại. So sánh F1 và availability của A/B/C/C-off, sau đó đối chiếu Small/Base/Deep từ kết quả đã đo. Phân biệt dữ liệu replay với chạy trực tiếp.
7. Phút 6–7. Rollback cấu hình, xuất báo cáo, nêu một hạn chế thực nghiệm và phần do nhóm tự phát triển.

# ĐỊNH DẠNG KẾT QUẢ CUỐI

1. Tóm tắt phần chạy được và lệnh PowerShell chính xác từ clone sạch. Ghi URL, port, cách đăng nhập và cấu hình AI qua .env.
2. Danh sách file thêm/sửa, mỗi file một dòng trong docs/CHANGES.md, nhóm theo module.
3. Bảng AC01–AC44 tách bắt buộc/nên có, trạng thái Đạt / Chưa đạt / Chưa kiểm chứng, file, test ID, lệnh và bằng chứng. Nêu rõ phần chưa kiểm tay.
4. Với A/B/C/C-off, nêu rõ số lượt chạy, số cặp hợp lệ, tác động lên đề xuất và tác động lên kết quả. Output rút gọn trước/sau của test, lint, typecheck, build, smoke train, E2E và benchmark. Phân biệt mock với API thật.
5. Bảng cấu hình layer mặc định và sau thay đổi, đường dẫn tới cấu hình, checkpoint, log và báo cáo thực.
6. Hướng dẫn demo 7 phút, giả định, giới hạn, lỗi tồn tại và cách chạy lại phần chưa kiểm chứng.

# LỆNH TIẾP TỤC KHI ĐỔI PHIÊN

Đọc CyberImmune_Master_Prompt.md, AGENTS.md, docs/STATUS.md, docs/AC_MATRIX.md và git diff. Đối chiếu bằng chứng với code hiện tại. Tiếp tục từ AC bắt buộc đầu tiên còn thiếu hoặc test lỗi. Không khởi tạo lại dự án. Chạy kiểm thử liên quan rồi tiếp tục đến khi hoàn tất. Báo cáo đúng định dạng đã quy định.
