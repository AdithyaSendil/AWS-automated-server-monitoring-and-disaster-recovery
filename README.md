AWS Services Used

This project uses the following AWS services:

1. **Amazon EC2:** Hosts the server monitored by the system.
2. **Amazon CloudWatch:** Monitors CPU utilization, memory utilization, disk utilization and EC2 health.
3. **CloudWatch Agent:** Collects operating-system-level metrics such as memory and disk utilization.
4. **Amazon SNS:** Handles monitoring alerts and backup status email notifications.
5. **AWS Lambda:** Executes automated backup creation and snapshot monitoring.
6. **Amazon EBS:** Provides storage volumes and snapshots for backup.
7. **Amazon DynamoDB:** Maintains incident records and snapshot execution status.
8. **Amazon EventBridge Scheduler:** Automatically schedules snapshot status checks when snapshots are still processing.
9. **AWS IAM:** Manages permissions and secure communication between AWS services.

### SNS Topics

- `DR-Monitoring-Alerts`: Receives monitoring alarm notifications.
- `DR-Backup-Notifications`: Sends final backup status notifications.
