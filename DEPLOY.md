# 部署到服务器

一台装了 Docker 的 Linux 服务器，加一个域名，就能让朋友通过 `https://你的域名` 使用。
HTTPS 证书由 Caddy 自动申请和续期。

```
浏览器 ──HTTPS──> caddy ──/api/*、/images/*──> backend (FastAPI, :8000)
                        └─其他页面────────────> frontend (Next.js, :3000)
```

## 1. 准备

- 服务器：建议 2 核 4G 以上（衣物分割模型在 CPU 上跑），硬盘 10G 以上。
- 装好 Docker（含 `docker compose`）。
- 域名的 A 记录指向服务器 IP；防火墙放行 80 和 443 端口。
- 服务器在中国大陆的话，域名需要先完成 ICP 备案，否则 80/443 会被拦截。

## 2. 上传代码和数据

```bash
git clone <你的仓库地址> clotheswear && cd clotheswear
```

**带上现有衣橱**：把本机的 `data/` 整个拷过去（数据库、照片、模型，约 1.2G）：

```bash
rsync -av --exclude 'wardrobe.db.bak*' --exclude backups --exclude _trash data/ 服务器:clotheswear/data/
```

**全新开始**：不拷 `data/`，第 4 步再下载模型。

容器里以 uid 1000 运行，`data/` 要让它可写：

```bash
mkdir -p data && sudo chown -R 1000:1000 data
```

## 3. 配置

```bash
cp .env.example .env
```

必须填的：

| 变量 | 说明 |
|---|---|
| `DOMAIN` | 你的域名 |
| `CW_SECRET_KEY` | 加密 API Key 的密钥。**带了旧数据**：填本机 `data/secret.key` 文件的内容，否则已保存的 Key 解不开；**全新开始**：`openssl rand -base64 32` 生成。填好后服务器上的 `data/secret.key` 可以删掉 |
| `CW_INVITE_CODE` | 建议设置，只有知道邀请码的人才能注册 |

`CW_COOKIE_SECURE=1` 和 `CW_CORS_ORIGINS` 已在 `docker-compose.yml` 里按域名设好。其他变量见 README 的「多用户与账号」。

`.env` 里有密钥，不要提交到 git（已在 `.gitignore` 里）。

## 4. 启动

```bash
docker compose up -d --build
```

全新开始时，下载衣物分割模型（约 900MB，只需一次）：

```bash
docker compose run --rm backend python -m backend.download_models
```

打开 `https://你的域名`：
- 带了旧数据：用原来的账号登录。
- 全新开始：第一个注册的账号就是管理员。

然后在「审美档案与 AI 设置」里填好管理员自己的 AI Key 和试穿 Key。没填自己 Key 的朋友会按每日额度借用它们。

## 5. 日常管理

- **朋友忘了密码**：设置页最下面「用户管理」→ 重置密码，把临时密码私下发给 TA，TA 登录后会被要求设新密码。
- **管理员自己忘了密码**：

  ```bash
  docker compose exec backend python -m backend.reset_password 你的用户名
  ```

- **停用某个账号**：「用户管理」→ 停用（数据保留，可以再启用）。
- **看日志**：`docker compose logs -f backend`
- **更新版本**：

  ```bash
  git pull && docker compose up -d --build
  ```

## 6. 备份

`data/` 就是全部数据。在自动备份做好之前，至少定期手动打包一份到服务器以外的地方：

```bash
docker compose exec backend python -c "import sqlite3; s=sqlite3.connect('data/wardrobe.db'); d=sqlite3.connect('data/wardrobe-backup.db'); s.backup(d)"
tar czf clotheswear-$(date +%F).tgz --exclude data/models data/ .env
```

`.env` 里的 `CW_SECRET_KEY` 要和数据一起备份，丢了它，已保存的 API Key 就要全部重填。

## 已知限制

- 后端只跑一个进程：试穿任务和登录限次记录都在内存里，重启会清空进行中的试穿任务。
- 数据库是 SQLite，几十个人同时用没问题，再多建议换 PostgreSQL。
