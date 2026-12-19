# SwiftHaul

A learning capstone shipment-booking and tracking application built with Flask and SQLAlchemy.

## Features in this starter version

- Responsive homepage
- Shipment registration with a generated tracking reference
- Shipment lookup by tracking reference
- Health endpoint at `/health`
- SQLite for local development
- PostgreSQL-compatible SQLAlchemy configuration for later AWS RDS deployment

## Run locally (Ubuntu / WSL)

```bash
cd ~/swifthaul
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python app.py
```

Open `http://127.0.0.1:5000`.

## Database configuration

If `DATABASE_URL` is not set, the application uses `instance/swifthaul.db` (SQLite).

For PostgreSQL, set `DATABASE_URL` in `.env` using this format:

```text
DATABASE_URL=postgresql+psycopg://USERNAME:PASSWORD@HOST:5432/DATABASE_NAME?sslmode=require
```

Do not commit `.env`, database credentials, or production secrets to GitHub. For AWS deployment, use a secure secret store and keep RDS in private subnets. The app currently creates tables automatically on startup for this learning stage; use database migrations before a production release.

## Important production work still required

This is a functional learning starter, not a finished production logistics platform. Before public production use, add authentication and role-based access for staff, CSRF protection, rate limiting, stronger input validation, audit logging, database migrations, secure secret management, HTTPS, and controlled shipment-status updates. Do not expose an unauthenticated status-update route.


## Infrastructure as Code (AWS CloudFormation)

SwiftHaul network infrastructure is provisioned using AWS CloudFormation.

The CloudFormation template is located at:

`infrastructure/cloudformation/swifthaul-infrastructure.yaml`

### Resources Provisioned

The template creates the following resources:

- Amazon VPC
- Internet Gateway
- VPC Gateway Attachment
- Public Subnet
- Private Subnet
- Public Route Table
- Private Route Table
- Internet Route
- Public Subnet Route Table Association
- Private Subnet Route Table Association

### AWS Region

`eu-north-1` (Europe/Stockholm)

### Validate the Template

```bash
aws cloudformation validate-template \
  --template-body file://infrastructure/cloudformation/swifthaul-infrastructure.yaml \
  --region eu-north-1
```

### Deploy Infrastructure

```bash
aws cloudformation deploy \
  --template-file infrastructure/cloudformation/swifthaul-infrastructure.yaml \
  --stack-name swifthaulCoudformation \
  --region eu-north-1
```

### Inspect Deployment

```bash
aws cloudformation describe-stack-resources \
  --stack-name swifthaulCoudformation \
  --region eu-north-1 \
  --output table
```

### Destroy Infrastructure

```bash
aws cloudformation delete-stack \
  --stack-name swifthaulCoudformation \
  --region eu-north-1
```

Wait for deletion to finish:

```bash
aws cloudformation wait stack-delete-complete \
  --stack-name swifthaulCoudformation \
  --region eu-north-1
```

**Note:** Deleting this CloudFormation stack removes the resources managed by this stack. It does not delete SwiftHaul's separate production infrastructure.
