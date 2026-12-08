'use strict';

const path = require('path');
const http = require('http');
const fs = require('fs');
const mysql = require('mysql2/promise');

const PORT = process.env.PORT || 3000;
const PUBLIC_DIR = path.join(__dirname, 'public');

// MySQL 连接配置（匹配本地 MySQL Server 8.0）
const DB_CONFIG = {
  host: '127.0.0.1',
  port: 3306,
  user: 'root',
  password: 'abcd1234',
  database: 'pvz_farm',
  charset: 'utf8mb4'
};

let pool = null;

async function initDb() {
  pool = mysql.createPool(DB_CONFIG);
  // 测试连接
  await pool.query('SELECT 1');
  console.log('[DB] 已连接 MySQL: pvz_farm');
}

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon'
};

// 简单的静态文件服务 + API
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://${req.headers.host}`);
  const pathname = decodeURIComponent(url.pathname);

  try {
    // API: 获取全部植物
    if (pathname === '/api/plants') {
      const [rows] = await pool.query(
        'SELECT id, name, shape, primary_color, accent_color, attack_type, bullet_type, category, cost, hp, damage, fire_rate, bullet_speed, description FROM plants ORDER BY id'
      );
      res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8' });
      res.end(JSON.stringify({ code: 0, data: rows }));
      return;
    }

    // 静态文件
    let filePath = path.join(PUBLIC_DIR, pathname === '/' ? 'index.html' : pathname);
    if (!filePath.startsWith(PUBLIC_DIR)) {
      res.writeHead(403);
      res.end('Forbidden');
      return;
    }

    fs.readFile(filePath, (err, content) => {
      if (err) {
        if (pathname === '/' || pathname === '/index.html') {
          res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
          res.end('index.html 不存在，请先将前端文件放入 public 目录');
          return;
        }
        res.writeHead(404);
        res.end('Not Found');
        return;
      }
      const ext = path.extname(filePath).toLowerCase();
      res.writeHead(200, { 'Content-Type': MIME[ext] || 'application/octet-stream' });
      res.end(content);
    });
  } catch (e) {
    console.error('[ERR]', e);
    res.writeHead(500, { 'Content-Type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify({ code: 1, message: e.message }));
  }
});

initDb()
  .then(() => {
    server.listen(PORT, () => {
      console.log(`[SVR] 农庄版植物大战僵尸已启动: http://localhost:${PORT}`);
    });
  })
  .catch((e) => {
    console.error('[DB-ERR] 无法连接数据库:', e.message);
    process.exit(1);
  });
