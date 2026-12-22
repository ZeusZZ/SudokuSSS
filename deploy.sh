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

# 配置 Nginx（与 DocStore 共存）
echo -e "${YELLOW}正在配置 Nginx...${NC}"

# 检查是否为 root 用户（Nginx 配置需要 root 权限）
if [ "$EUID" -ne 0 ]; then 
    echo -e "${YELLOW}警告: 非 root 用户，跳过 Nginx 配置${NC}"
    echo -e "${YELLOW}请使用 root 用户运行此脚本以配置 Nginx，或手动配置 Nginx${NC}"
else
    # 检测 Linux 发行版
    if [ -f /etc/os-release ]; then
        . /etc/os-release
        OS=$ID
    else
        OS="unknown"
    fi
    
    # 检查 Nginx 是否已安装
    if ! command -v nginx &> /dev/null; then
        echo -e "${YELLOW}Nginx 未安装，跳过 Nginx 配置${NC}"
        echo -e "${YELLOW}请先安装 Nginx: apt install nginx 或 yum install nginx${NC}"
    else
        # 检测现有的 Nginx 配置文件（按优先级）
        NGINX_CONF=""
        NGINX_ENABLED=""
        
        # 可能的配置文件位置
        POSSIBLE_CONFS=(
            "/etc/nginx/conf.d/docstore.conf"
            "/etc/nginx/conf.d/default.conf"
            "/etc/nginx/sites-available/docstore"
            "/etc/nginx/sites-available/default"
        )
        
        # 查找现有的配置文件
        for conf in "${POSSIBLE_CONFS[@]}"; do
            if [ -f "$conf" ]; then
                # 检查是否包含 server 块（避免匹配注释）
                if grep -qE "^\s*server\s*\{" "$conf" || grep -qE "^\s*listen\s+80" "$conf"; then
                    NGINX_CONF="$conf"
                    echo -e "${BLUE}检测到现有的 Nginx 配置文件: $NGINX_CONF${NC}"
                    
                    # 如果是 sites-available，设置对应的 enabled 路径
                    if [[ "$conf" == *"sites-available"* ]]; then
                        NGINX_ENABLED="/etc/nginx/sites-enabled/$(basename $conf)"
                    fi
                    break
                fi
            fi
        done
        
        # 如果没有找到现有配置，创建新配置
        if [ -z "$NGINX_CONF" ]; then
            echo -e "${BLUE}未找到现有的 Nginx 配置文件，创建新配置...${NC}"
            if [ "$OS" = "ubuntu" ] || [ "$OS" = "debian" ]; then
                NGINX_CONF="/etc/nginx/sites-available/docstore"
                NGINX_ENABLED="/etc/nginx/sites-enabled/docstore"
            else
                NGINX_CONF="/etc/nginx/conf.d/docstore.conf"
            fi
            SERVER_NAME="_"
            LISTEN_IPV6="listen [::]:80;"
        else
            echo -e "${YELLOW}正在更新配置以支持 SudokuSSSPages...${NC}"
            
            # 备份原配置
            cp "$NGINX_CONF" "${NGINX_CONF}.backup.$(date +%Y%m%d_%H%M%S)"
            echo -e "${GREEN}✓ 已备份原配置${NC}"
            
            # 读取现有配置中的 server_name 和 listen 设置
            SERVER_NAME=$(grep -E "^\s*server_name" "$NGINX_CONF" | head -1 | sed 's/.*server_name\s*\([^;]*\);.*/\1/' | tr -d ';' | xargs || echo "_")
            # 检查是否有 IPv6 listen 配置
            if grep -qE "^\s*listen\s+\[::\]:80" "$NGINX_CONF"; then
                LISTEN_IPV6="listen [::]:80;"
            else
                LISTEN_IPV6=""
            fi
        fi
        
        # 创建/更新 Nginx 配置（支持两个应用）
        cat > "$NGINX_CONF" <<EOF
server {
    listen 80;
    $LISTEN_IPV6
    server_name $SERVER_NAME;

    # DocStore 应用 - /docstore 路径（优先匹配）
    location /docstore {
        proxy_pass http://localhost:3000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_cache_bypass \$http_upgrade;
    }

    # 处理 Next.js 的静态资源
    location /docstore/_next/ {
        proxy_pass http://localhost:3000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_cache_valid 200 60m;
        add_header Cache-Control "public, immutable";
    }

    # SudokuSSSPages 应用 - 所有其他请求（包括 HTML、TXT 等静态文件）
    location / {
        proxy_pass http://localhost:$PORT;
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_cache_bypass \$http_upgrade;
    }
}
EOF
        
        # 如果是 Ubuntu/Debian，确保启用站点
        if [ -n "$NGINX_ENABLED" ]; then
            ln -sf "$NGINX_CONF" "$NGINX_ENABLED" 2>/dev/null || true
            rm -f /etc/nginx/sites-enabled/default 2>/dev/null || true
        fi
        
        # 测试 Nginx 配置
        if nginx -t 2>/dev/null; then
            echo -e "${GREEN}✓ Nginx 配置测试通过${NC}"
            # 重启 Nginx
            systemctl restart nginx 2>/dev/null || service nginx restart 2>/dev/null || true
            echo -e "${GREEN}✓ Nginx 已重启${NC}"
        else
            echo -e "${RED}✗ Nginx 配置测试失败${NC}"
            # 如果有备份，恢复备份
            if [ -n "$NGINX_CONF" ]; then
                LATEST_BACKUP=$(ls -t "${NGINX_CONF}".backup.* 2>/dev/null | head -1)
                if [ -n "$LATEST_BACKUP" ] && [ -f "$LATEST_BACKUP" ]; then
                    cp "$LATEST_BACKUP" "$NGINX_CONF"
                    echo -e "${YELLOW}已恢复备份配置${NC}"
                fi
            fi
            exit 1
        fi
    fi
fi

echo ""
echo -e "${GREEN}=========================================="
echo -e "部署完成！${NC}"
echo -e "${GREEN}=========================================="
echo ""
echo "应用信息:"
echo "  名称: $APP_NAME"
echo "  端口: $PORT"
echo "  访问地址: http://$(hostname -I | awk '{print $1}' 2>/dev/null || echo 'localhost'):$PORT"
echo ""
echo "路由配置:"
echo "  - /docstore/* -> DocStore 应用 (端口 3000)"
echo "  - /* (包括 *.html, *.txt) -> SudokuSSSPages 应用 (端口 $PORT)"
echo ""
echo "常用命令:"
echo "  查看状态: pm2 status"
echo "  查看日志: pm2 logs $APP_NAME"
echo "  重启应用: pm2 restart $APP_NAME"
echo "  停止应用: pm2 stop $APP_NAME"
echo "  删除应用: pm2 delete $APP_NAME"
echo ""
