#!/usr/bin/env bash
# ATELIER CLOTHESWEAR · 本地单人版启动脚本
# 免注册登录，只在本机 http://localhost:3000 可访问。
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

echo "=========================================================="
echo "  ATELIER CLOTHESWEAR · 本地单人版"
echo "=========================================================="

# 读取 .env（可选：在里面预填 API Key）
if [ -f .env ]; then
  set -a; . ./.env; set +a
fi
export CW_LOCAL_MODE=1

# 1. Python 虚拟环境与后端依赖
if [ ! -d ".venv" ]; then
  echo "[1/4] 创建 Python 虚拟环境 (.venv)..."
  python3 -m venv .venv
fi
echo "[2/4] 检查后端依赖..."
./.venv/bin/pip install -q -r backend/requirements.txt

# 2. 分割模型（首次约需下载 1GB，已下载会跳过）
if [ ! -f data/models/segformer_b2_clothes.onnx ]; then
  echo "[3/4] 下载抠图/分割模型..."
  ./.venv/bin/python -m backend.download_models || echo "  模型下载未完成，可稍后运行: ./.venv/bin/python -m backend.download_models"
fi

echo "启动后端 (http://127.0.0.1:8000)..."
./.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
BACKEND_PID=$!
cleanup() {
  printf "\n正在关闭服务...\n"
  kill $BACKEND_PID 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# 3. 前端
cd "$ROOT_DIR/frontend"
if [ ! -d "node_modules" ]; then
  echo "[4/4] 安装前端依赖..."
  npm install
fi

echo "=========================================================="
echo "  启动完成！浏览器打开: http://localhost:3000"
echo "  首次使用请到「设置」页填写 API Key"
echo "=========================================================="
npx next dev -H 127.0.0.1 -p 3000
