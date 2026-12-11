import psycopg
from psycopg.rows import dict_row


DB_CONFIG = {
    "host": "127.0.0.1",
    "port": 5432,
    "dbname": "sysguard",
    "user": "sysguard_app",
}


def get_connection():
    """Establish a PostgreSQL connection using .pgpass authentication."""
    return psycopg.connect(
        **DB_CONFIG,
        row_factory=dict_row
    )


def load_devices():
    """Retrieve devices currently enabled for monitoring."""
    query = """
        SELECT
            id,
            name,
            device_type,
            host(ip_address) AS ip_address,
            http_port,
            monitoring_enabled,
            recovery_enabled
        FROM public.devices
        WHERE monitoring_enabled = TRUE
        ORDER BY id;
    """

    with get_connection() as connection:
        return connection.execute(query).fetchall()


def load_open_failures():
    """
    Retrieve the latest open failure incident for each device.

    Returns a dictionary keyed by device name, with the failure ID
    as its value.
    """
    query = """
        SELECT DISTINCT ON (d.id)
            d.name AS device_name,
            f.id AS failure_id
        FROM public.failures f
        JOIN public.devices d
            ON d.id = f.device_id
        WHERE f.status = 'OPEN'
        ORDER BY d.id, f.detected_at DESC, f.id DESC;
    """

    with get_connection() as connection:
        rows = connection.execute(query).fetchall()

    return {
        row["device_name"]: row["failure_id"]
        for row in rows
    }


def create_failure(device_id, previous_state, current_state):
    """Create a new failure incident and return its database ID."""
    query = """
        INSERT INTO public.failures (
            device_id,
            previous_state,
            current_state,
            detected_at,
            status
        )
        VALUES (%s, %s, %s, CURRENT_TIMESTAMP, 'OPEN')
        RETURNING id;
    """

    with get_connection() as connection:
        result = connection.execute(
            query,
            (device_id, previous_state, current_state)
        ).fetchone()

    return result["id"]


def resolve_failure(failure_id):
    """Mark an open failure incident as resolved."""
    query = """
        UPDATE public.failures
        SET
            status = 'RESOLVED',
            resolved_at = CURRENT_TIMESTAMP
        WHERE id = %s
          AND status = 'OPEN'
        RETURNING id;
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            (failure_id,)
        ).fetchone() is not None


def create_recovery(
    failure_id,
    outcome,
    previous_state,
    current_state,
    reason=None
):
    """
    Create a recovery attempt linked to a failure incident.

    EXECUTED indicates that the remote command was successfully
    submitted. Its final verification outcome is recorded separately.
    """
    query = """
        INSERT INTO public.recoveries (
            failure_id,
            outcome,
            reason,
            previous_state,
            current_state,
            attempted_at,
            command_executed_at
        )
        VALUES (
            %s, %s, %s, %s, %s,
            CURRENT_TIMESTAMP,
            CASE
                WHEN %s = 'EXECUTED' THEN CURRENT_TIMESTAMP
                ELSE NULL
            END
        )
        RETURNING id;
    """

    with get_connection() as connection:
        result = connection.execute(
            query,
            (
                failure_id,
                outcome,
                reason,
                previous_state,
                current_state,
                outcome
            )
        ).fetchone()

    return result["id"]


def update_recovery(recovery_id, outcome, current_state):
    """
    Record the final verification outcome of an executed recovery.
    """
    query = """
        UPDATE public.recoveries
        SET
            outcome = %s,
            current_state = %s,
            verified_at = CURRENT_TIMESTAMP
        WHERE id = %s
          AND outcome = 'EXECUTED'
        RETURNING id;
    """

    with get_connection() as connection:
        return connection.execute(
            query,
            (outcome, current_state, recovery_id)
        ).fetchone() is not None
