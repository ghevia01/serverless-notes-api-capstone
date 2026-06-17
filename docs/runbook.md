# Runbook: Capstone Snippets

## Scenario 1: Latency spike on POST /snippets

### Symptoms
- CloudWatch dashboard shows p95 latency > 1s on POST
- Users report slow uploads

### Investigation steps
1. Check the **X-Ray service map** for the bottleneck segment:
   - Is DynamoDB `PutItem` slow? Check `ThrottledRequests` metric.
   - Is S3 `PutObject` slow? Check object size and region.
   - Is SNS `Publish` adding latency? Check SNS delivery metrics.
2. Check **Lambda duration** metric — is it a cold start issue?
   - Look at `Init Duration` in CloudWatch Logs Insights:
     ```
     filter @type = "REPORT"
     | stats avg(@initDuration), max(@initDuration) by bin(5m)
     ```
3. Check **DynamoDB ConsumedWriteCapacityUnits** — is it throttling?

### Remediation
- If DynamoDB throttling: table is PAY_PER_REQUEST, so check for hot partition (unlikely with user-prefixed PK).
- If cold starts: increase Provisioned Concurrency on the `live` alias.
- If S3 latency: check if object size is abnormally large; consider adding a request body size limit.

---

## Scenario 2: 5xx error storm

### Symptoms
- CloudWatch alarm `capstone-snippets-api-errors` fires
- Dashboard shows spike in 5xx responses
- If during a deployment: canary should auto-rollback

### Investigation steps
1. Check if a **deployment is in progress**:
   ```bash
   aws codedeploy list-deployments \
     --application-name ServerlessDeploymentApplication \
     --deployment-group-name <function-DeploymentGroup> \
     --include-only-statuses "InProgress"
   ```
2. Check **CloudWatch Logs** for ERROR entries:
   ```
   SOURCE '/aws/lambda/capstone-snippets-api-dev'
   | filter @message like /ERROR/
   | sort @timestamp desc
   | limit 50
   ```
3. Check **X-Ray traces** filtered by fault = true.

### Manual rollback (if auto-rollback did not trigger)
```bash
# Find the last stable version
aws lambda list-versions-by-function \
  --function-name capstone-snippets-api-dev

# Point alias back to previous version
aws lambda update-alias \
  --function-name capstone-snippets-api-dev \
  --name live \
  --function-version <PREVIOUS_VERSION>
```

### Post-incident
- Verify the rollback resolved the 5xx spike
- Investigate the root cause in the failed deployment's code
- Fix and redeploy

---

## Scenario 3: Cost spiked yesterday

### Investigation steps
1. **Cost Explorer** — filter by service, group by usage type:
   ```bash
   aws ce get-cost-and-usage \
     --time-period Start=2025-01-01,End=2025-01-02 \
     --granularity DAILY \
     --metrics "UnblendedCost" \
     --group-by Type=DIMENSION,Key=SERVICE
   ```
2. Check **Lambda invocation count** — was there an unexpected traffic spike?
3. Check **DynamoDB consumed capacity** — was there excessive read/write?
4. Check **S3 request metrics** — unusual GET/PUT volume?
5. Check **KMS API calls** — each S3 encrypt/decrypt hits KMS.

### Common causes
- **Runaway retry loop**: A client retrying failed requests exponentially.
- **DynamoDB scan instead of query**: Verify no Scans in the code (we use Query exclusively).
- **Large S3 objects**: Check average object size in the bucket.
- **KMS costs**: If high request volume, ensure BucketKeyEnabled is true (reduces KMS calls by ~99%).

### Remediation
- Add API Gateway throttling/usage plans if traffic is unexpected.
- Verify BucketKeyEnabled: true in the template (already configured).
- Set up a Cost Anomaly Detection alert for the account.

---

## Useful commands

```bash
# View recent deployments
aws codedeploy list-deployments --application-name ServerlessDeploymentApplication

# Get stack outputs
aws cloudformation describe-stacks --stack-name capstone-snippets-dev --query 'Stacks[0].Outputs'

# Tail Lambda logs
aws logs tail /aws/lambda/capstone-snippets-api-dev --follow

# Check canary deployment status
aws codedeploy get-deployment --deployment-id <ID>

# View X-Ray traces
aws xray get-trace-summaries \
  --start-time $(date -d '1 hour ago' +%s) \
  --end-time $(date +%s)
```
