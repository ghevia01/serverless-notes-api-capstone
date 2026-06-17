# Capstone Snippets

A serverless Pastebin/code-snippet service built on AWS, demonstrating all four DVA-C02 exam domains: Development, Security, Deployment, and Troubleshooting.

## Architecture

The application exposes a REST-like HTTP API via API Gateway, secured by Cognito JWT authorization. Authenticated users can create, list, retrieve, and delete code snippets. Snippet metadata is stored in a DynamoDB single-table design while the raw body lives in S3 (encrypted with a customer-managed KMS key). An SNS topic fans out "new-snippet" events to a counter Lambda that atomically increments a global counter in DynamoDB.

Deployments use SAM with CodeDeploy canary traffic shifting (10% for 5 minutes) and automatic rollback on CloudWatch error alarms. X-Ray tracing spans the full request path from API Gateway through Lambda to DynamoDB and S3.

## AWS Services Used

| Service | Role |
|---------|------|
| API Gateway (HTTP API) | Routes HTTP requests to Lambda with JWT auth |
| Cognito User Pool | Manages user sign-up/sign-in and issues JWTs |
| Lambda (Python 3.12, ARM64) | Runs the API logic and counter logic |
| DynamoDB | Stores snippet metadata and counters (single-table) |
| S3 | Stores raw snippet bodies, KMS-encrypted |
| KMS | Customer-managed key for S3 encryption |
| SNS | Publishes new-snippet events for fan-out |
| CodeDeploy | Canary deployments with auto-rollback |
| CloudWatch | Dashboard, alarms, and log retention |
| X-Ray | Distributed tracing across all services |
| IAM | Least-privilege roles per Lambda |

## How to Deploy

Prerequisites: AWS CLI, SAM CLI, Python 3.12.

```bash
# 1. Clone and enter the project
git clone <your-repo-url>
cd capstone-snippets

# 2. Build the SAM application
sam build

# 3. Deploy (first time will prompt for guided setup)
sam deploy --guided

# 4. Note the outputs (API URL, User Pool ID, Client ID)
aws cloudformation describe-stacks \
  --stack-name capstone-snippets-dev \
  --query 'Stacks[0].Outputs'

# 5. Create a test user
aws cognito-idp sign-up \
  --client-id <ClientId> \
  --username user@example.com \
  --password YourPass123

# 6. Confirm the user (admin)
aws cognito-idp admin-confirm-sign-up \
  --user-pool-id <UserPoolId> \
  --username user@example.com

# 7. Get a token
aws cognito-idp initiate-auth \
  --client-id <ClientId> \
  --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME=user@example.com,PASSWORD=YourPass123

# 8. Test the API
curl -X POST <ApiEndpoint>/snippets \
  -H "Authorization: Bearer <IdToken>" \
  -H "Content-Type: application/json" \
  -d '{"title":"Hello","language":"python","content":"print(42)"}'
```

## How to Clean Up

```bash
# 1. Empty the S3 bucket
aws s3 rm s3://capstone-snippets-<ACCOUNT_ID>-dev --recursive

# 2. Delete the stack
sam delete --stack-name capstone-snippets-dev

# 3. Delete the pipeline stack (if deployed)
aws cloudformation delete-stack --stack-name capstone-snippets-pipeline
```

## Running Tests Locally

```bash
pip install -r tests/requirements-test.txt
pytest tests/ -v
```

## Design Decisions

- **Single-table DynamoDB**: PK=`USER#<sub>`, SK=`SNIP#<timestamp>#<id>` enables efficient Query for listing with chronological sort without a GSI.
- **Pre-signed URLs**: GET /snippets/{id} returns a 5-minute presigned S3 URL rather than streaming the body through Lambda, reducing Lambda duration and cost.
- **Atomic counter**: The counter Lambda uses DynamoDB `ADD` expression for lock-free increment.
- **ARM64**: Graviton2 processors provide better price-performance for Lambda.
- **Lambda Powertools**: Structured logging, X-Ray tracing, and CloudWatch EMF metrics with minimal boilerplate.
