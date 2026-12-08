# Hướng dẫn cấu hình GitHub Actions CI/CD (1 lần duy nhất)

Tài liệu này hướng dẫn cấu hình hoàn chỉnh hệ thống tự động kiểm thử (**CI**) và tự động triển khai lên Google Cloud VPS `dinox-server` (**CD** — `https://timlai.io.vn`).

---

## Tổng quan luồng hoạt động

1. **Khi tạo Pull Request vào `main` hoặc push lên `main`:**
   - Workflow [ci.yml](../.github/workflows/ci.yml) tự chạy 4 job song song:
     - `backend-lint-and-unit`: `ruff check`, `ruff format --check`, `make test` (272+ unit tests)
     - `backend-integration`: dựng PostgreSQL 16 (`PostGIS` + `pgvector`) + Redis 7 bằng `docker-compose.test.yml` rồi chạy `make test-integration`
     - `frontend-lint-and-build`: `npm ci`, `npm run lint`, `npm run build`
     - `docker-compose-validate`: kiểm tra cú pháp các file `docker-compose*.yml`
2. **Khi `CI` trên nhánh `main` đạt trạng thái xanh (`success`):**
   - Workflow [deploy.yml](../.github/workflows/deploy.yml) tự kích hoạt, kết nối SSH tới VPS và chạy [deploy_vps.sh](../scripts/deploy_vps.sh):
     - Kéo code mới nhất từ `origin/main` (giữ nguyên `backend/.env` và `weights/`)
     - Chỉ rebuild những container thực sự có thay đổi (không build lại `gdino`/`ocr` nặng nếu không cần)
     - Khởi chạy lại với `FRONTEND_PORT=8080` (bảo toàn Caddy HTTPS cổng 80/443)
     - Chạy `alembic upgrade head`
     - Smoke test `http://127.0.0.1:8080/api/categories` và `https://timlai.io.vn/api/categories`
     - Dọn image dangling (`docker image prune -f`)

---

## Bước 1: Chuẩn bị trên VPS (`dinox-server`)

SSH vào VPS và thực hiện 1 lần:

### 1.1. Tạo SSH Deploy Key riêng cho GitHub Actions
```bash
ssh-keygen -t ed25519 -C "github-actions-deploy" -f ~/.ssh/github_actions_deploy -N ""
cat ~/.ssh/github_actions_deploy.pub >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

In private key ra để copy (sau khi dán xong vào GitHub Secrets thì xóa màn hình terminal):
```bash
cat ~/.ssh/github_actions_deploy
```

### 1.2. Kiểm tra VPS kéo Git không cần nhập mật khẩu
Vào thư mục dự án trên VPS (mặc định `~/dino-x`):
```bash
cd ~/dino-x
git fetch origin main
docker compose ps
```
- Nếu repo GitHub đang là **Private** và `git fetch` hỏi username/password:
  1. Tạo thêm 1 Deploy Key (chỉ đọc) hoặc chuyển remote sang SSH (`git remote set-url origin git@github.com:Hungaiden/dino-x.git`).
  2. Dán public key của VPS (`cat ~/.ssh/id_ed25519.pub`) vào **GitHub Repo → Settings → Deploy keys** (tích *Read-only*).
- Đảm bảo user SSH chạy được `docker compose ps` không cần `sudo` (nếu cần, chạy `sudo usermod -aG docker $USER` rồi đăng nhập lại).

---

## Bước 2: Khai báo GitHub Secrets

Trên GitHub Repository → **Settings → Secrets and variables → Actions → New repository secret**, thêm:

| Tên Secret | Bắt buộc | Giá trị |
| :--- | :---: | :--- |
| `VPS_HOST` | Có | `35.247.153.110` |
| `VPS_USER` | Có | Tên user SSH trên VPS (ví dụ `hung`) |
| `VPS_SSH_KEY` | Có | Toàn bộ nội dung private key từ `~/.ssh/github_actions_deploy` (gồm cả dòng `BEGIN` và `END`) |
| `VPS_PORT` | Không | Mặc định `22` (chỉ thêm nếu bạn đổi cổng SSH) |
| `VPS_APP_DIR` | Không | Mặc định `~/dino-x` (chỉ thêm nếu code nằm ở thư mục khác) |

---

## Bước 3: Bật Branch Protection cho nhánh `main` (Khuyên dùng)

Trên GitHub Repository → **Settings → Branches → Add branch protection rule**:
- **Branch name pattern:** `main`
- Tích **Require a pull request before merging**
- Tích **Require status checks to pass before merging** và chọn cả 4 check:
  - `Backend Lint & Unit Tests`
  - `Backend Integration Tests (Postgres + Redis)`
  - `Frontend Lint & Build`
  - `Docker Compose Config Validate`

---

## Cách deploy thủ công khi cần (Workflow Dispatch)

Vào tab **Actions → Deploy to Production VPS → Run workflow**:
- `rebuild_ai`: chọn `true` nếu muốn ép rebuild lại 2 container AI nặng (`gdino`, `ocr`).
- `run_migrations`: mặc định `true` (tắt nếu chỉ hotfix nhỏ không đổi DB).
