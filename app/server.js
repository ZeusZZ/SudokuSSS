const express = require('express');
const path = require('path');
const fs = require('fs');

const app = express();
const config = require('./config.json');

// 静态文件目录（指向上一级目录，因为文件在 SudokuSSSPages 根目录）
const staticDir = path.join(__dirname, '..');

// 提供静态文件服务
app.use(express.static(staticDir));

// 根路径返回 index.html
app.get('/', (req, res) => {
  const indexPath = path.join(staticDir, 'index.html');
  if (fs.existsSync(indexPath)) {
    res.sendFile(indexPath);
  } else {
    res.status(404).send('index.html not found');
  }
});

// 特定路径路由
app.get('/privacy.html', (req, res) => {
  const filePath = path.join(staticDir, 'privacy.html');
  if (fs.existsSync(filePath)) {
    res.sendFile(filePath);
  } else {
    res.status(404).send('privacy.html not found');
  }
});

app.get('/terms.html', (req, res) => {
  const filePath = path.join(staticDir, 'terms.html');
  if (fs.existsSync(filePath)) {
    res.sendFile(filePath);
  } else {
    res.status(404).send('terms.html not found');
  }
});

app.get('/app-ads.txt', (req, res) => {
  const filePath = path.join(staticDir, 'app-ads.txt');
  if (fs.existsSync(filePath)) {
    res.setHeader('Content-Type', 'text/plain');
    res.sendFile(filePath);
  } else {
    res.status(404).send('app-ads.txt not found');
  }
});

// 启动服务器
const PORT = config.port || 3001;
app.listen(PORT, () => {
  console.log(`SudokuSSS server is running on port ${PORT}`);
  console.log(`Access: http://localhost:${PORT}`);
});
