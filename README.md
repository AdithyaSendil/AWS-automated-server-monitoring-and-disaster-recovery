# AWS Automated Server Monitoring and Disaster Recovery System

## 1. Project Overview

This project implements an automated server monitoring and disaster recovery backup system using AWS services.

The system continuously monitors an EC2 instance using Amazon CloudWatch. When an alarm notification is received, AWS Lambda automatically creates EBS snapshots of the attached volumes.

The system tracks snapshot progress using DynamoDB and automatically schedules additional checks using Amazon EventBridge Scheduler when snapshots are still processing.

Once snapshot monitoring is complete, the system updates the backup status and sends an email notification through Amazon SNS.

**Recovery Approach:** Hybrid Disaster Recovery — monitoring and backup operations are automated, while actual server restoration requires manual approval and action.

## 2. Project Objectives

- Monitor EC2 server health and resource utilization.
- Detect server-related issues using CloudWatch alarms.
- Automatically create EBS snapshots when an alarm is received.
- Track backup execution using DynamoDB.
- Monitor snapshot completion using AWS Lambda.
- Automatically retry snapshot monitoring using EventBridge Scheduler.
- Send email notifications about backup status.

## 3. Architecture Diagram

![AWS Automated Server Monitoring and Disaster Recovery Architecture](architecture/architecture.png)

## 4. AWS Services Used

| AWS Service | Purpose |
|---|---|
| Amazon EC2 | Hosts the monitored server |
| Amazon CloudWatch | Monitors server metrics and health |
| CloudWatch Agent | Collects memory and disk metrics |
| Amazon SNS | Handles alarm notifications and email alerts |
| AWS Lambda | Automates backup creation and snapshot monitoring |
| Amazon EBS | Provides storage volumes and snapshots |
| Amazon DynamoDB | Tracks incidents and backup status |
| Amazon EventBridge Scheduler | Schedules automatic snapshot status checks |
| AWS IAM | Manages permissions between AWS services |

## 5. Project Workflow

1. CloudWatch monitors the EC2 instance.
2. When a configured alarm enters the ALARM state, CloudWatch sends a notification to SNS.
3. SNS invokes the first Lambda function, `DR-Automated-Backup`.
4. Lambda identifies the incident and discovers attached EBS volumes.
5. EBS snapshots are created automatically.
6. Incident information and snapshot IDs are stored in DynamoDB.
7. The second Lambda function, `DR-Snapshot-Monitor`, checks snapshot completion.
8. If snapshots are still processing, EventBridge Scheduler schedules another check after two minutes.
9. Lambda checks the snapshot status again.
10. DynamoDB is updated with the final backup status.
11. SNS sends an email notification with the snapshot details and backup status.

## 6. Lambda Functions

### Lambda 1: DR-Automated-Backup

Responsibilities:
- Processes monitoring alarm notifications.
- Identifies the affected EC2 instance.
- Discovers attached EBS volumes.
- Creates EBS snapshots.
- Stores incident information in DynamoDB.
- Invokes the snapshot monitoring Lambda.

### Lambda 2: DR-Snapshot-Monitor

Responsibilities:
- Checks EBS snapshot completion status.
- Updates backup progress in DynamoDB.
- Schedules another monitoring attempt when snapshots are pending.
- Sends the final backup status notification through SNS.

## 7. Testing and Validation

The following components and workflows have been tested:

| Test | Result |
|---|---|
| EC2 instance health checks | PASS |
| CloudWatch metrics collection | PASS |
| CloudWatch alarm configuration | PASS |
| SNS notification delivery | PASS |
| Lambda 1 dry-run validation | PASS |
| Automated EBS snapshot creation | PASS |
| DynamoDB incident tracking | PASS |
| Lambda 2 snapshot monitoring | PASS |
| EventBridge Scheduler invocation | PASS |
| Automatic snapshot monitoring retry | PASS |
| Final email notification | PASS |
| Downstream end-to-end integration workflow | PASS |

**Testing Note:** The end-to-end integration test used a manually published CloudWatch-style alarm message to the SNS topic. An actual CloudWatch metric threshold breach triggering the complete workflow has not yet been independently verified.

## 8. Disaster Recovery Approach

This project follows a hybrid disaster recovery approach.

**Automated Operations:**
- Server monitoring.
- Alarm notification processing.
- EBS snapshot creation.
- Snapshot completion monitoring.
- Automatic monitoring retries.
- Backup status tracking and notifications.

**Manual Operations:**
- Reviewing the incident.
- Approving recovery.
- Restoring the server using available backups.

The project focuses on automated monitoring and backup preparation rather than fully automated server restoration.

## 9. Project Folder Structure

## Repository Structure

```text
AWS-automated-server-monitoring-and-disaster-recovery/
├── README.md
├── architecture/
│   └── architecture.png
├── lambda/
│   ├── automated-backup/
│   │   └── lambda_function.py
│   └── snapshot-monitor/
│       └── lambda_function.py
├── iam/
│   ├── DR-Automated-Backup-role/
│   ├── DR-Snapshot-Monitor-role/
│   ├── EventBridge-Invoke-Snapshot-Monitor/
│   └── ec2-monitoring-role/
└── screenshots/
    ├── cloudwatch/
    ├── ec2/
    ├── eventbridge/
    ├── lambda/
    ├── snapshots/
    ├── sns/
    └── dynamodb/
```

## 10. Security Considerations

- Use IAM roles to provide permissions to AWS services.
- Follow the principle of least privilege.
- Never upload AWS access keys or secret keys to GitHub.
- Avoid exposing sensitive account information in screenshots.

## 11. Future Improvements

- Implement automated EC2 recovery.
- Create infrastructure using Terraform.
- Add automated recovery validation.
- Improve monitoring and alerting.
- Implement backup retention policies.

## 12. Conclusion

This project demonstrates how multiple AWS services can work together to build an automated server monitoring and backup workflow.

It provides practical experience with AWS compute, monitoring, storage, serverless computing, database management, event scheduling, notifications and IAM.
