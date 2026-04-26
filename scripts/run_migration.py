"""One-off migration: create identity.user_quota_overrides table."""
import os
from sqlalchemy import create_engine, text

url = (
    f"postgresql://{os.environ['A2TW_PG_USER']}:{os.environ['A2TW_PG_PASSWORD']}"
    f"@{os.environ['A2TW_PG_HOST']}:{os.environ['A2TW_PG_PORT']}"
    f"/{os.environ['A2TW_PG_DATABASE']}"
)
engine = create_engine(url)
with engine.connect() as conn:
    conn.execute(text("""
        CREATE TABLE IF NOT EXISTS identity.user_quota_overrides (
            user_id              UUID PRIMARY KEY,
            max_workspaces       INTEGER,
            max_agents           INTEGER,
            max_mobs             INTEGER,
            max_deployed_systems INTEGER,
            monthly_token_limit  BIGINT,
            created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT fk_user_quota_overrides_user_id
                FOREIGN KEY (user_id) REFERENCES identity.users (id) ON DELETE CASCADE
        )
    """))
    conn.execute(text("""
        CREATE OR REPLACE TRIGGER trg_user_quota_overrides_updated_at
            BEFORE UPDATE ON identity.user_quota_overrides
            FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at()
    """))
    conn.commit()
    print("Migration complete: identity.user_quota_overrides created")
