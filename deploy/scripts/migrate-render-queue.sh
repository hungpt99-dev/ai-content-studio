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
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0;
ALTER TABLE render_jobs ADD COLUMN IF NOT EXISTS cost_credits DOUBLE PRECISION NOT NULL DEFAULT 0;
ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS oauth_scopes JSONB NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE social_accounts ADD COLUMN IF NOT EXISTS oauth_expires_at TIMESTAMPTZ;
CREATE TABLE IF NOT EXISTS webhook_endpoints (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  org_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  name VARCHAR(160) NOT NULL,
  url TEXT NOT NULL,
  secret TEXT NOT NULL,
  events JSONB NOT NULL DEFAULT '[]'::jsonb,
  is_active BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS webhook_deliveries (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  endpoint_id UUID NOT NULL REFERENCES webhook_endpoints(id) ON DELETE CASCADE,
  event VARCHAR(64) NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  status VARCHAR(24) NOT NULL DEFAULT 'pending',
  attempts INTEGER NOT NULL DEFAULT 0,
  last_error TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  delivered_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_webhook_org ON webhook_endpoints (org_id);
CREATE INDEX IF NOT EXISTS ix_webhook_delivery_status ON webhook_deliveries (status, created_at);
SQL

echo "render queue schema migration: ok"