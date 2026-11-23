#!/usr/bin/env zsh
set -e

ROOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT_DIR"

echo "=========================================================="
echo "  ATELIER CLOTHESWEAR · 私人数字衣橱与明日穿搭造型室"
echo "=========================================================="

# 1. Prepare Python Virtual Environment & Backend
if [ ! -d ".venv" ]; then
  echo "[1/3] 正在创建 Python 虚拟环境 (.venv)..."
  python3 -m venv .venv
fi

echo "[2/3] 正在检查并安装后端依赖..."
./.venv/bin/pip install -q -r backend/requirements.txt

echo "正在启动 FastAPI 本地后端服务 (http://127.0.0.1:8000)..."
./.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload &
BACKEND_PID=$!

cleanup() {
  echo "\n正在关闭服务..."
  kill $BACKEND_PID 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# 2. Prepare Frontend & Start Next.js
cd "$ROOT_DIR/frontend"
if [ ! -d "node_modules" ]; then
  echo "[3/3] 正在安装前端依赖 (Next.js + Tailwind CSS)..."
  npm install
fi

echo "=========================================================="
echo "  ✨ 启动完成！请在浏览器打开: http://localhost:3000"
echo "=========================================================="
npm run dev
