-- auto-analyze0 MySQL 8 参考建表脚本(v3:明细行入 MySQL,无独立任务队列)
-- 说明:应用首选用 `flask --app run init-db`(基于 SQLAlchemy 模型)自动建表,
--       本文件仅供手工建库 / DBA 审核使用,字段与 app/models 保持一致。

CREATE DATABASE IF NOT EXISTS auto_analyze
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_unicode_ci;

USE auto_analyze;

CREATE TABLE IF NOT EXISTS users (
  id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  username      VARCHAR(64)  NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  display_name  VARCHAR(64)  NOT NULL DEFAULT '',
  is_active     TINYINT(1)   NOT NULL DEFAULT 1,
  is_admin      TINYINT(1)   NOT NULL DEFAULT 0,
  created_at    DATETIME     NOT NULL,
  last_login_at DATETIME     NULL,
  KEY ix_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS datasets (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  owner_id     BIGINT UNSIGNED NOT NULL,
  name         VARCHAR(128) NOT NULL DEFAULT '',
  filename     VARCHAR(255) NOT NULL DEFAULT '',
  storage_path VARCHAR(512) NOT NULL,
  rows_count   INT          NOT NULL DEFAULT 0,
  columns_json JSON         NOT NULL,
  data_version VARCHAR(40)  NOT NULL DEFAULT '',
  status       VARCHAR(16)  NOT NULL DEFAULT 'ready',
  created_at   DATETIME     NOT NULL,
  KEY ix_datasets_owner (owner_id),
  CONSTRAINT fk_dataset_owner FOREIGN KEY (owner_id) REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 明细行表:每行一个记录,payload_json 为列名->值的映射,按 row_index 稳定排序
CREATE TABLE IF NOT EXISTS dataset_rows (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  dataset_id   BIGINT UNSIGNED NOT NULL,
  row_index    INT            NOT NULL,
  payload_json JSON           NOT NULL,
  KEY ix_rows_dataset (dataset_id, row_index),
  CONSTRAINT fk_rows_dataset FOREIGN KEY (dataset_id) REFERENCES datasets (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS pipeline_runs (
  id               BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  owner_id         BIGINT UNSIGNED NOT NULL,
  dataset_id       BIGINT UNSIGNED NULL,
  kind             VARCHAR(16) NOT NULL DEFAULT 'pipeline',
  status           VARCHAR(16) NOT NULL DEFAULT 'pending',
  group_id         VARCHAR(64) NOT NULL UNIQUE,
  stage_name       VARCHAR(32) NOT NULL DEFAULT '',
  provider         VARCHAR(32) NOT NULL DEFAULT 'aliyun',
  model            VARCHAR(64) NOT NULL DEFAULT '',
  payload_json     JSON        NOT NULL,
  stages_json      JSON        NOT NULL,
  answer           LONGTEXT    NULL,
  result_json      JSON        NOT NULL,
  summary_path     VARCHAR(512) NOT NULL DEFAULT '',
  error            TEXT        NULL,
  total_elapsed    FLOAT       NULL,
  cancel_requested TINYINT(1)  NOT NULL DEFAULT 0,
  created_at       DATETIME    NOT NULL,
  started_at       DATETIME    NULL,
  finished_at      DATETIME    NULL,
  KEY idx_run_kind_status (kind, status),
  KEY idx_run_owner_created (owner_id, created_at),
  CONSTRAINT fk_run_owner   FOREIGN KEY (owner_id)   REFERENCES users (id)    ON DELETE CASCADE,
  CONSTRAINT fk_run_dataset FOREIGN KEY (dataset_id) REFERENCES datasets (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
