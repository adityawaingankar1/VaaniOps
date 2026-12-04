# VaaniOps hosted judging demo
This isolated build is based on the working local Phase 4.2 frontend/audio/order guard and Phase 3 sandbox workflow. It contains no existing database, Zoho adapter, customer data, or credentials. It does not deploy or modify the existing Agent Runtime resource. The hosted demo executes fictional delivery transactions, not Zoho writes. The original local app continues to demonstrate the verified Zoho integration separately.

## Deploy (Windows PowerShell)
Review deploy.ps1. It creates a dedicated runtime service account with Vertex AI User, two new random demo passwords in Secret Manager, and a Cloud Run service with application-level authentication. It uses the working model `gemini-3.8-live` in asia-south1. Requires project IAM/Cloud Build/source-deploy permissions; use existing active gcloud credentials. Do not use a production project. Deployment and model calls can incur charges. If a command fails, stop and inspect the error; do not create broad IAM roles or repeat blindly.
Run from the extracted directory: `powershell -NoProfile -File .\deploy.ps1` (if your local policy blocks scripts, review and use `powershell -NoProfile -ExecutionPolicy Bypass -File .\deploy.ps1` for this process only).
Get the URL: `gcloud run services describe vaaniops-judge-demo --project=YOUR_PROJECT_ID --region=asia-south1 --format="value(status.url)"`
Retrieve the reviewer password privately: `gcloud secrets versions access latest --secret=vaaniops-judge-password --project=YOUR_PROJECT_ID`.
Retrieve the separate supervisor password privately: `gcloud secrets versions access latest --secret=vaaniops-judge-supervisor-password --project=YOUR_PROJECT_ID`.
Share only those two DEMO passwords through the submission's private access instructions. Do not publish them or share any Zoho credentials.

## Smoke test from a browser not signed in to Google Cloud
1. Open the HTTPS URL in an InPrivate browser. Verify that the password gate appears. Enter the demo password; allow microphone access.
2. Verify D-5001 status and enter verified order ID D-5001. Start session, request the order by digits, confirm identity and report all 10 delivered, 0 damaged/missing. Confirm read-back. Verify COMMITTED and receipt using status lookup.
3. On D-5002, report 8 delivered, 2 damaged, 0 missing, confirm. Verify PENDING_APPROVAL. Open Supervisor, log in as `supervisor` with its separate demo password, approve, then check committed status. Never reuse a committed order; fresh D-5003 through D-5036 each have 10 cartons.
4. Download evidence JSON. Repeat from a separate device/network before submitting.

## Limits and cleanup
One active voice session per instance; max 3 minutes per session; one Cloud Run instance configured. Shared demo passwords, not enterprise identity. SQLite is ephemeral and resets on instance restart; all data fictional. No external Zoho writes, no production-grade authorization or durability. Gemini Enterprise preview is separate and blocked by organization setup. This package is syntax-checked and sandbox HTTP/auth tested, but real Cloud Run build, model streaming and browser audio require your live verification. If deployment fails, inspect Cloud Build and Cloud Run logs. Do not submit an untested URL. Keep the service available during judging; delete the service and remove demo secrets/IAM bindings after review if no longer needed. Cloud costs are possible even with max instances set to one; configure billing alerts and keep the credentials private.

## Live Prototype

https://vaaniops-judge-demo-jtpm5dcqrq-el.a.run.app

Demo credentials are provided privately to authorized reviewers.

## About VaaniOps

VaaniOps is a multilingual voice-driven agentic workflow
automation platform designed for Indian MSME logistics.

## Key Features

- Native multilingual voice interaction using Gemini Live
- Hindi, Marathi, Tamil and English support
- Google ADK agent orchestration
- Delivery quantity validation
- Spoken confirmation and order identity protection
- Human-in-the-loop supervisor approvals
- Transaction ledger and audit trail
- Performance measurement and evidence export
- Google Cloud Run deployment

## Technology Stack

- Gemini 3.8 Live
- Google Agent Development Kit (ADK)
- Python
- FastAPI
- HTML, CSS and JavaScript
- SQLite
- Docker
- Google Cloud Run
- Google Cloud Secret Manager

## Implementation Scope

This repository contains the hosted judging prototype.
A separate local integration demonstrates live Zoho Inventory
shipment updates. A separately deployed Agent Runtime agent
has also passed remote read-only validation tests.

The hosted prototype uses fictional shipment records and
temporary storage for safe evaluation.

Gemini Enterprise browser access remains blocked by the
Google Cloud organization identity requirement.

## Hackathon

Build with Google Gemini - 2026

Challenge: Voice-Driven Agentic Workflow Automation


