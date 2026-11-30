# ATELIER CLOTHESWEAR · 本地私人数字衣橱与明日穿搭造型室

一个运行在本地、采用 **杂志画报极简风（Editorial Minimalist）** 的智能衣橱与明日穿搭推荐网页应用。

> 只想自己在电脑上用、不需要账号？请用 **[本地单人版（`local` 分支）](../../tree/local)**：免注册登录，`./start.sh` 一键启动，填好 API Key 即可使用。

## 核心功能

1. **智能衣橱入库与管理**：
   - 上传现实生活中的衣物照片，自动剥离杂乱背景生成**透明底抠图**，同时保留原图可随时一键切换。
   - 自动提取主辅色调、色温（冷调/暖调/中性）、6大标准品类（上衣、外套、下装、连身/裙装、鞋履、包袋配饰）、材质、版型与适宜温区。
2. **个人审美、身材与色彩季型档案**：
   - 记录身高体重、身形特征（H型/梨形/沙漏型/苹果型/倒三角）、肤色冷暖季型、偏好风格与避雷项。
   - 配置常驻城市，自动拉取**明天**当地真实天气、温差与降水概率。
   - 支持上传个人标准全身照，用于合成虚拟试穿与上身比例画报。
3. **“明日穿搭”AI 造型师引擎**：
   - 内置四大造型师黄金法则（三色同色系/冷暖呼应、上下廓形比例平衡、材质肌理碰撞、早晚温差叠穿）。
   - 支持**对话式微调**（例如输入“换双运动鞋”、“明天降温换件保暖外套”），实时从衣橱替换单品。
4. **交互式 Lookbook 拼贴画布 & 上身预览画报**：
   - 自由拖拽、缩放、旋转单品排版，或一键合成上身预览画报。
5. **穿搭日历与闲置唤醒**：
   - 一键锁定明日穿搭写入日历，自动累计单品穿着次数，并在冷却期内避免重复推荐；提供「高频挚爱榜」与「压箱底唤醒榜」。
6. **双模 AI 驱动自由切换**：
   - 在界面中自由切换 **通用 OpenAI 兼容接口**（预置硅基流动 SiliconFlow、阿里云百炼 Qwen-VL、OpenRouter、OpenAI 官方）与 **本地 Ollama 模型**；未配置 Key 时自带「本地审美规则引擎」保底运行。

## 本地部署

### 环境要求

| 依赖 | 版本 |
|---|---|
| Python | 3.9+（推荐 3.11，与 Docker 镜像一致） |
| Node.js | 18+（含 npm） |
| 磁盘 | 约 1 GB（ONNX 分割模型） |

macOS / Linux 均可；Windows 建议用 WSL2。

### 1. 克隆仓库

```bash
git clone <仓库地址> ClothesWear
cd ClothesWear
```

### 2. 安装后端依赖

```bash
python3 -m venv .venv
./.venv/bin/pip install -r backend/requirements.txt
```

### 3. 下载抠图 / 分割模型

模型不随仓库分发，首次运行前下载到 `data/models/`（默认走 hf-mirror.com，失败自动回退 huggingface.co）：

```bash
./.venv/bin/python -m backend.download_models
```

不下载也能启动，但上传衣物时的自动抠图、品类识别会退化或不可用。

### 4. 安装前端依赖

```bash
cd frontend && npm install && cd ..
```

### 5. 启动

一键启动（后端 + 前端）：

```bash
./start.sh
```

或分别启动：

```bash
./.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
cd frontend && npm run dev
```

浏览器打开 <http://localhost:3000>。前端通过 Next.js rewrites 把 `/api/*`、`/images/*` 转发到 `http://127.0.0.1:8000`（可用环境变量 `BACKEND_ORIGIN` 修改）。

### 6. 首次使用

1. **注册第一个账号**——它自动成为管理员。
2. 进入「设置」页，填写你自己的 AI 服务 API Key（SiliconFlow / 阿里云百炼 / OpenRouter / OpenAI 等 OpenAI 兼容接口，或本地 Ollama）。不填也能用，会走内置的本地规则引擎。
3. 如需虚拟试穿，在设置页「试穿」卡片里配置试穿服务的 Key。

> **关于 API Key 安全**：仓库里不包含任何真实 Key。你在界面里填的 Key 加密后存进本地 `data/wardrobe.db`，密钥在 `data/secret.key`（或环境变量 `CW_SECRET_KEY`）。整个 `data/` 目录和 `.env` 都在 `.gitignore` 中，不会被提交。

### 运行测试

```bash
./.venv/bin/pip install -r backend/requirements-dev.txt
./.venv/bin/python -m pytest tests
```

### 数据存放位置

所有本地数据都在 `data/`（自动创建，已被 git 忽略）：

| 路径 | 内容 |
|---|---|
| `data/wardrobe.db` | SQLite 数据库（账号、衣橱、搭配、日历、加密后的 API Key） |
| `data/images/` | 上传的原图、抠图、缩略图 |
| `data/models/` | ONNX 模型 |
| `data/secret.key` | 加密 API Key 用的密钥（未设置 `CW_SECRET_KEY` 时自动生成） |

## 部署到服务器

见 [DEPLOY.md](DEPLOY.md)：Docker Compose + Caddy 自动 HTTPS。复制 `.env.example` 为 `.env` 填写配置即可，`.env` 不会被提交。

## 多用户与账号

- 第一个注册的账号是管理员，账号功能上线前的衣橱、搭配、日历和 AI 设置都归它所有。
- 每个账号只能看到自己的数据：所有带 `user_id` 的表在数据库会话层自动按当前登录用户过滤（`backend/auth.py`），未登录的请求一条数据都看不到。
- 没填自己 Key 的用户会借用管理员的 AI / 试穿 Key，按滚动 24 小时限次；填了自己 Key 的用户和管理员不限。
- 普通用户只能连接白名单里的 AI 服务（不能填内网地址或本地 Ollama）。
- 图片需要登录才能打开，而且只有图片的主人能看（`backend/services/image_access.py`）：上传/生成时登记归属，旧图片按「自己的哪条数据引用了它」判断；管理员也看不到别人的照片。
- 登录失败按用户名和 IP 限次，注册按 IP 限次（`backend/services/ratelimit.py`，内存计数）；改密码后其他设备的登录会失效。
- 管理员在设置页「用户管理」里可以查看所有账号和今日用量、重置密码（发临时密码，登录后强制改）、停用账号；管理员自己忘了密码用 `python -m backend.reset_password 用户名`。
- 数据库里的 API Key 加密保存（`backend/services/secret_box.py`），旧的明文 Key 启动时自动加密。
- 上传会检查大小和是否真的是图片；普通用户有图片空间和衣橱件数上限（`backend/services/uploads.py`）。

| 环境变量 | 默认 | 作用 |
|---|---|---|
| `CW_LOCAL_MODE` | `0` | 设为 `1` 进入本地单人模式：免注册登录，只允许本机访问（见 `local` 分支） |
| `CW_ALLOW_REGISTRATION` | `1` | 设为 `0` 关闭注册（第一个账号除外） |
| `CW_INVITE_CODE` | 空 | 设置后注册需要邀请码 |
| `CW_DAILY_AI_LIMIT` | `30` | 借用站点 Key 时每天的推荐/识别次数 |
| `CW_DAILY_TRYON_LIMIT` | `5` | 借用站点 Key 时每天的试穿次数 |
| `CW_COOKIE_SECURE` | `0` | 上 HTTPS 后设为 `1` |
| `CW_CORS_ORIGINS` | `http://localhost:3000` | 允许跨域的来源，逗号分隔 |
| `CW_EXTRA_ALLOWED_HOSTS` | 空 | 追加允许普通用户使用的 AI 服务域名 |
| `CW_SCRIPT_USER` | 管理员 | 导入脚本把数据写到哪个账号 |
| `CW_SECRET_KEY` | 自动生成到 `data/secret.key` | 加密 API Key 的密钥。服务器上请设成一串长随机字符并放在 data 目录之外；丢了它，已保存的 Key 就要重新填 |
| `CW_MAX_UPLOAD_MB` | `15` | 单张图片大小上限 |
| `CW_MAX_STORAGE_MB` | `500` | 普通用户的图片空间 |
| `CW_MAX_GARMENTS` | `500` | 普通用户的衣橱件数上限 |
| `CW_LOGIN_FAIL_PER_USER` | `8` | 同一用户名 15 分钟内允许输错密码的次数 |
| `CW_LOGIN_FAIL_PER_IP` | `30` | 同一 IP 15 分钟内允许的登录失败次数 |
| `CW_REGISTER_PER_IP` | `5` | 同一 IP 每小时可注册的账号数 |

部署时反向代理（nginx 等）也应限制请求体大小（如 `client_max_body_size 20m`），并通过 `X-Forwarded-For` 传递真实 IP。

尚未覆盖：试穿任务只存在内存里；评分集是全局的一个 JSON 文件（仅管理员可用）。
