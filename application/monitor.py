import os
import subprocess
import time
import urllib.request
from datetime import datetime

from database import (
    load_devices,
    load_open_failures,
    create_failure,
    resolve_failure,
    create_recovery,
    update_recovery,
)


# SSH recovery configuration.
# Supply deployment-specific values through the system environment.
SSH_KEY = os.getenv("SYSGUARD_SSH_KEY", "")
SSH_USER = os.getenv("SYSGUARD_SSH_USER", "")
SSH_HOST = os.getenv("SYSGUARD_SSH_HOST", "")

# Keep the remote command fixed and restricted through sudoers.
RECOVERY_COMMAND = (
    "sudo -n /usr/local/sbin/sysguard-recover-nginx"
)

# Explicit recovery authorization.
# Recovery remains disabled unless all approved target settings exist.
RECOVERY_DEVICE_NAME = os.getenv(
    "SYSGUARD_RECOVERY_DEVICE_NAME", ""
)
RECOVERY_DEVICE_IP = os.getenv(
    "SYSGUARD_RECOVERY_DEVICE_IP", ""
)
def load_recovery_port():
    """Return a valid TCP port, or 0 when configuration is invalid."""
    try:
        port = int(os.getenv("SYSGUARD_RECOVERY_DEVICE_PORT", "0"))
    except (TypeError, ValueError):
        return 0

    return port if 1 <= port <= 65535 else 0


RECOVERY_DEVICE_PORT = load_recovery_port()

# Monitoring configuration
HTTP_TIMEOUT = 3
RECOVERY_ATTEMPTS = 10
RECOVERY_WAIT = 2
MONITOR_INTERVAL = 5


def timestamp():
    return datetime.now().astimezone().strftime(
        "%Y-%m-%d %H:%M:%S %Z"
    )


def check_http(ip_address, http_port):
    """Check HTTP availability using the configured port."""
    url = f"http://{ip_address}:{http_port}/"

    try:
        with urllib.request.urlopen(
            url,
            timeout=HTTP_TIMEOUT
        ) as response:
            return "UP" if response.status == 200 else "DOWN"

    except Exception:
        return "DOWN"


def check_ping(ip_address):
    """Check whether a device responds to an ICMP echo request."""
    try:
        result = subprocess.run(
            ["ping", "-c", "1", "-W", "1", ip_address],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5
        )

        return "UP" if result.returncode == 0 else "DOWN"

    except (subprocess.TimeoutExpired, OSError):
        return "DOWN"


def recovery_authorized(device):
    """
    Require both database authorization and an exact
    match with the explicitly approved recovery target.
    """
    return (
        bool(SSH_KEY and SSH_USER and SSH_HOST)
        and bool(RECOVERY_DEVICE_NAME and RECOVERY_DEVICE_IP)
        and RECOVERY_DEVICE_PORT > 0
        and SSH_HOST == RECOVERY_DEVICE_IP
        and device["recovery_enabled"] is True
        and device["name"] == RECOVERY_DEVICE_NAME
        and device["ip_address"] == RECOVERY_DEVICE_IP
        and device["http_port"] == RECOVERY_DEVICE_PORT
    )


def recover_server(device):
    """Execute the restricted remote recovery command."""
    if not recovery_authorized(device):
        print("Recovery authorization check failed.")
        return False

    command = [
        "ssh",
        "-i", SSH_KEY,
        "-o", "IdentitiesOnly=yes",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=5",
        "-o", "StrictHostKeyChecking=yes",
        f"{SSH_USER}@{SSH_HOST}",
        RECOVERY_COMMAND
    ]

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=20
        )

        if result.returncode == 0:
            print("Recovery command executed successfully.")
            return True

        print("Recovery command failed.")
        print(result.stderr.strip())
        return False

    except subprocess.TimeoutExpired:
        print("Recovery command timed out.")
        return False

    except OSError as error:
        print("Recovery execution error:", error)
        return False


def verify_recovery(ip_address, http_port):
    """Verify recovery through repeated HTTP checks."""
    for attempt in range(1, RECOVERY_ATTEMPTS + 1):
        print(
            f"Recovery verification "
            f"{attempt}/{RECOVERY_ATTEMPTS}"
        )

        if check_http(ip_address, http_port) == "UP":
            print("HTTP application verified: UP")
            return True

        if attempt < RECOVERY_ATTEMPTS:
            time.sleep(RECOVERY_WAIT)

    print(
        "HTTP application did not recover "
        "within the retry window."
    )
    return False


def ensure_failure(device, previous_state, active_failure_ids):
    """
    Return the active failure ID for a device.

    Reuse the existing open incident when available;
    otherwise create a new incident.
    """
    name = device["name"]

    if name not in active_failure_ids:
        failure_id = create_failure(
            device["id"],
            previous_state,
            "DOWN"
        )

        active_failure_ids[name] = failure_id

        print(
            name,
            "Failure incident created:",
            failure_id
        )

    return active_failure_ids[name]


def resolve_active_failure(name, active_failure_ids):
    """Resolve the active incident associated with a device."""
    failure_id = active_failure_ids.get(name)

    if failure_id is None:
        return

    resolved = resolve_failure(failure_id)

    if resolved:
        print(
            name,
            "Failure incident resolved:",
            failure_id
        )

    active_failure_ids.pop(name, None)


def handle_server_recovery(
    device,
    active_failure_ids,
    previous_state
):
    """Apply recovery policy and record the recovery outcome."""
    name = device["name"]
    ip_address = device["ip_address"]
    http_port = device["http_port"]

    failure_id = active_failure_ids.get(name)

    if failure_id is None:
        raise RuntimeError(
            f"No active failure incident for {name}"
        )

    print(name, "is DOWN. Evaluating recovery policy.")

    if not device["recovery_enabled"]:
        print(name, "recovery is disabled. No command executed.")

        create_recovery(
            failure_id,
            "SKIPPED",
            "DOWN",
            "DISABLED",
            reason="DISABLED"
        )
        return

    if not recovery_authorized(device):
        print(name, "is not an approved recovery target.")

        create_recovery(
            failure_id,
            "SKIPPED",
            "DOWN",
            "NOT_AUTHORIZED",
            reason="NOT_AUTHORIZED"
        )
        return

    if not recover_server(device):
        create_recovery(
            failure_id,
            "FAILED",
            "DOWN",
            "DOWN",
            reason="COMMAND_FAILED"
        )
        return

    recovery_id = create_recovery(
        failure_id,
        "EXECUTED",
        "DOWN",
        "EXECUTED"
    )

    if verify_recovery(ip_address, http_port):
        updated = update_recovery(
            recovery_id,
            "VERIFIED",
            "UP"
        )

        if not updated:
            raise RuntimeError(
                f"Could not update recovery record {recovery_id}"
            )

        resolve_active_failure(
            name,
            active_failure_ids
        )

        previous_state[name] = "UP"

    else:
        updated = update_recovery(
            recovery_id,
            "UNVERIFIED",
            "DOWN"
        )

        if not updated:
            raise RuntimeError(
                f"Could not update recovery record {recovery_id}"
            )


def monitor_server(
    device,
    previous_state,
    active_failure_ids
):
    """Monitor a server through its configured HTTP endpoint."""
    name = device["name"]
    ip_address = device["ip_address"]
    http_port = device["http_port"]

    current_state = check_http(ip_address, http_port)

    # First observation after application startup.
    if name not in previous_state:
        print(timestamp(), name, current_state)

        if current_state == "DOWN":
            ensure_failure(
                device,
                "UNKNOWN",
                active_failure_ids
            )
        else:
            resolve_active_failure(
                name,
                active_failure_ids
            )

        previous_state[name] = current_state

        if current_state == "DOWN":
            handle_server_recovery(
                device,
                active_failure_ids,
                previous_state
            )

        return

    old_state = previous_state[name]

    if current_state == old_state:
        return

    print(
        timestamp(),
        name,
        "STATE CHANGE:",
        old_state,
        "->",
        current_state
    )

    if current_state == "DOWN":
        ensure_failure(
            device,
            old_state,
            active_failure_ids
        )

        previous_state[name] = current_state

        handle_server_recovery(
            device,
            active_failure_ids,
            previous_state
        )

    else:
        resolve_active_failure(
            name,
            active_failure_ids
        )

        previous_state[name] = current_state


def monitor_device(
    device,
    previous_state,
    active_failure_ids
):
    """Select the appropriate monitoring method by device type."""
    name = device["name"]

    if device["device_type"].upper() == "SERVER":
        monitor_server(
            device,
            previous_state,
            active_failure_ids
        )
        return

    current_state = check_ping(device["ip_address"])

    if name not in previous_state:
        print(timestamp(), name, current_state)

        if current_state == "DOWN":
            ensure_failure(
                device,
                "UNKNOWN",
                active_failure_ids
            )
        else:
            resolve_active_failure(
                name,
                active_failure_ids
            )

        previous_state[name] = current_state
        return

    old_state = previous_state[name]

    if current_state == old_state:
        return

    print(
        timestamp(),
        name,
        "STATE CHANGE:",
        old_state,
        "->",
        current_state
    )

    if current_state == "DOWN":
        ensure_failure(
            device,
            old_state,
            active_failure_ids
        )
    else:
        resolve_active_failure(
            name,
            active_failure_ids
        )

    previous_state[name] = current_state


def main():
    previous_state = {}

    # Restore existing open incidents after application startup.
    active_failure_ids = load_open_failures()

    print("SysGuard monitoring started.")
    print("Open incidents restored:", active_failure_ids)

    while True:
        try:
            devices = load_devices()

            for device in devices:
                try:
                    monitor_device(
                        device,
                        previous_state,
                        active_failure_ids
                    )

                except Exception as error:
                    print(
                        timestamp(),
                        device["name"],
                        "Monitoring error:",
                        error
                    )

            time.sleep(MONITOR_INTERVAL)

        except KeyboardInterrupt:
            print("\nSysGuard monitoring stopped.")
            break

        except Exception as error:
            print(
                timestamp(),
                "Main monitoring error:",
                error
            )

            time.sleep(MONITOR_INTERVAL)


if __name__ == "__main__":
    main()
