# SudokuSSS

This repository contains a Sudoku solver and related resources for the SudokuSSS project.

## 部署说明

本项目包含一个静态网站服务器，用于在服务器上部署 SudokuSSS 应用页面。

### 文件结构

```
SudokuSSSPages/
├── app/                    # 服务器应用代码
│   ├── server.js          # Express 服务器主文件
│   ├── config.json        # 服务器配置文件
│   └── package.json       # Node.js 依赖配置
├── deploy.sh              # 一键部署脚本
├── index.html             # 首页
├── privacy.html           # 隐私政策页面
├── terms.html             # 服务条款页面
├── app-ads.txt            # 广告配置文件
└── README.md              # 本文件
```

### 快速部署

#### 1. 配置服务器

编辑 `app/config.json` 文件，设置服务器端口（默认 3001）：

```json
{
  "port": 3001
}
```

**注意**: 确保端口未被其他服务占用。如果与 DocStore 在同一服务器，建议使用不同的端口。

#### 2. 一键部署

在项目根目录执行：

```bash
# 添加执行权限（首次运行）
chmod +x deploy.sh

# 执行部署脚本
./deploy.sh
```

部署脚本会自动完成以下操作：
- 检查 Node.js 和 PM2 环境
- 安装 PM2（如果未安装）
- 安装项目依赖
- 启动应用并配置 PM2 自动启动

#### 3. 验证部署

部署完成后，访问以下地址验证：

- 首页: `http://服务器IP:端口/` 或 `http://服务器IP:端口/index.html`
- 隐私政策: `http://服务器IP:端口/privacy.html`
- 服务条款: `http://服务器IP:端口/terms.html`
- 广告配置: `http://服务器IP:端口/app-ads.txt`

### 常用命令

#### PM2 管理命令

```bash
# 查看应用状态
pm2 status

# 查看应用日志
pm2 logs sudokusss

# 重启应用
pm2 restart sudokusss

# 停止应用
pm2 stop sudokusss

# 删除应用
pm2 delete sudokusss

# 查看详细信息
pm2 show sudokusss
```

#### 手动启动（不使用 PM2）

```bash
cd app
npm install
node server.js
```

### 配置说明

#### config.json

```json
{
  "port": 3001,  // 服务器监听端口
  "description": "SudokuSSS 静态网站服务器配置"
}
```

### 与 DocStore 共存

如果 SudokuSSS 与 DocStore 部署在同一服务器：

1. **使用不同端口**:
   - DocStore: 默认 3000
   - SudokuSSS: 默认 3001

2. **使用 Nginx 反向代理**（推荐）:

   在 Nginx 配置中添加：

   ```nginx
   # DocStore
   server {
       listen 80;
       server_name your-domain.com;
       
       location / {
           proxy_pass http://localhost:3000;
           proxy_http_version 1.1;
           proxy_set_header Upgrade $http_upgrade;
           proxy_set_header Connection 'upgrade';
           proxy_set_header Host $host;
           proxy_cache_bypass $http_upgrade;
       }
   }

   # SudokuSSS
   server {
       listen 80;
       server_name sudokusss.your-domain.com;  # 或使用不同路径
       
       location / {
           proxy_pass http://localhost:3001;
           proxy_http_version 1.1;
           proxy_set_header Host $host;
       }
   }
   ```

3. **直接访问 IP**:

   如果希望直接通过 IP 访问 SudokuSSS，可以：
   - 将 SudokuSSS 配置为 80 端口（需要 root 权限）
   - 或使用 Nginx 根据路径分发：
     - `/` → DocStore (3000)
     - `/sudokusss/` → SudokuSSS (3001)

### 故障排查

#### 端口被占用

```bash
# 检查端口占用
netstat -tulpn | grep :3001
# 或
lsof -i :3001

# 修改端口：编辑 app/config.json，修改 port 值
```

#### 应用无法启动

1. 检查 Node.js 版本: `node -v` (需要 >= 14.0.0)
2. 检查依赖安装: `cd app && npm install`
3. 查看错误日志: `pm2 logs sudokusss`

#### 文件未找到

确保以下文件存在于项目根目录：
- `index.html`
- `privacy.html`
- `terms.html`
- `app-ads.txt`

### 更新部署

更新文件后，重启应用：

```bash
pm2 restart sudokusss
```

### 卸载

```bash
# 停止并删除 PM2 进程
pm2 delete sudokusss

# 删除 PM2 配置（可选）
pm2 save
```

### 技术支持

如有问题，请检查：
1. PM2 日志: `pm2 logs sudokusss`
2. 服务器系统日志
3. 网络连接和防火墙设置