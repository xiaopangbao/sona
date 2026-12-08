'use strict';

// ============================================================
// 农庄大战僵尸 - 植物大战僵尸(农庄版) 前端游戏逻辑
// 植物数据从 MySQL (后端 /api/plants) 动态加载
// ============================================================

const canvas = document.getElementById('game');
const ctx = canvas.getContext('2d');
const seedBankEl = document.getElementById('seedBank');
const sunCountEl = document.getElementById('sunCount');
const waveInfoEl = document.getElementById('waveInfo');
const killInfoEl = document.getElementById('killInfo');
const plantHint = document.getElementById('plantHint');
const overlay = document.getElementById('overlay');
const overlayTitle = document.getElementById('overlayTitle');
const overlayMsg = document.getElementById('overlayMsg');
const overlayBtn = document.getElementById('overlayBtn');
const restartBtn = document.getElementById('restartBtn');

// ---------- 游戏网格配置 ----------
const ROWS = 5;
const COLS = 7;
const CELL_W = 150;
const CELL_H = 120;
const GRID_LEFT = 0;
const GRID_TOP = 0;
const LANE_Y = (r) => GRID_TOP + r * CELL_H + CELL_H / 2;
const CELL_CX = (c) => GRID_LEFT + c * CELL_W + CELL_W / 2;

let plantsDb = [];       // 来自 MySQL 的植物配置
let availablePlants = [];  // 可选种子（去掉向日葵等仍然保留）

// ---------- 游戏状态 ----------
let state = {
  sun: 150,
  selectedPlant: null,   // 当前选中的植物 id
  plants: [],            // 场上植物 {id,row,col,x,y,hp,maxHp,type,cooldown,progress}
  zombies: [],           // 僵尸
  bullets: [],           // 子弹
  sunDrops: [],          // 掉落的阳光
  wave: 1,
  kills: 0,
  running: false,
  over: false,
  win: false,
  lastTime: 0,
  spawnTimer: 0,
  waveTimer: 0,
};

// ---------- 工具 ----------
function rand(min, max) { return min + Math.random() * (max - min); }
function randInt(min, max) { return Math.floor(rand(min, max + 1)); }
function hexToRgb(hex) {
  const m = hex.replace('#', '');
  return {
    r: parseInt(m.substr(0, 2), 16),
    g: parseInt(m.substr(2, 2), 16),
    b: parseInt(m.substr(4, 2), 16)
  };
}
function shade(hex, factor) {
  const c = hexToRgb(hex);
  const f = (v) => Math.max(0, Math.min(255, Math.round(v * factor)));
  return `rgb(${f(c.r)},${f(c.g)},${f(c.b)})`;
}

// ---------- 数据加载 ----------
async function loadPlants() {
  const res = await fetch('/api/plants');
  const json = await res.json();
  plantsDb = json.data;
  availablePlants = plantsDb.filter((p) => p.category !== '生产');
  buildSeedBank();
}

// ---------- 种子栏 ----------
function buildSeedBank() {
  seedBankEl.innerHTML = '';
  plantsDb.forEach((plant) => {
    const card = document.createElement('div');
    card.className = 'seedCard';
    card.dataset.id = plant.id;

    const cvs = document.createElement('canvas');
    cvs.className = 'seedCanvas';
    cvs.width = 100;
    cvs.height = 64;

    const name = document.createElement('div');
    name.className = 'seedName';
    name.textContent = plant.name;

    const cost = document.createElement('div');
    cost.className = 'seedCost';
    cost.textContent = '☀' + plant.cost;

    const cd = document.createElement('div');
    cd.className = 'seedCd';

    card.appendChild(cost);
    card.appendChild(cvs);
    card.appendChild(name);
    card.appendChild(cd);
    seedBankEl.appendChild(card);

    // 绘制种子图标（小型植物预览）
    drawPlantIcon(cvs.getContext('2d'), 50, 34, plant, 0.34);

    card.addEventListener('click', () => {
      if (card.classList.contains('disabled')) return;
      const id = Number(card.dataset.id);
      state.selectedPlant = state.selectedPlant === id ? null : id;
      document.querySelectorAll('.seedCard').forEach((c) => {
        c.classList.toggle('selected', Number(c.dataset.id) === state.selectedPlant);
      });
      updatePlantHint();
    });
  });
}

function updateSeedBank() {
  document.querySelectorAll('.seedCard').forEach((card) => {
    const id = Number(card.dataset.id);
    const plant = plantsDb.find((p) => p.id === id);
    const canAfford = state.sun >= plant.cost;
    card.classList.toggle('disabled', !canAfford);
    if (!canAfford && state.selectedPlant === id) {
      state.selectedPlant = null;
      card.classList.remove('selected');
    }
  });
}

// ---------- 网格格子 ----------
function cellFromXY(x, y) {
  const col = Math.floor((x - GRID_LEFT) / CELL_W);
  const row = Math.floor((y - GRID_TOP) / CELL_H);
  if (row < 0 || row >= ROWS || col < 0 || col >= COLS) return null;
  return { row, col };
}
function isCellOccupied(row, col) {
  return state.plants.some((p) => p.row === row && p.col === col);
}
function plantAt(row, col) {
  return state.plants.find((p) => p.row === row && p.col === col);
}

// ---------- 绘制：农场网格(背景) ----------
function drawLawn() {
  // 泥土底色
  ctx.fillStyle = '#8a5a2b';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // 绘制每个格子的泥土纹理
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const x = c * CELL_W;
      const y = r * CELL_H;
      // 深浅相间
      ctx.fillStyle = (r + c) % 2 === 0 ? '#7d5227' : '#8a5a2b';
      ctx.fillRect(x, y, CELL_W, CELL_H);
      // 网格线
      ctx.strokeStyle = 'rgba(60,35,10,.35)';
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, CELL_W, CELL_H);
      // 简单泥土颗粒
      ctx.fillStyle = 'rgba(0,0,0,.08)';
      for (let i = 0; i < 8; i++) {
        const gx = x + randInt(8, CELL_W - 8);
        const gy = y + randInt(8, CELL_H - 8);
        ctx.beginPath();
        ctx.arc(gx, gy, randInt(2, 4), 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
}

// ---------- 绘制植物 ----------
function drawPlantIcon(g, cx, cy, plant, scale, t = 0) {
  g.save();
  g.translate(cx, cy);
  g.scale(scale, scale);
  drawPlantShape(g, plant, t);
  g.restore();
}

function drawPlantShape(g, plant, t = 0, bob = 0) {
  const p = plant.primary_color;
  const a = plant.accent_color;

  switch (plant.shape) {
    case 'round': { // 南瓜射手
      g.fillStyle = shade(p, 1);
      g.beginPath(); g.arc(0, 0, 34, 0, Math.PI * 2); g.fill();
      g.fillStyle = shade(p, 0.8);
      g.beginPath(); g.arc(-12, -18, 9, 0, Math.PI * 2); g.fill();
      g.fillStyle = a; // 藤
      g.beginPath(); g.arc(0, -34, 8, Math.PI, 0); g.fill();
      // 眼睛
      g.fillStyle = '#111';
      g.beginPath(); g.arc(10, -4, 4, 0, Math.PI * 2); g.fill();
      g.beginPath(); g.arc(24, -4, 4, 0, Math.PI * 2); g.fill();
      // 嘴
      g.strokeStyle = '#111'; g.lineWidth = 3;
      g.beginPath(); g.arc(17, 8, 10, 0.2, Math.PI - 0.2); g.stroke();
      break;
    }
    case 'flower': { // 向日葵
      // 花瓣
      g.fillStyle = p;
      for (let i = 0; i < 10; i++) {
        const ang = (i / 10) * Math.PI * 2 + (bob * 0.02);
        const px = Math.cos(ang) * 24;
        const py = Math.sin(ang) * 24;
        g.beginPath(); g.ellipse(px, py, 10, 6, ang, 0, Math.PI * 2); g.fill();
      }
      // 花盘
      g.fillStyle = '#b8860b';
      g.beginPath(); g.arc(0, 0, 16, 0, Math.PI * 2); g.fill();
      g.fillStyle = '#8b5a00';
      g.beginPath(); g.arc(0, 0, 10, 0, Math.PI * 2); g.fill();
      // 茎与叶
      g.fillStyle = a;
      g.fillRect(-3, 20, 6, 18);
      g.beginPath(); g.ellipse(-8, 26, 9, 4, -0.5, 0, Math.PI * 2); g.fill();
      break;
    }
    case 'cactus': { // 仙人掌
      g.fillStyle = p;
      // 主体
      g.beginPath(); g.roundRect(-16, -26, 32, 56, 14); g.fill();
      // 侧臂
      g.beginPath(); g.roundRect(-34, -16, 20, 14, 7); g.fill();
      g.beginPath(); g.roundRect(-30, -26, 14, 12, 7); g.fill();
      g.beginPath(); g.roundRect(14, -10, 20, 14, 7); g.fill();
      g.beginPath(); g.roundRect(18, -20, 14, 12, 7); g.fill();
      // 尖刺
      g.strokeStyle = a; g.lineWidth = 2;
      for (let i = -2; i <= 2; i++) {
        g.beginPath(); g.moveTo(i * 5, -18); g.lineTo(i * 5, -24); g.stroke();
        g.beginPath(); g.moveTo(i * 5, 6); g.lineTo(i * 5, 12); g.stroke();
      }
      // 花
      g.fillStyle = '#f4a6c8';
      g.beginPath(); g.arc(0, -30, 8, 0, Math.PI * 2); g.fill();
      break;
    }
    case 'leaf': { // 寒冰菜
      g.fillStyle = p;
      g.beginPath(); g.ellipse(0, 0, 30, 26, 0, 0, Math.PI * 2); g.fill();
      g.fillStyle = shade(p, 0.75);
      g.beginPath(); g.ellipse(0, -10, 20, 12, 0, 0, Math.PI * 2); g.fill();
      g.fillStyle = a;
      g.beginPath(); g.arc(-14, 2, 5, 0, Math.PI * 2); g.fill();
      g.beginPath(); g.arc(14, 2, 5, 0, Math.PI * 2); g.fill();
      g.fillStyle = '#fff'; g.globalAlpha = 0.7;
      g.beginPath(); g.arc(-8, -6, 3, 0, Math.PI * 2); g.fill();
      g.globalAlpha = 1;
      break;
    }
    case 'melon': { // 西瓜投手
      g.fillStyle = p;
      g.beginPath(); g.arc(0, 12, 30, 0, Math.PI * 2); g.fill();
      g.fillStyle = shade(p, 0.85);
      g.beginPath(); g.ellipse(0, 12, 30, 22, 0, 0, Math.PI * 2); g.fill();
      g.fillStyle = a;
      g.beginPath(); g.arc(0, 2, 9, 0, Math.PI * 2); g.fill();
      // 条纹
      g.strokeStyle = 'rgba(0,60,0,.4)'; g.lineWidth = 3;
      for (let i = -2; i <= 2; i++) {
        g.beginPath(); g.arc(i * 7, 12, 16, 0.4, Math.PI - 0.4); g.stroke();
      }
      // 藤
      g.fillStyle = a;
      g.beginPath(); g.arc(0, -16, 6, Math.PI, 0); g.fill();
      break;
    }
    case 'star': { // 雷电花
      g.fillStyle = p;
      g.beginPath();
      for (let i = 0; i < 8; i++) {
        const ang = (i / 8) * Math.PI * 2 - Math.PI / 2;
        const rad = i % 2 === 0 ? 28 : 12;
        const px = Math.cos(ang) * rad;
        const py = Math.sin(ang) * rad;
        if (i === 0) g.moveTo(px, py); else g.lineTo(px, py);
      }
      g.closePath(); g.fill();
      g.fillStyle = shade(p, 0.7);
      g.beginPath(); g.arc(0, 0, 12, 0, Math.PI * 2); g.fill();
      // 电光闪烁
      g.strokeStyle = a; g.lineWidth = 2; g.globalAlpha = 0.6 + 0.4 * Math.abs(Math.sin(bob * 0.1));
      for (let i = 0; i < 3; i++) {
        g.beginPath();
        g.moveTo(-8, 24 + i * 8);
        g.lineTo(-4, 30 + i * 8);
        g.lineTo(-1, 24 + i * 8);
        g.lineTo(3, 31 + i * 8);
        g.stroke();
      }
      g.globalAlpha = 1;
      break;
    }
    case 'cherry': { // 樱桃炸弹
      const shake = Math.sin(bob * 0.02) * 3;
      g.fillStyle = p;
      g.beginPath(); g.arc(-14 + shake, 4, 22, 0, Math.PI * 2); g.fill();
      g.beginPath(); g.arc(14 - shake, 4, 22, 0, Math.PI * 2); g.fill();
      // 高光
      g.fillStyle = 'rgba(255,255,255,.3)';
      g.beginPath(); g.arc(-18 + shake, -2, 6, 0, Math.PI * 2); g.fill();
      g.beginPath(); g.arc(10 - shake, -2, 6, 0, Math.PI * 2); g.fill();
      // 茎
      g.strokeStyle = a; g.lineWidth = 5;
      g.beginPath(); g.moveTo(0, -2); g.quadraticCurveTo(2, -12, 0, -16); g.stroke();
      break;
    }
    default: {
      g.fillStyle = p;
      g.beginPath(); g.arc(0, 0, 28, 0, Math.PI * 2); g.fill();
    }
  }
}

// ---------- 绘制僵尸 ----------
function drawZombie(z) {
  const g = ctx;
  const bob = Math.sin(z.walk * 0.12) * 6;
  g.save();
  g.translate(z.x, z.y);
  g.scale(z.dir, 1);

  const slow = z.slowed > 0;
  // 身体
  g.fillStyle = slow ? '#5a7a9a' : '#6f8f52';
  g.beginPath(); g.roundRect(-16, -20, 32, 44, 12); g.fill();
  // 头
  g.fillStyle = '#c9b49a';
  g.beginPath(); g.arc(0, -32, 18, 0, Math.PI * 2); g.fill();
  // 眼睛
  g.fillStyle = '#e03a3a';
  g.beginPath(); g.arc(-6, -34, 4, 0, Math.PI * 2); g.fill();
  g.beginPath(); g.arc(6, -34, 4, 0, Math.PI * 2); g.fill();
  // 嘴
  g.fillStyle = '#5a3a1a';
  g.beginPath(); g.arc(0, -24, 6, 0.2, Math.PI - 0.2); g.fill();
  // 手臂（向前伸）
  const arm = z.dir * (18 + bob * 0.3);
  g.strokeStyle = '#a8896b'; g.lineWidth = 7;
  g.beginPath(); g.moveTo(4, -8); g.lineTo(30 + bob * 0.4, -14); g.stroke();
  g.beginPath(); g.moveTo(-4, -8); g.lineTo(-24 - bob * 0.4, -18); g.stroke();
  // 腿
  g.strokeStyle = '#4a5a35'; g.lineWidth = 7;
  g.beginPath(); g.moveTo(-6, 22); g.lineTo(-10 + bob, 30); g.stroke();
  g.beginPath(); g.moveTo(6, 22); g.lineTo(10 - bob, 30); g.stroke();
  // 血条
  const w = 36;
  g.fillStyle = 'rgba(0,0,0,.6)';
  g.fillRect(-w / 2, -56, w, 6);
  g.fillStyle = '#4caf50';
  g.fillRect(-w / 2, -56, w * Math.max(0, z.hp / z.maxHp), 6);

  // 被冻结标记
  if (slow) {
    g.fillStyle = 'rgba(126,200,227,.6)';
    g.beginPath(); g.arc(0, -32, 19, 0, Math.PI * 2); g.fill();
    g.strokeStyle = '#fff'; g.lineWidth = 2;
    g.beginPath(); g.moveTo(-6, -38); g.lineTo(-4, -32); g.stroke();
    g.beginPath(); g.moveTo(2, -36); g.lineTo(4, -30); g.stroke();
  }
  g.restore();
}

// ---------- 绘制子弹 ----------
function drawBullet(b) {
  const g = ctx;
  g.save();
  g.translate(b.x, b.y);
  switch (b.type) {
    case 'seed':
      g.fillStyle = b.color;
      g.beginPath(); g.arc(0, 0, 7, 0, Math.PI * 2); g.fill();
      g.fillStyle = shade(b.color, 0.7);
      g.beginPath(); g.arc(0, 0, 4, 0, Math.PI * 2); g.fill();
      break;
    case 'needle':
      g.fillStyle = b.color;
      g.save(); g.rotate(Math.PI / 2);
      g.beginPath(); g.moveTo(0, -9); g.lineTo(5, 6); g.lineTo(-5, 6); g.closePath(); g.fill();
      g.restore();
      break;
    case 'ice':
      g.fillStyle = b.color;
      g.beginPath(); g.arc(0, 0, 8, 0, Math.PI * 2); g.fill();
      g.fillStyle = '#fff'; g.globalAlpha = .6;
      g.beginPath(); g.arc(-2, -2, 3, 0, Math.PI * 2); g.fill();
      g.globalAlpha = 1;
      break;
    case 'watermelon':
      g.fillStyle = '#5cb85c';
      g.beginPath(); g.arc(0, 0, 10, 0, Math.PI * 2); g.fill();
      g.strokeStyle = 'rgba(0,60,0,.4)'; g.lineWidth = 2;
      g.beginPath(); g.arc(0, 0, 5, 0, Math.PI * 2); g.stroke();
      break;
    case 'bolt':
      g.strokeStyle = '#f1c40f'; g.lineWidth = 3;
      g.shadowColor = '#f1c40f'; g.shadowBlur = 10;
      g.beginPath(); g.moveTo(-4, 6); g.lineTo(0, 0); g.lineTo(4, -6);
      g.moveTo(0, 0); g.lineTo(0, -10); g.stroke();
      g.shadowBlur = 0;
      break;
    case 'explosion': { // 爆炸特效
      const a = b.progress < 1 ? b.progress : 1;
      const rad = 20 + 70 * a;
      g.globalAlpha = 0.9 * (1 - b.progress);
      const grad = g.createRadialGradient(0, 0, 5, 0, 0, rad);
      grad.addColorStop(0, '#fff');
      grad.addColorStop(0.4, '#ffd400');
      grad.addColorStop(1, 'rgba(255,60,0,0)');
      g.fillStyle = grad;
      g.beginPath(); g.arc(0, 0, rad, 0, Math.PI * 2); g.fill();
      g.globalAlpha = 1;
      break;
    }
  }
  g.restore();
}

// ---------- 绘制阳光 ----------
function drawSunDrop(s) {
  const g = ctx;
  g.save();
  g.translate(s.x, s.y);
  const pulse = 1 + 0.08 * Math.sin(s.t * 0.1);
  g.scale(pulse, pulse);
  g.fillStyle = '#ffd400';
  g.beginPath(); g.arc(0, 0, 14, 0, Math.PI * 2); g.fill();
  g.fillStyle = '#ffed4d';
  g.beginPath(); g.arc(0, 0, 10, 0, Math.PI * 2); g.fill();
  g.strokeStyle = '#c9a000'; g.lineWidth = 2;
  for (let i = 0; i < 8; i++) {
    const ang = (i / 8) * Math.PI * 2;
    g.beginPath();
    g.moveTo(Math.cos(ang) * 14, Math.sin(ang) * 14);
    g.lineTo(Math.cos(ang) * 20, Math.sin(ang) * 20);
    g.stroke();
  }
  g.restore();
}

// ---------- 更新逻辑 ----------

function fireBullet(plant, target) {
  const db = plant.db;
  let b = null;
  if (db.attack_type === 'shooter') {
    b = {
      type: db.bullet_type,
      color: accColorFor(db),
      x: plant.x, y: plant.y - 10,
      vx: db.bullet_speed,
      vy: 0,
      row: plant.row, damage: db.damage,
      hit: false, dead: false,
      lob: false, t: 0
    };
  } else if (db.attack_type === 'lobber') {
    b = {
      type: 'watermelon', color: db.primary_color,
      x: plant.x, y: plant.y - 20,
      vx: db.bullet_speed, vy: 0,
      row: plant.row, damage: db.damage,
      hit: false, dead: false,
      lob: true, t: 0,
      targetX: target ? target.x : plant.x + 500,
      targetY: target ? target.y : LANE_Y(plant.row)
    };
  }
  if (b) state.bullets.push(b);
  plant.recoil = 1;
}

function accColorFor(db) {
  if (db.bullet_type === 'ice') return '#7ec8e3';
  if (db.bullet_type === 'needle') return '#e8e8c8';
  if (db.bullet_type === 'bolt') return '#f1c40f';
  return db.primary_color;
}

function update(dt) {
  if (!state.running || state.over) return;
  if (state.waveTimer > 0) {
    state.waveTimer -= dt;
  }

  // --- 阳光自动增长（随时间缓增，保证可玩）---
  state.sun += dt * 5;

  // --- 向日葵生产阳光 ---
  state.plants.forEach((p) => {
    if (p.db.attack_type === 'sun' && p.db.category === '生产') {
      p.progress = (p.progress || 0) + dt;
      if (p.progress >= 10) {
        p.progress = 0;
        state.sunDrops.push({
          x: p.x + rand(-20, 20), y: p.y,
          groundY: p.y + 30, t: 0, phase: 'fall', value: 25
        });
      }
    }
  });

  // --- 植物通用射击 / 特效 ---
  state.plants.forEach((p) => {
    if (!p.alive) return;
    if (p.db.attack_type === 'bomb') {
      // 樱桃炸弹计时爆炸
      p.progress = (p.progress || 0) + dt;
      p.flash = true;
      if (p.progress >= 2) explodeBomb(p);
      return;
    }
    // 当前行是否有僵尸
    const rowZombies = state.zombies.filter(
      (z) => z.alive && Math.abs(z.row - p.row) < 0.5 && z.x > p.x
    );
    if (rowZombies.length === 0) {
      p.cooldown = Math.min(p.cooldown || 0, 0.3);
      return;
    }
    p.cooldown = (p.cooldown || 0) + dt;
    if (p.cooldown >= p.db.fire_rate) {
      p.cooldown = 0;
      const target = rowZombies[0];
      fireBullet(p, target);
    }
  });

  // --- 子弹移动 ---
  state.bullets.forEach((b) => {
    if (b.dead) return;
    if (b.lob) {
      b.t += dt;
      const dur = 1.0;
      const prog = b.t / dur;
      if (prog >= 1) {
        explodeBullet(b);
        return;
      }
      const startY = b.y;
      b.x = b.targetX + (b.x - b.targetX) * (1 - prog);
      b.y = startY - Math.sin(prog * Math.PI) * 120;
    } else {
      b.x += b.vx * dt;
    }
    if (b.x > canvas.width + 40 || b.x < -40) b.dead = true;
  });

  // 子弹命中检测（直射型）
  state.bullets.forEach((b) => {
    if (b.dead || b.hit || b.lob) return;
    const victims = state.zombies.filter((z) => {
      if (!z.alive) return false;
      if (Math.abs(z.row - b.row) > 0.5) return false;
      return Math.abs(z.x - b.x) < 55;
    });
    if (victims.length > 0) {
      const v = victims[0];
      v.hp -= b.damage;
      v.flash = 1;
      if (b.type === 'ice') v.slowed = 6;
      if (v.hp <= 0) { killZombie(v); }
      b.hit = true;
      b.dead = true;
    }
  });

  // 西瓜落地溅射
  function explodeBullet(b) {
    state.bullets.forEach((zb, i) => { if (zb === b) { zb.dead = true; } });
    b.dead = true;
    state.explosions.push({ x: b.targetX, y: b.targetY, t: 0 });
    state.zombies.forEach((z) => {
      if (!z.alive) return;
      const dist = Math.hypot(z.x - b.targetX, z.y - b.targetY);
      if (dist < 90) {
        z.hp -= b.damage;
        z.flash = 1;
        if (z.hp <= 0) killZombie(z);
      }
    });
  }

  // --- 僵尸移动 ---
  state.zombies.forEach((z) => {
    if (!z.alive) return;
    z.walk += dt * 10;
    if (z.slowed > 0) z.slowed -= dt;
    z.flash = Math.max(0, (z.flash || 0) - dt * 4);
    const speed = (z.slowed > 0 ? z.speed * 0.4 : z.speed) * z.dir;
    z.x += speed * dt;
    z.y = LANE_Y(z.row);
    if (z.x < 40) { gameOver(false); return; }

    // 啃咬前方植物
    const block = state.plants.find((p) => {
      const rowGap = Math.abs(p.row - z.row);
      return p.alive && rowGap < 0.5 && Math.abs(p.x - z.x) < 40;
    });
    if (block) {
      block.hp -= dt * 40;
      z.eating = true;
      block.damagedFlash = 1;
      if (block.hp <= 0) {
        block.alive = false;
        block.hp = 0;
      }
    } else {
      z.eating = false;
    }
  });

  state.plants.forEach((p) => {
    if (p.damagedFlash) p.damagedFlash = Math.max(0, p.damagedFlash - dt * 4);
    if (p.recoil) p.recoil = Math.max(0, p.recoil - dt * 6);
  });

  // --- 阳光掉落收集 ---
  state.sunDrops.forEach((s) => {
    if (s.phase === 'fall') {
      s.y += 45 * dt;
      if (s.y >= s.groundY) { s.phase = 'idle'; }
    }
    s.t += dt;
    // 点击收集在 mouse 事件处理
  });

  // --- 爆炸特效 ---
  state.explosions.forEach((e) => e.t += dt);
  state.explosions = state.explosions.filter((e) => e.t < 1);

  // --- 波次生成僵尸 ---
  state.spawnTimer -= dt;
  if (state.spawnTimer <= 0 && state.waveTimer <= 0) {
    state.spawnTimer = rand(3.5, 6);
    spawnZombie();
  }
  if (state.zombies.filter((z) => z.alive).length >= 15) state.spawnTimer = 3;

  // 波浪推进
  if (state.waveTimer <= 0 && state.kills >= state.wave * 4) {
    state.wave++;
    state.waveTimer = 8;
    waveInfoEl.textContent = `第 ${state.wave} 波`;
    showWaveToast();
  }

  // 过滤死亡
  state.plants = state.plants.filter((p) => p.alive || p.db.attack_type === 'bomb');
  state.zombies = state.zombies.filter((z) => z.alive);
  state.bullets = state.bullets.filter((b) => !b.dead);
  state.sunDrops = state.sunDrops.filter((s) => s.t < 25);

  // 更新 HUD
  sunCountEl.textContent = Math.floor(state.sun);
  killInfoEl.textContent = `击杀: ${state.kills}`;
  updateSeedBank();
}

function explodeBomb(p) {
  state.explosions.push({ x: p.x, y: p.y, t: 0 });
  state.zombies.forEach((z) => {
    if (!z.alive) return;
    const dist = Math.hypot(z.x - p.x, z.y - p.y);
    if (dist < 110) {
      z.hp -= p.db.damage;
      z.flash = 1;
      if (z.hp <= 0) killZombie(z);
    }
  });
  p.alive = false;
}

function killZombie(z) {
  z.alive = false;
  state.kills++;
  // 掉落阳光
  state.sunDrops.push({
    x: z.x, y: z.y, groundY: z.y + 30, t: 0, phase: 'fall', value: 25
  });
}

function spawnZombie() {
  const row = randInt(0, ROWS - 1);
  // 僵尸统一从右侧进入农庄，向左侧的植物走过去
  const dir = -1;
  const hp = 100 + state.wave * 15;
  const speed = 22 + state.wave * 2;
  const z = {
    row, dir,
    x: canvas.width + rand(0, 60),
    y: LANE_Y(row),
    hp, maxHp: hp,
    speed,
    walk: 0, alive: true, slowed: 0, flash: 0, eating: false
  };
  state.zombies.push(z);
}

function showWaveToast() {
  // 简单地在 canvas 顶部画提示
  state.toast = { text: `第 ${state.wave} 波僵尸来袭!`, t: 0 };
}

function addSunAt(x, y, value) {
  state.sun += value;
}

// ---------- 渲染 ----------
function render(dt) {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  drawLawn();

  // 放置提示高亮
  highlightCells();

  // 炸弹植物闪烁
  state.plants.forEach((p) => {
    const bob = p.db.shape === 'cherry' ? performance.now() : 0;
    const shake = p.damagedFlash > 0 ? Math.sin(performance.now() * 0.05) * 2 : 0;
    ctx.save();
    ctx.translate(p.x + shake, p.y);
    if (p.damagedFlash > 0) { ctx.globalAlpha = 0.6; }
    drawPlantShape(ctx, p.db, performance.now(), bob);
    ctx.restore();
    // 血条
    if (p.maxHp && p.hp < p.maxHp) {
      const w = 40;
      ctx.fillStyle = 'rgba(0,0,0,.6)';
      ctx.fillRect(p.x - w / 2, p.y - 52, w, 5);
      ctx.fillStyle = '#4caf50';
      ctx.fillRect(p.x - w / 2, p.y - 52, w * Math.max(0, p.hp / p.maxHp), 5);
    }
  });

  // 僵尸
  state.zombies.forEach((z) => { if (z.alive) drawZombie(z); });

  // 子弹/特效
  state.explosions.forEach((e) => drawBullet({ type: 'explosion', x: e.x, y: e.y, progress: e.t }));
  state.bullets.forEach((b) => drawBullet(b));

  // 阳光
  state.sunDrops.forEach((s) => drawSunDrop(s));

  // 波次提示
  if (state.toast && state.toast.t < 2) {
    state.toast.t += dt;
    ctx.globalAlpha = Math.max(0, 1 - state.toast.t / 2);
    ctx.font = 'bold 40px "Microsoft YaHei"';
    ctx.textAlign = 'center';
    ctx.fillStyle = '#ffd400';
    ctx.strokeStyle = '#4a3315';
    ctx.lineWidth = 5;
    ctx.strokeText(state.toast.text, canvas.width / 2, 200);
    ctx.fillText(state.toast.text, canvas.width / 2, 200);
    ctx.globalAlpha = 1;
    ctx.textAlign = 'start';
  }
}

function highlightCells() {
  if (!state.selectedPlant) return;
  const plant = plantsDb.find((p) => p.id === state.selectedPlant);
  if (!plant) return;
  ctx.strokeStyle = 'rgba(255,255,255,.7)';
  ctx.fillStyle = 'rgba(120,255,120,.18)';
  ctx.lineWidth = 3;
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      if (isCellOccupied(r, c)) continue;
      ctx.fillRect(c * CELL_W, r * CELL_H, CELL_W, CELL_H);
      ctx.strokeRect(c * CELL_W, r * CELL_H, CELL_W, CELL_H);
    }
  }
}

// ---------- 输入事件 ----------
function updatePlantHint() {
  if (!state.selectedPlant) { plantHint.style.display = 'none'; return; }
  plantHint.style.display = 'block';
}

canvas.addEventListener('mousemove', (e) => {
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const y = e.clientY - rect.top;
  if (state.selectedPlant) {
    plantHint.style.left = (x - 25) + 'px';
    plantHint.style.top = (y - 15) + 'px';
    plantHint.innerHTML =
      `<span style="color:#ffd400">${plantsDb.find(p => p.id === state.selectedPlant)?.name || ''}</span>`;
  }
});

canvas.addEventListener('click', (e) => {
  const rect = canvas.getBoundingClientRect();
  const x = e.clientX - rect.left;
  const y = e.clientY - rect.top;

  // 点击阳光（优先）
  for (const s of state.sunDrops) {
    if (s.t > 8) continue;
    const dist = Math.hypot(s.x - x, s.y - y);
    if (dist < 26) {
      addSunAt(s.x, s.y, s.value);
      s.dead = true;
      state.sunDrops = state.sunDrops.filter((d) => !d.dead);
      return;
    }
  }

  // 种植植物
  if (state.selectedPlant) {
    const cell = cellFromXY(x, y);
    if (!cell) return;
    const plant = plantsDb.find((p) => p.id === state.selectedPlant);
    if (!plant) return;
    if (state.sun < plant.cost) return;
    if (isCellOccupied(cell.row, cell.col)) return;

    state.sun -= plant.cost;
    state.plants.push({
      id: state.selectedPlant,
      db: plant,
      row: cell.row,
      col: cell.col,
      x: CELL_CX(cell.col),
      y: LANE_Y(cell.row),
      hp: plant.hp,
      maxHp: plant.hp,
      cooldown: 0,
      progress: 0,
      alive: true,
      recoil: 0,
      damagedFlash: 0
    });
    state.selectedPlant = null;
    document.querySelectorAll('.seedCard').forEach((c) => c.classList.remove('selected'));
    updatePlantHint();
    updateSeedBank();
  }
});

// ---------- 游戏流程 ----------
function startGame() {
  state = {
    sun: 150,
    selectedPlant: null,
    plants: [],
    zombies: [],
    bullets: [],
    sunDrops: [],
    explosions: [],
    wave: 1,
    kills: 0,
    running: true,
    over: false,
    win: false,
    lastTime: performance.now(),
    spawnTimer: 5,
    waveTimer: 3,
    toast: { text: '僵尸来袭! 种植植物防御吧!', t: 0 }
  };
  waveInfoEl.textContent = '第 1 波';
  overlay.classList.add('hidden');
  buildSeedBank();
  updateSeedBank();
}

function gameOver(win) {
  state.running = false;
  state.over = true;
  state.win = win;
  overlay.classList.remove('hidden');
  overlayTitle.textContent = win ? '🎉 胜利!' : '💀 失败';
  overlayMsg.textContent = win
    ? `你成功击退了僵尸大军! 击杀 ${state.kills} 只僵尸。`
    : `僵尸闯入了农庄! 你击杀了 ${state.kills} 只僵尸。`;
}

// 主循环
function loop(t) {
  const dt = Math.min((t - state.lastTime) / 1000, 0.05);
  state.lastTime = t;
  update(dt);
  render(dt);
  requestAnimationFrame(loop);
}

restartBtn.addEventListener('click', startGame);
overlayBtn.addEventListener('click', startGame);

// 启动
async function init() {
  await loadPlants();
  startGame();
  requestAnimationFrame((t) => {
    state.lastTime = t;
    requestAnimationFrame(loop);
  });
}

// ctx.roundRect 兼容
if (!CanvasRenderingContext2D.prototype.roundRect) {
  CanvasRenderingContext2D.prototype.roundRect = function (x, y, w, h, r) {
    if (typeof r === 'number') r = { tl: r, tr: r, br: r, bl: r };
    else r = { tl: r, tr: r, br: r, bl: r };
    this.moveTo(x + r.tl, y);
    this.lineTo(x + w - r.tr, y);
    this.quadraticCurveTo(x + w, y, x + w, y + r.tr);
    this.lineTo(x + w, y + h - r.br);
    this.quadraticCurveTo(x + w, y + h, x + w - r.br, y + h);
    this.lineTo(x + r.bl, y + h);
    this.quadraticCurveTo(x, y + h, x, y + h - r.bl);
    this.lineTo(x, y + r.tl);
    this.quadraticCurveTo(x, y, x + r.tl, y);
    this.closePath();
    return this;
  };
}

init();
