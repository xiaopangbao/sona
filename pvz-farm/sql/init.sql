-- ============================================================
-- 植物大战僵尸(农庄版) - 数据库初始化脚本
-- 创建数据库与植物表，并插入7种不同外观的植物
-- ============================================================

CREATE DATABASE IF NOT EXISTS pvz_farm
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE pvz_farm;

-- ------------------------------------------------------------
-- 植物表
-- ------------------------------------------------------------
DROP TABLE IF EXISTS plants;

CREATE TABLE plants (
  id            INT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '植物 ID',
  name          VARCHAR(50)  NOT NULL                COMMENT '植物名称',
  shape         VARCHAR(20)  NOT NULL                COMMENT '外形(圆形/星形/子弹形等)',
  primary_color VARCHAR(30)  NOT NULL                COMMENT '主体颜色',
  accent_color  VARCHAR(30)  NOT NULL                COMMENT '点缀颜色',
  attack_type   VARCHAR(20)  NOT NULL                COMMENT '攻击类型(射弹/增益/爆炸/多发射弹)',
  bullet_type   VARCHAR(20)  NOT NULL                COMMENT '子弹外形(种子/尖刺/冰球/西瓜/闪电/豌豆)',
  category      VARCHAR(20)  NOT NULL                COMMENT '分类(攻击/生产/特殊)',
  cost          INT UNSIGNED NOT NULL                COMMENT '阳光消耗',
  hp            INT UNSIGNED NOT NULL                COMMENT '生命值',
  damage        INT UNSIGNED NOT NULL                COMMENT '单次伤害',
  fire_rate     FLOAT        NOT NULL                COMMENT '攻击间隔(秒)',
  bullet_speed  INT UNSIGNED NOT NULL                COMMENT '子弹飞行速度',
  description   VARCHAR(255) NOT NULL                COMMENT '描述',
  PRIMARY KEY (id),
  UNIQUE KEY uk_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
  COMMENT='农庄版植物大战僵尸 - 植物配置表';

-- ------------------------------------------------------------
-- 插入 7 种不同外形的植物
-- ------------------------------------------------------------
INSERT INTO plants
  (name, shape, primary_color, accent_color, attack_type, bullet_type, category, cost, hp, damage, fire_rate, bullet_speed, description)
VALUES
  ('南瓜射手', 'round',   '#F28C28', '#8CC63F', 'shooter',  'seed',    '攻击', 100, 80, 20, 1.4,  300, '圆滚滚的南瓜，稳稳吐出橙色小种子，是农庄的先锋射手。'),
  ('向日葵',   'flower',  '#FFD400', '#6B8E23', 'sun',      'sun',     '生产',  50, 60,  0, 0.0,    0, '金黄色的花朵，在阳光下不断产生阳光，为农庄补充资源。'),
  ('仙人掌',   'cactus',  '#3E9B4F', '#2F6B3A', 'shooter',  'needle',  '攻击', 150, 90, 35, 1.2,  450, '满身尖刺的仙人掌，快速射出又尖又快的针刺，穿透力极强。'),
  ('寒冰菜',   'leaf',    '#7EC8E3', '#2A7FD4', 'shooter',  'ice',     '特殊', 175, 80, 15, 1.5,  350, '带着冰霜的蓝色蔬菜，发射冰球冻住僵尸，让它们缓慢爬行。'),
  ('西瓜投手', 'melon',   '#5CB85C', '#2B7A2B', 'lobber',   'watermelon','攻击', 200, 120, 40, 2.0, 220, '沉甸甸的西瓜，把大西瓜高高抛起砸向僵尸，造成范围溅射。'),
  ('雷电花',   'star',    '#9B59B6', '#F1C40F', 'shooter',  'bolt',    '特殊', 225, 70, 50, 1.8,  600, '浑身闪光的紫色花朵，射出噼啪作响的闪电，蕴含着惊人爆发力。'),
  ('樱桃炸弹', 'cherry',  '#E74C3C', '#1B7F3B', 'bomb',     'explosion','特殊', 300, 60, 120, 0.0,  0, '红艳艳的双樱桃，放置在田里会自爆，清理一片区域的僵尸。');

-- 验证
SELECT id, name, shape, primary_color, attack_type, cost, hp, damage
FROM plants ORDER BY id;
