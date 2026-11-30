<div align="center">

# A T E L I E R
### CLOTHESWEAR · 让衣橱，替你思考。

**你的私人数字衣橱 + 懂天气、懂身材、懂审美的「明日穿搭」AI 造型师**

本地运行 · 多账号隔离 · 双模 AI · Docker 一键上服务器

<p>
<img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white">
<img alt="Next.js" src="https://img.shields.io/badge/Next.js_14-000000?style=flat-square&logo=nextdotjs&logoColor=white">
<img alt="Tailwind CSS" src="https://img.shields.io/badge/Tailwind-38B2AC?style=flat-square&logo=tailwindcss&logoColor=white">
<img alt="ONNX Runtime" src="https://img.shields.io/badge/ONNX_Runtime-005CED?style=flat-square&logo=onnx&logoColor=white">
<img alt="SQLite" src="https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white">
<img alt="Ollama" src="https://img.shields.io/badge/Ollama-本地可用-111111?style=flat-square">
</p>

<a href="docs/media/atelier-promo.mp4">
  <img src="docs/media/promo-teaser.gif" alt="ATELIER 宣传片预览" width="820">
</a>

▶︎ **[观看完整宣传片（60 秒，含配乐）](docs/media/atelier-promo.mp4)**

</div>

---

> 早上站在衣柜前，「明天，穿什么？」
>
> 拍一张照片，衣服就进了你的数字衣橱。造型师看过明天的天气、记得你的身材和偏好，从**你真正拥有的衣服**里搭好一整套；不满意就说一句「换双运动鞋」，它立刻帮你换。

> 💡 **只想自己在电脑上用、不需要账号？** 请用 **[本地单人版（`local` 分支）](../../tree/local)**：免注册登录，`./start.sh` 一键启动，填好 API Key 就能用。

## ✦ 界面一览

### 01 · 数字衣橱：拍一张，就入库
上传随手拍的衣服照片，自动抠成透明底单品，识别品类、颜色、材质、版型和适宜温度。按季节、色温、品类一键筛选。

<img src="docs/media/wardrobe.jpg" alt="数字衣橱" width="100%">

### 02 · 明日穿搭造型室：明天 8°C，AI 替你搭好了
自动拉取明天的天气和温差，按场合（通勤、约会、出行……）给出多套方案，每套都有审美评分。

<img src="docs/media/stylist.jpg" alt="明日穿搭造型室" width="100%">

### 03 · Lookbook 画报 + 造型师解读：说一句，就换一件
每套搭配排成杂志式拼贴画报，可拖拽、缩放、旋转。造型师从色彩呼应、廓形比例、材质肌理三个角度讲清楚「为什么这样搭」，还能对话式微调。

<img src="docs/media/lookbook.jpg" alt="Lookbook 画报与造型解读" width="100%">

### 04 · 穿搭日历与衣橱诊断：穿过的都记得，落灰的也不会忘
锁定的穿搭自动写进日历，统计每件衣服的出镜率；诊断「撞款」和「从没穿过」的单品，一键为压箱底的衣服定制一套。

<img src="docs/media/insights.jpg" alt="穿搭日历与衣橱诊断" width="100%">

### 05 · AI 虚拟试穿：不用换，先看上身
选好搭配，一键生成上身效果图。可以用自己的全身照，也可以用虚拟模特（支持火山方舟 Seedream、阿里云百炼、OpenRouter、Gemini）。

## ✦ 它和别的穿搭 App 有什么不同

| | |
|---|---|
| 🏠 **数据在你手里** | 衣服照片、身材档案、穿搭记录全都存在自己的电脑或服务器上 |
| 👗 **只用你有的衣服** | 推荐的每一件都来自你的衣橱，不推销、不带货 |
| 🌦️ **看天气穿衣** | 明天的温度、温差、降水概率都考虑进去，早晚温差大就教你叠穿 |
| 🧠 **双模 AI** | 任意 OpenAI 兼容接口（硅基流动 / 百炼 / OpenRouter / OpenAI……）或本地 Ollama；没有 Key 也有内置规则引擎兜底 |
| ✂️ **本地抠图** | 衣物分割、抠图模型（ONNX）在本机 CPU 上跑，不上传第三方 |

<details>
<summary><b>完整功能清单</b></summary>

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
</details>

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
