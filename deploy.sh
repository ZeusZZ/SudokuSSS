#!/bin/bash

# SudokuSSS 一键部署脚本
# 使用方法: ./deploy.sh

set -e  # 遇到错误立即退出

echo "=========================================="
echo "SudokuSSS 部署脚本"
echo "=========================================="

# 颜色定义
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 检查是否在正确的目录
if [ ! -f "app/server.js" ]; then
    echo -e "${RED}错误: 请在 SudokuSSSPages 根目录下运行此脚本${NC}"
    exit 1
fi

# 读取配置
CONFIG_FILE="app/config.json"
if [ ! -f "$CONFIG_FILE" ]; then
    echo -e "${RED}错误: 配置文件 $CONFIG_FILE 不存在${NC}"
    exit 1
fi

PORT=$(grep -o '"port"[[:space:]]*:[[:space:]]*[0-9]*' "$CONFIG_FILE" | grep -o '[0-9]*')
if [ -z "$PORT" ]; then
    PORT=3001
    echo -e "${YELLOW}警告: 无法读取端口配置，使用默认端口 3001${NC}"
fi

echo -e "${GREEN}配置信息:${NC}"
echo "  端口: $PORT"
echo ""

# 检查 Node.js
if ! command -v node &> /dev/null; then
    echo -e "${RED}错误: 未安装 Node.js，请先安装 Node.js${NC}"
    exit 1
fi

NODE_VERSION=$(node -v)
echo -e "${GREEN}✓ Node.js 已安装: $NODE_VERSION${NC}"

# 检查 PM2
if ! command -v pm2 &> /dev/null; then
    echo -e "${YELLOW}PM2 未安装，正在安装...${NC}"
    npm install -g pm2
    echo -e "${GREEN}✓ PM2 安装完成${NC}"
else
    PM2_VERSION=$(pm2 -v)
    echo -e "${GREEN}✓ PM2 已安装: $PM2_VERSION${NC}"
fi
echo ""

# 进入 app 目录
cd app

# 检查依赖是否已安装
NEED_INSTALL=false

if [ ! -d "node_modules" ]; then
    echo -e "${BLUE}检测: node_modules 目录不存在${NC}"
    NEED_INSTALL=true
else
    # 检查关键依赖是否存在
    if [ ! -d "node_modules/express" ]; then
        echo -e "${BLUE}检测: express 依赖缺失，需要安装${NC}"
        NEED_INSTALL=true
    elif [ "package.json" -nt "node_modules" ]; then
        # 检查 package.json 是否比 node_modules 新
        echo -e "${BLUE}检测: package.json 已更新，需要更新依赖${NC}"
        NEED_INSTALL=true
    else
        # 检查 node_modules 是否完整（检查是否有 .bin 目录）
        if [ ! -d "node_modules/.bin" ]; then
            echo -e "${BLUE}检测: node_modules 可能不完整，需要重新安装${NC}"
            NEED_INSTALL=true
        fi
    fi
fi

if [ "$NEED_INSTALL" = true ]; then
    echo -e "${YELLOW}正在安装依赖...${NC}"
    npm install
    echo -e "${GREEN}✓ 依赖安装完成${NC}"
else
    echo -e "${GREEN}✓ 依赖已安装，跳过安装步骤${NC}"
fi
echo ""

# 返回根目录
cd ..

# 检查 PM2 进程
APP_NAME="sudokusss"
if pm2 list | grep -q "$APP_NAME"; then
    echo -e "${YELLOW}检测到已存在的 PM2 进程: $APP_NAME${NC}"
    echo -e "${YELLOW}正在停止并删除旧进程...${NC}"
    pm2 delete "$APP_NAME" || true
    sleep 1
    echo -e "${GREEN}✓ 旧进程已清理${NC}"
else
    echo -e "${GREEN}✓ 未发现已存在的进程${NC}"
fi
echo ""

# 启动应用
echo -e "${YELLOW}正在启动应用...${NC}"
APP_DIR="$(pwd)/app"
pm2 start "$APP_DIR/server.js" --name "$APP_NAME" --cwd "$APP_DIR"
echo -e "${GREEN}✓ 应用已启动${NC}"

# 保存 PM2 配置（pm2 save 是安全的，可以多次执行）
echo -e "${YELLOW}正在保存 PM2 配置...${NC}"
pm2 save > /dev/null 2>&1 || true
echo -e "${GREEN}✓ PM2 配置已保存${NC}"

echo ""
echo -e "${GREEN}=========================================="
echo -e "部署完成！${NC}"
echo -e "${GREEN}=========================================="
echo ""
echo "应用信息:"
echo "  名称: $APP_NAME"
echo "  端口: $PORT"
echo "  访问地址: http://$(hostname -I | awk '{print $1}'):$PORT"
echo ""
echo "常用命令:"
echo "  查看状态: pm2 status"
echo "  查看日志: pm2 logs $APP_NAME"
echo "  重启应用: pm2 restart $APP_NAME"
echo "  停止应用: pm2 stop $APP_NAME"
echo "  删除应用: pm2 delete $APP_NAME"
echo ""
