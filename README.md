# ATELIER CLOTHESWEAR · 本地单人版

一个运行在你自己电脑上的智能衣橱与「明日穿搭」AI 造型师，采用杂志画报极简风（Editorial Minimalist）。

> 这是 **本地单人版**（`local` 分支）：不用注册、不用登录，打开就能用；只在本机 `localhost` 可访问，数据全部留在本地。
> 想部署到服务器给多人用（账号、邀请码、额度、HTTPS），请切到 [`multi-user-tryon` 分支](../../tree/multi-user-tryon)。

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

## 三步跑起来

**环境要求**：Python 3.9+（推荐 3.11）、Node.js 18+、约 2 GB 磁盘空间。macOS / Linux 可直接用；Windows 请用 WSL2。

```bash
git clone -b local https://github.com/QWQsyk/ClothesWear.git
```

```bash
cd ClothesWear && ./start.sh
```

`start.sh` 会自动创建 Python 虚拟环境、安装依赖、下载抠图模型（首次约 1 GB，之后跳过）、安装前端依赖，然后启动。看到「启动完成」后浏览器打开 <http://localhost:3000>。

按 `Ctrl+C` 关闭。

## 配置 API Key

没有 Key 也能用（内置本地审美规则引擎），但衣物识别、AI 推荐、对话微调和虚拟试穿需要大模型。两种方式任选：

**方式一：网页里填（推荐）**

打开「设置」页 → AI 服务：选服务商（硅基流动 / 阿里云百炼 / OpenRouter / OpenAI / 自定义 OpenAI 兼容接口），粘贴 Key，保存。虚拟试穿在同一页的「试穿」卡片里单独配置。

**方式二：写在 `.env` 文件里**

```bash
cp .env.example .env
```

编辑 `.env`，填 `CW_AI_API_KEY`（以及可选的 `CW_TRYON_API_KEY`），重启 `./start.sh`。`.env` 只在对应的 Key 为空时生效；之后在网页里改过的 Key 优先。

**不想用云服务？** 在设置页把 AI 驱动切到「本地 Ollama」，先在本机 `ollama pull qwen2.5vl:7b` 即可。

### Key 安全吗？

- Key 只存在你电脑上：加密后写进 `data/wardrobe.db`，加密密钥在 `data/secret.key`。
- `data/` 和 `.env` 都在 `.gitignore` 里，不会被 git 提交。分享代码前不用担心泄露。
- 后端和前端都只监听 `127.0.0.1`，同一局域网的其他设备访问不到；即使有请求从别的机器转发过来，后端也会拒绝。

## 手动启动（不用脚本）

```bash
python3 -m venv .venv && ./.venv/bin/pip install -r backend/requirements.txt
```

```bash
./.venv/bin/python -m backend.download_models
```

```bash
CW_LOCAL_MODE=1 ./.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

另开一个终端：

```bash
cd frontend && npm install && npx next dev -H 127.0.0.1 -p 3000
```

## 数据在哪里

都在项目下的 `data/`（自动创建）。备份或迁移到新电脑时，整个拷走即可。

| 路径 | 内容 |
|---|---|
| `data/wardrobe.db` | 衣橱、搭配、日历、个人档案、加密后的 API Key |
| `data/images/` | 衣物原图、抠图、缩略图、试穿结果 |
| `data/models/` | ONNX 抠图/分割模型 |
| `data/secret.key` | API Key 加密密钥（丢了它就要重新填 Key） |

## 常见问题

- **模型下载失败**：脚本默认走 hf-mirror.com，失败会回退到 huggingface.co。网络恢复后运行 `./.venv/bin/python -m backend.download_models` 重试。没有模型也能启动，只是上传衣物时不能自动抠图。
- **端口被占用**：后端用 8000、前端用 3000，先关掉占用这两个端口的程序。
- **从多人版切过来，想继续用原来的衣橱**：启动前设置 `CW_LOCAL_USER=你原来的用户名`（可写进 `.env`），本地版就会直接使用那个账号的数据。
- **运行测试**：`./.venv/bin/pip install -r backend/requirements-dev.txt && ./.venv/bin/python -m pytest tests`
