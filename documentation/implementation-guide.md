# Implementation Guide

## 1. Launch EC2 Instance
- Created an EC2 instance named `DR-Monitoring`.
- Attached two EBS volumes.
- Configured the instance for monitoring.

## 2. Configure CloudWatch
- Enabled EC2 monitoring.
- Installed and configured the CloudWatch Agent.
- Configured CPU, memory, and disk utilization metrics.
- Created CloudWatch alarms for server health monitoring.

## 3. Configure SNS
Created two SNS topics:

- `DR-Monitoring-Alerts`: Receives CloudWatch alarm notifications.
- `DR-Backup-Notifications`: Sends backup status notifications through email.

## 4. Configure Lambda Functions

### Lambda 1: DR-Automated-Backup
- Receives alarm notifications.
- Identifies the affected EC2 instance.
- Discovers attached EBS volumes.
- Creates EBS snapshots.
- Stores incident details in DynamoDB.
- Invokes the snapshot monitoring Lambda.

### Lambda 2: DR-Snapshot-Monitor
- Checks EBS snapshot status.
- Updates backup status in DynamoDB.
- Schedules another check if snapshots are still processing.
- Sends a final notification when monitoring is complete.

## 5. Configure DynamoDB
- Created the `DR-Backup-Execution-Tracker` table.
- Stores incident IDs, snapshot IDs, retry counts, and backup statuses.

## 6. Configure EventBridge Scheduler
- Configured automatic retry checks.
- Schedules another Lambda execution after two minutes when snapshots are still processing.
- Deletes the one-time schedule after completion.

## 7. Disaster Recovery Approach
The project follows a hybrid approach:
- Monitoring and backup operations are automated.
- Snapshot status monitoring and retry operations are automated.
- Actual restoration of the server requires manual approval and action.
