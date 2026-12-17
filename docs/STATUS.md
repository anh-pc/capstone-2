# CyberImmune – Trạng thái triển khai (STATUS)

## Test nền
- Chưa có test nền (dự án khởi tạo mới trên `d:\cap2`).

## Tiến độ hiện tại
- Đã hoàn tất triển khai toàn bộ hệ thống Backend, Frontend, CLI, PowerShell scripts (UTF-8 BOM), CI workflow, kiểm thử unit/integration/contract/Vitest/Playwright E2E, tài liệu chuyên sâu và chạy xong toàn bộ thực nghiệm luận án (`abc` 5 seed × 200 ep, `arch`, `forgetting`) + `benchmark.ps1` trực tiếp trên máy đích Dell Vostro 15 3510 (i5-1135G7, RAM 23.74 GiB).

## Lệnh đã chạy & kết quả thực
- `uv run ruff check .`: PASS (`All checks passed!`).
- `uv run mypy app`: PASS (`Success: no issues found in 71 source files`).
- `uv run pytest -q`: PASS (**36 passed**).
- `npm run lint` / `npx tsc --noEmit` / `npx vitest run` / `npm run build`: PASS (0 lỗi, 0 cảnh báo, 3/3 Vitest, build `dist/` 2.44s).
- `npx playwright test`: PASS (`1 passed`, 31.1s).
- `uv run python -m app.cli train --profile smoke --timesteps 1024`: PASS (`train_seconds=1.635s` ≈ 626.3 env-steps/s, model `ppo-smoke-s42-0d9464bb`).
- `uv run python -m app.experiments.runner --profile research --suite abc`: PASS (`abc-research-20261217T170711Z-2e32ba`, 5 seeds × 200 ep = 1.000 ep/điều kiện trên Known & Novel).
- `uv run python -m app.experiments.runner --profile research --suite arch`: PASS (`arch-research-20261217T171320Z-3c7fe4`, Small 9,673 / Base 23,401 / Deep 46,857 params).
- `uv run python -m app.experiments.runner --profile research --suite forgetting`: PASS (`forgetting-research-20261217T171405Z-4aeec8`).
- `scripts\benchmark.ps1`: PASS (`benchmark_20261217T171527Z.json`: 1.000 ep eval trong 15.999s, `.venv` 763.13 MB, `artifacts` 2.48 MB).
- Kiểm chứng bản sao clone sạch trong đường dẫn có dấu cách (`D:\cyber immune clone`): `setup.ps1` + `test.ps1` + `start.ps1`/`/ready`/`stop.ps1` + `demo.ps1 -NoBrowser`/`/ready`/`stop.ps1` đều PASS (exit 0) và đã dọn dẹp thư mục tạm.

## Trạng thái hoàn tất
- Toàn bộ AC bắt buộc **AC01–AC40** đã triển khai và kiểm chứng (ghi chú rõ AC22/AC24 kiểm chứng bằng MockTransport/Offline, chưa gọi API AI trả phí thật).
- Phần nên có: **AC42**, **AC43** Đạt; **AC41** Đạt ở tầng Lab Adapter unit test, Chưa kiểm chứng Docker runtime do máy không cài Docker; **AC44** đã tài liệu hóa quy trình mở rộng native adapter (Chưa đạt vì chưa có tài liệu nhà cung cấp cụ thể).
