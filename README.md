# SysGuard

## Lightweight Centralized Infrastructure Monitoring and Remote Management Platform

SysGuard is an integrated infrastructure monitoring and remote management platform for Linux servers. It combines availability monitoring, infrastructure metrics, failure recording, remote access, and controlled recovery of explicitly authorised servers.

Its operational workflow is:

**Monitor -- Detect -- Remotely Access -- Diagnose -- Recover -- Verify -- Record/Alert**

## 1. Core capabilities

- Monitor Linux server availability using HTTP and ICMP checks.
- Collect infrastructure metrics, including CPU, memory, disk, network, and uptime, through Prometheus and Node Exporter.
- Monitor website availability and response time using Blackbox Exporter.
- Record failure incidents and recovery outcomes in PostgreSQL.
- Support remote diagnosis through SSH and secure remote network access.
- Execute a restricted recovery command only on an explicitly authorised server.
- Verify service availability after a recovery attempt.
- Visualise monitoring information through Grafana.
- Provide Loki configuration for centralised log storage.

Recovery is deliberately restricted. A server must be enabled for recovery in the database and match the explicitly configured recovery target. SSH access also requires a valid key and strict host-key checking.

## 2. Architecture

The implementation uses the following components:

| Component | Responsibility |
|---|---|
| Python monitoring application | Availability checks, failure detection, recovery workflow and verification |
| PostgreSQL | Device configuration, failure incidents and recovery records |
| Prometheus | Infrastructure metrics collection |
| Node Exporter | Linux host metrics |
| Blackbox Exporter | HTTP availability and response-time probing |
| Grafana | Monitoring dashboards and visualisation |
| Loki | Centralised log storage |
| OpenSSH | Controlled remote access and recovery |
| systemd | Monitoring application process management |

The Python monitoring application and Prometheus monitoring stack perform separate but complementary functions. The Python application manages its incident and recovery workflow, while Prometheus collects infrastructure metrics for visualisation.

## 3. Repository structure

```text
SysGuard/
├── application/
│   ├── database.py
│   ├── monitor.py
│   └── requirements.txt
├── configuration/
│   ├── blackbox/
│   │   └── blackbox.yml
│   ├── grafana/
│   │   └── sysguard-dashboard.json
│   ├── loki/
│   │   ├── compose.yaml
│   │   └── loki-config.yaml
│   ├── prometheus/
│   │   └── prometheus.yml
│   └── systemd/
│       ├── sysguard.env.example
│       └── sysguard.service
├── database/
│   └── sysguard_schema.sql
├── .gitignore
└── README.md
```

The repository contains the PostgreSQL schema, not a populated operational database backup. Private keys, database credentials, runtime data, and academic submission documents are not included.

## 4. Laboratory environment

The implementation was developed and tested using an Ubuntu host and Debian virtual machines connected through a VirtualBox host-only network.

| System | Example address | Role |
|---|---|---|
| Ubuntu host | 192.168.56.1 | Monitoring host |
| Debian Server 1 | 192.168.56.10 | Monitored server with recovery enabled |
| Debian Server 2 | 192.168.56.11 | Monitored server with recovery disabled |

These addresses describe the development laboratory. They are not universal deployment addresses.

## 5. Software requirements

- Linux operating system
- Python 3.12
- PostgreSQL
- `psycopg` 3.1.17
- Prometheus
- Node Exporter
- Blackbox Exporter
- Grafana
- Loki
- OpenSSH client
- `iputils-ping`
- Docker Engine and Docker Compose plugin for the supplied Loki Compose deployment

Component versions and configuration should be checked against the deployment environment before installation.

## 6. Application setup

Install the operating-system dependencies:

```bash
sudo apt update
sudo apt install python3 python3-venv postgresql openssh-client iputils-ping
```

Create and activate a Python virtual environment from the application directory:

```bash
cd application

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

The monitoring application expects PostgreSQL to be accessible at `127.0.0.1:5432`. Its database name is `sysguard`, and its application role is `sysguard_app`.

## 7. Database setup

The file `database/sysguard_schema.sql` contains the PostgreSQL schema definitions, constraints, indexes, sequences, and relationships. It does not contain the original laboratory's operational records.

The schema defines:

- **devices** — monitored device configuration and monitoring/recovery permissions.
- **failures** — detected failure incidents and their resolution status.
- **recoveries** — recovery attempts, outcomes, and verification timestamps.
- **events_archive** — a historical event archive table structure.

Create the database and application role:

```sql
CREATE ROLE sysguard_app LOGIN;
CREATE DATABASE sysguard;
```

Restore the schema:

```bash
sudo -u postgres psql \
  -v ON_ERROR_STOP=1 \
  -d sysguard \
  -f database/sysguard_schema.sql
```

Grant the application role the required access:

```bash
sudo -u postgres psql -d sysguard <<'SQL'
GRANT CONNECT ON DATABASE sysguard TO sysguard_app;
GRANT USAGE ON SCHEMA public TO sysguard_app;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON ALL TABLES IN SCHEMA public TO sysguard_app;
GRANT USAGE, SELECT
    ON ALL SEQUENCES IN SCHEMA public TO sysguard_app;
SQL
```

Configure PostgreSQL password authentication using a protected `.pgpass` file for the account running the application. Its permissions must be restricted:

```bash
chmod 600 ~/.pgpass
```

The application does not store database passwords in its Python source.

## 8. Monitoring configuration

Review the supplied configuration files before deploying:

- `configuration/prometheus/prometheus.yml` — Prometheus scrape jobs and monitoring targets.
- `configuration/blackbox/blackbox.yml` — HTTP, TCP, ICMP, and other probe modules.
- `configuration/grafana/sysguard-dashboard.json` — Grafana dashboard export.
- `configuration/loki/loki-config.yaml` — Loki storage and retention configuration.
- `configuration/loki/compose.yaml` — Loki container deployment.

The supplied Prometheus and Loki configurations include laboratory-specific addresses. Update target addresses, ports, paths, and network bindings to match the deployment environment.

Import the Grafana dashboard through the Grafana interface. Configure its Prometheus and Loki data sources and map the dashboard's data-source references to the corresponding instances in the receiving Grafana installation.

The Loki configuration provides log storage. A compatible log collection agent and its deployment configuration are also required to deliver logs into Loki.

The Prometheus configuration references an Alertmanager endpoint. Alert rules and Alertmanager deployment must be configured separately where alert delivery is required.

## 9. Controlled remote recovery

Remote recovery is optional and must be configured deliberately.

The application requires:

1. An SSH client and network connectivity to the approved server.
2. An SSH private key accessible to the service account.
3. A trusted server host key in the service account's `known_hosts` file.
4. A restricted sudoers rule allowing the designated recovery command without an interactive password.
5. The server's `recovery_enabled` database setting to be enabled.
6. Exact agreement between the database device identity and the configured recovery target.

Recovery settings are supplied through environment variables:

| Variable | Purpose |
|---|---|
| `SYSGUARD_SSH_KEY` | Private key file path |
| `SYSGUARD_SSH_USER` | Approved SSH username |
| `SYSGUARD_SSH_HOST` | Approved SSH target |
| `SYSGUARD_RECOVERY_DEVICE_NAME` | Approved database device name |
| `SYSGUARD_RECOVERY_DEVICE_IP` | Approved device address |
| `SYSGUARD_RECOVERY_DEVICE_PORT` | Approved HTTP port |

An example configuration is provided in `configuration/systemd/sysguard.env.example`.

Copy it to the deployment host's protected configuration directory, replace the placeholders, and restrict access to the file. Do not commit real environment files or private keys.

The recovery command is intentionally fixed:

```bash
sudo -n /usr/local/sbin/sysguard-recover-nginx
```

The recovery script and its sudoers policy must be installed and reviewed separately on the authorised target. Do not enable recovery on servers that have not been explicitly approved and tested.

## 10. systemd service

A deployment-oriented service template is supplied at:

```text
configuration/systemd/sysguard.service
```

It assumes the application is installed under `/opt/sysguard`, uses a dedicated `sysguard` service account, and has a virtual environment at `/opt/sysguard/.venv`.

Before installation:

- Create the service account.
- Install the application files in the expected directory.
- Configure PostgreSQL authentication for that account.
- Install the protected environment file at `/etc/sysguard/sysguard.env`.
- Ensure the service account can read its SSH key and trusted host configuration.
- Review file ownership and permissions.

After adapting and installing the unit:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now sysguard.service
sudo systemctl status sysguard.service
```

These commands assume the deployment prerequisites have already been completed.

## 11. Verification

A deployment should be tested in stages:

1. Confirm PostgreSQL is running and the application can connect.
2. Confirm the device configuration is loaded correctly.
3. Confirm HTTP and ICMP monitoring works for the intended targets.
4. Confirm Prometheus is scraping the configured exporters.
5. Confirm the Grafana dashboard can query the configured data sources.
6. Confirm failure incidents are recorded in PostgreSQL.
7. Confirm recovery-disabled devices are not remotely recovered.
8. Test the authorised recovery path on a controlled server.
9. Confirm the recovery outcome and post-recovery verification are recorded.

Recovery should only be tested on systems where the operator has explicit permission.

## 12. Security and deployment considerations

- Do not commit private SSH keys, passwords, `.pgpass`, or real environment files.
- Keep SSH host-key verification enabled.
- Use a dedicated service account with limited permissions.
- Restrict remote recovery through a narrowly scoped sudoers rule.
- Review all monitoring targets and network bindings before deployment.
- Do not expose monitoring interfaces or Loki endpoints publicly without appropriate access controls.
- Use the schema-only SQL file as a starting point; it is not a replacement for a production backup and restore strategy.

## 13. Project scope

SysGuard focuses on centralised Linux infrastructure monitoring, incident recording, remote diagnosis, and controlled recovery.

It is not designed as a high-availability redesign, a SIEM platform, or an autonomous AI operations system. Recovery is limited to explicitly authorised targets and supported commands.

---

**Project:** Lightweight Centralized Infrastructure Monitoring and Remote Management Platform
**Implementation:** Python, PostgreSQL, Prometheus, Grafana, Blackbox Exporter, Loki, SSH and systemd
