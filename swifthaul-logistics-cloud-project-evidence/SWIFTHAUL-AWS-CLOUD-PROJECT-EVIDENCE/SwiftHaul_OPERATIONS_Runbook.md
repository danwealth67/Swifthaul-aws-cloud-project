# SwiftHaul Production Operations Runbook

## 1. Purpose

This runbook describes the routine checks for the SwiftHaul Flask application running on Amazon EC2 in AWS region `eu-north-1`.

The application uses:
- Amazon EC2 for the Flask/Gunicorn application
- Nginx as the local reverse proxy
- Application Load Balancer (ALB) for public HTTP traffic
- Amazon RDS for PostgreSQL data
- Amazon S3 for private rider-document storage
- Amazon ElastiCache for Valkey shipment-cache data
- AWS Systems Manager Session Manager (SSM) for administration

## 2. Connect safely

1. Open the AWS Console and select region `eu-north-1`.
2. Open **EC2 → Instances**.
3. Select the SwiftHaul application instance.
4. Choose **Connect → Session Manager → Connect**.
5. In the SSM shell, switch to the application account:

```bash
sudo su - ec2-user
cd /opt/swifthaul
```

Do not enable SSH or assign a public IP just for routine administration. Use SSM.

## 3. Basic host checks

Run:

```bash
whoami
hostname
pwd
date
uptime
free -h
df -h
```

Check CPU and running processes with:

```bash
top
```

Press `q` to exit `top`.

## 4. Application and proxy checks

Check service state:

```bash
sudo systemctl is-active swifthaul
sudo systemctl is-active nginx
```

Inspect service details:

```bash
sudo systemctl status swifthaul --no-pager
sudo systemctl status nginx --no-pager
```

Check the local application health endpoint:

```bash
curl -i http://127.0.0.1:8000/health
```

Review recent application logs:

```bash
sudo journalctl -u swifthaul -n 80 --no-pager
```

Review Nginx errors if the public site or proxy is failing:

```bash
sudo tail -n 80 /var/log/nginx/error.log
```

## 5. AWS service checks

In the AWS Console, confirm:

- **EC2:** instance is running and status checks pass.
- **Target Groups:** the SwiftHaul target is healthy.
- **Load Balancers:** the ALB is active and listener rules forward to the intended target group.
- **RDS:** PostgreSQL instance is available; do not expose it publicly.
- **S3:** `swifthaul-storage` remains private; verify access through the application role.
- **ElastiCache:** `swifthaul-cache` is available and its security group permits port `6379` only from the SwiftHaul application security group.
- **IAM:** the EC2 instance role has only the permissions required by the application.
- **CloudWatch:** review relevant alarms, metrics, and application logs where configured.

A single-node Valkey deployment is not highly available. Do not describe it as a multi-node or Multi-AZ cache cluster.

## 6. PostgreSQL data verification

Run database checks only when needed. Do not drop tables, recreate the database, or run destructive migrations as part of routine checks.

The production environment file is:

```text
/etc/swifthaul/swifthaul.env
```

Never print this file or paste its contents into chat or tickets; it contains secrets.

To connect with `psql` without displaying the environment variables:

```bash
sudo -u ec2-user bash -c 'set -a; source /etc/swifthaul/swifthaul.env; set +a; DB_URL="${DATABASE_URL/postgresql+psycopg:/postgresql:}"; /usr/bin/psql "$DB_URL"'
```

Useful read-only SQL checks:

```sql
\dt
SELECT COUNT(*) FROM shipment;
SELECT COUNT(*) FROM rider_application;
SELECT COUNT(*) FROM admin_user;
SELECT COUNT(*) FROM shipment_status_history;
```

Exit `psql` with:

```sql
\q
```

## 7. Valkey cache verification

The application cache is intended to accelerate shipment tracking reads. PostgreSQL remains the source of truth.

Expected behavior:
- First request for a shipment not in cache: cache miss, read PostgreSQL, then populate Valkey.
- Subsequent request while the entry is valid: cache hit.
- After an administrator changes shipment status: invalidate that shipment's cache entry so the next request reads the current database value.
- If Valkey is unavailable: the application should fall back to PostgreSQL.

Check application logs for messages such as:

```text
Shipment cache MISS
Shipment cache HIT
```

Do not store credentials or personal documents in cache. Keep cache entries short-lived and limited to data required by the tracking page.

## 8. Safe deployment checks

Before restarting the application after a code change:

```bash
cd /opt/swifthaul
source .venv/bin/activate
python -m py_compile app.py cache.py
```

Only if compilation succeeds, restart and verify:

```bash
sudo systemctl restart swifthaul
sudo systemctl is-active swifthaul
curl -i http://127.0.0.1:8000/health
sudo journalctl -u swifthaul -n 50 --no-pager
```

If compilation fails, do not restart. Correct the code first and compile again.

## 9. Git and secret hygiene

Before committing code:

```bash
git status
git diff --check
git diff
```

Never commit:
- `.env` files
- `/etc/swifthaul/swifthaul.env`
- database passwords or connection strings
- Flask secret keys
- AWS access keys
- private rider documents
- backups containing secrets or production data

Check `.gitignore` before staging. Review staged files before committing:

```bash
git add <specific-files>
git status
git diff --cached
```

## 10. Cost and shutdown awareness

RDS, ElastiCache, NAT Gateways, load balancers, and running EC2 instances can continue generating charges. Check **Billing and Cost Management → Bills/Cost Explorer** after demonstrations.

Do not delete or stop production resources until:
1. Required screenshots and evidence are saved.
2. The architecture and project demonstration are complete.
3. The team has decided what must remain available.

Do not leave paid resources running longer than necessary. Confirm the effect of stopping or deleting each resource before taking action.

## 11. Incident response quick path

If the public website is unavailable:

1. Check EC2 instance status checks.
2. Check target-group health and ALB listener configuration.
3. Connect through SSM.
4. Run `sudo systemctl is-active swifthaul nginx`.
5. Check `/health`.
6. Inspect `journalctl` and Nginx error logs.
7. Check RDS and Valkey availability and security-group paths.
8. Make one change at a time and verify after each change.

Never share secrets, database passwords, session tokens, or private customer/rider documents when asking for help.
