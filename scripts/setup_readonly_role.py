"""Create or update the read-only PostgreSQL role used by the MCP server."""
import os
import sys

import psycopg
from psycopg import sql


def main() -> int:
    admin_dsn = os.environ.get("DATABASE_URL") or (
        f"postgresql://{os.environ.get('POSTGRES_USER', 'plantpulse')}:"
        f"{os.environ.get('POSTGRES_PASSWORD', 'plantpulse_local_dev')}@"
        f"{os.environ.get('POSTGRES_HOST', 'localhost')}:"
        f"{os.environ.get('POSTGRES_PORT', '5432')}/"
        f"{os.environ.get('POSTGRES_DB', 'plantpulse')}"
    )
    admin_dsn = admin_dsn.replace("postgresql+psycopg://", "postgresql://")

    ro_user = os.environ.get("POSTGRES_RO_USER", "plantpulse_ro")
    ro_password = os.environ.get("POSTGRES_RO_PASSWORD", "")
    if not ro_password:
        print("POSTGRES_RO_PASSWORD must be set", file=sys.stderr)
        return 1

    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ro_user,))
            exists = cur.fetchone() is not None
            if not exists:
                cur.execute(
                    sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {}").format(
                        sql.Identifier(ro_user),
                        sql.Literal(ro_password),
                    )
                )
            else:
                cur.execute(
                    sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                        sql.Identifier(ro_user),
                        sql.Literal(ro_password),
                    )
                )

            db_name = os.environ.get("POSTGRES_DB", "plantpulse")
            cur.execute(
                sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                    sql.Identifier(db_name),
                    sql.Identifier(ro_user),
                )
            )
            cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(ro_user)))
            cur.execute(
                sql.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}").format(
                    sql.Identifier(ro_user)
                )
            )
            cur.execute(
                sql.SQL("GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                    sql.Identifier(ro_user)
                )
            )
            cur.execute(
                sql.SQL(
                    "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO {}"
                ).format(sql.Identifier(ro_user))
            )
    print(f"Read-only role '{ro_user}' configured successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
