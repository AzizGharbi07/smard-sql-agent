-- Initialize schemas and least-privilege roles matching Project 1 (smard-elt-monitor)
-- plus isolated agent_ops schema for Text-to-SQL observability traces.

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS marts;
CREATE SCHEMA IF NOT EXISTS quarantine;
CREATE SCHEMA IF NOT EXISTS agent_ops;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;

-- Read-only analytics role used strictly by the Text-to-SQL query executor.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'smard_ro') THEN
        CREATE ROLE smard_ro WITH LOGIN PASSWORD 'smard_ro_password';
    END IF;
END
$$;

-- Least-privilege observability role (DML only on agent_ops, zero access to SMARD writes/DDL).
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'agent_ops_app') THEN
        CREATE ROLE agent_ops_app WITH LOGIN PASSWORD 'agent_ops_password';
    END IF;
END
$$;

GRANT USAGE ON SCHEMA raw, staging, marts, quarantine TO smard_ro;
REVOKE ALL ON SCHEMA agent_ops FROM smard_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA staging GRANT SELECT ON TABLES TO smard_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA marts GRANT SELECT ON TABLES TO smard_ro;

GRANT USAGE ON SCHEMA agent_ops TO agent_ops_app;
REVOKE ALL ON SCHEMA raw, staging, marts, quarantine FROM agent_ops_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent_ops
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO agent_ops_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA agent_ops
    GRANT USAGE, SELECT ON SEQUENCES TO agent_ops_app;

-- Create database for optional self-hosted Langfuse (docker compose --profile langfuse)
SELECT 'CREATE DATABASE langfuse'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'langfuse')\gexec
