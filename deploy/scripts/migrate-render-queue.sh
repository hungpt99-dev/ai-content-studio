#!/usr/bin/env bash
# Idempotent schema migration for the persistent render queue.
# Safe to run on every install/update: ADD COLUMN IF NOT EXISTS only.
set -euo pipefail

DB_URL="${DATABASE_URL:?DATABASE_URL is required}"
PSQL=(psql "$DB_URL" -v ON_ERROR_STOP=1 -q)

"${PSQL[@]}" <<'SQL'
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS scope VARCHAR(32) DEFAULT 'full';
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS operations JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS attempt INTEGER NOT NULL DEFAULT 1;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS max_attempts INTEGER NOT NULL DEFAULT 3;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS next_attempt_at TIMESTAMPTZ;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS progress INTEGER NOT NULL DEFAULT 0;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS worker_id VARCHAR(128);
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS queued_at TIMESTAMPTZ DEFAULT NOW();
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS ix_render_job_status ON render_jobs (status, next_attempt_at);
SQL

echo "render queue schema migration: ok"