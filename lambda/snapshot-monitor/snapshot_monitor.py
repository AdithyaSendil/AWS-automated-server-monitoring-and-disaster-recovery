import boto3
import json
import hashlib
from datetime import datetime, timezone, timedelta
from botocore.exceptions import ClientError

# ==========================================
# CONFIGURATION
# ==========================================

REGION = "ap-south-1"

TABLE_NAME = "DR-Backup-Execution-Tracker"

SNS_TOPIC_ARN = (
    "arn:aws:sns:ap-south-1:919437050084:"
    "DR-Backup-Notifications"
)

SCHEDULER_ROLE_ARN = (
    "arn:aws:iam::919437050084:role/EventBridge-Invoke-Snapshot-Monitor"
)

LAMBDA_ARN = (
    "arn:aws:lambda:ap-south-1:"
    "919437050084:function:DR-Snapshot-Monitor"
)

MAX_RETRIES = 10
RETRY_DELAY_MINUTES = 2

FINAL_STATUSES = [
    "COMPLETED",
    "FAILED",
    "PARTIAL_FAILURE"
]

# ==========================================
# AWS CONNECTIONS
# ==========================================

ec2 = boto3.client("ec2", region_name=REGION)

dynamodb = boto3.resource(
    "dynamodb",
    region_name=REGION
)

sns = boto3.client(
    "sns",
    region_name=REGION
)

scheduler = boto3.client(
    "scheduler",
    region_name=REGION
)

table = dynamodb.Table(TABLE_NAME)


# ==========================================
# SNS NOTIFICATION
# ==========================================

def send_notification(subject, message):

    response = sns.publish(
        TopicArn=SNS_TOPIC_ARN,
        Subject=subject,
        Message=message
    )

    print("SNS Message ID:", response["MessageId"])

    return response


# ==========================================
# GET SNAPSHOT STATUSES
# ==========================================

def get_snapshot_statuses(snapshot_ids):

    response = ec2.describe_snapshots(
        SnapshotIds=snapshot_ids
    )

    snapshots = response["Snapshots"]

    if len(snapshots) != len(snapshot_ids):
        raise ValueError(
            "Snapshot information incomplete"
        )

    status_map = {
        snapshot["SnapshotId"]: snapshot["State"]
        for snapshot in snapshots
    }

    statuses = [
        status_map[snapshot_id]
        for snapshot_id in snapshot_ids
    ]

    print("Snapshot statuses:", statuses)

    return statuses


# ==========================================
# SAFE SNAPSHOT TEST
# ==========================================

def run_snapshot_test(event):

    snapshot_ids = event.get("snapshot_ids", [])

    if not snapshot_ids:
        raise ValueError("snapshot_ids are required")

    # Get actual snapshot statuses
    statuses = get_snapshot_statuses(snapshot_ids)

    return {
        "statusCode": 200,
        "test_mode": "READ_ONLY",
        "snapshot_ids": snapshot_ids,
        "snapshot_statuses": statuses,
        "dynamodb_modified": False,
        "scheduler_created": False,
        "sns_notification_sent": False
    }


# ==========================================
# SCHEDULE NEXT MONITORING ATTEMPT
# ==========================================

def schedule_retry(
    incident_id,
    instance_id,
    snapshot_ids,
    failed_volumes,
    retry_count
):

    schedule_time = (
        datetime.now(timezone.utc)
        + timedelta(minutes=RETRY_DELAY_MINUTES)
    )

    incident_hash = hashlib.sha256(
        incident_id.encode("utf-8")
    ).hexdigest()[:16]

    schedule_name = (
        f"snapshot-monitor-{incident_hash}-{retry_count}"
    )

    schedule_time_string = schedule_time.strftime(
        "%Y-%m-%dT%H:%M:%S"
    )

    payload = {
        "incident_id": incident_id,
        "instance_id": instance_id,
        "snapshot_ids": snapshot_ids,
        "failed_volumes": failed_volumes,
        "retry_count": retry_count
    }

    try:

        scheduler.create_schedule(

            Name=schedule_name,

            ScheduleExpression=(
                f"at({schedule_time_string})"
            ),

            FlexibleTimeWindow={
                "Mode": "OFF"
            },

            Target={
                "Arn": LAMBDA_ARN,
                "RoleArn": SCHEDULER_ROLE_ARN,
                "Input": json.dumps(payload),

                "RetryPolicy": {
                    "MaximumEventAgeInSeconds": 3600,
                    "MaximumRetryAttempts": 2
                }
            },

            ActionAfterCompletion="DELETE"
        )

    except ClientError as error:

        if error.response["Error"]["Code"] == "ConflictException":
            print("Schedule already exists:", schedule_name)
        else:
            raise

    print("Next monitoring attempt scheduled:", schedule_name)

    return schedule_name


# ==========================================
# MAIN LAMBDA HANDLER
# ==========================================

def lambda_handler(event, context):

    print("Received event:", json.dumps(event))

    # ======================================
    # TEST 1: SNS PERMISSION TEST
    # ======================================

    if event.get("test_notification") is True:

        response = send_notification(
            "SNS Permission Test",
            "SUCCESS: DR-Snapshot-Monitor can publish to SNS."
        )

        return {
            "statusCode": 200,
            "message": "SNS notification successful",
            "sns_message_id": response["MessageId"]
        }

    # ======================================
    # TEST 2: READ-ONLY SNAPSHOT TEST
    # ======================================

    if event.get("test_mode") == "snapshot_read_only":

        return run_snapshot_test(event)

    # ======================================
    # NORMAL SNAPSHOT MONITORING
    # ======================================

    print("Starting snapshot completion monitoring")

    incident_id = event.get("incident_id")

    instance_id = event.get("instance_id")

    snapshot_ids = event.get("snapshot_ids", [])

    failed_volumes = event.get("failed_volumes", [])

    retry_count = int(event.get("retry_count", 0))

    if not incident_id or not snapshot_ids:
        raise ValueError(
            "incident_id and snapshot_ids are required"
        )

    print("Incident ID:", incident_id)
    print("Snapshot IDs:", snapshot_ids)
    print("Retry Count:", retry_count)

    # ======================================
    # STEP 1: GET DYNAMODB INCIDENT
    # ======================================

    response = table.get_item(
        Key={"incident_id": incident_id}
    )

    record = response.get("Item")

    if not record:
        raise ValueError("Incident record not found")

    current_status = record.get("backup_status")

    # ======================================
    # STEP 2: CHECK FINAL STATUS
    # ======================================

    if current_status in FINAL_STATUSES:

        print("Incident already finalized:", current_status)

        return {
            "statusCode": 200,
            "message": "Incident already finalized",
            "backup_status": current_status
        }

    # ======================================
    # STEP 3: CHECK SNAPSHOTS
    # ======================================

    statuses = get_snapshot_statuses(snapshot_ids)

    # ======================================
    # CONTROLLED SCHEDULER RETRY TEST
    # ======================================

    if event.get("test_mode") == "simulate_pending_once":
        if not incident_id.startswith("SCHEDULER-RETRY-TEST"):
            raise ValueError(
                "Test mode is restricted to scheduler test incidents"
            )

        print("TEST MODE: Simulating pending snapshot status")
        statuses = ["pending"] * len(snapshot_ids)
        print("Simulated snapshot statuses:", statuses)

    # ======================================
    # STEP 4: CHECK WHETHER ALL ARE FINISHED
    # ======================================

    all_terminal = all(
        status in ["completed", "error"]
        for status in statuses
    )

    if not all_terminal:

        print("Snapshots are still processing")

        # ==================================
        # MAXIMUM RETRIES REACHED
        # ==================================

        if retry_count >= MAX_RETRIES:

            if any(status == "completed" for status in statuses):
                final_status = "PARTIAL_FAILURE"
            else:
                final_status = "FAILED"

            table.update_item(
                Key={"incident_id": incident_id},

                UpdateExpression=(
                    "SET backup_status = :status, "
                    "retry_count = :retry, "
                    "updated_at = :updated"
                ),

                ExpressionAttributeValues={
                    ":status": final_status,
                    ":retry": retry_count,
                    ":updated": datetime.now(
                        timezone.utc
                    ).isoformat()
                }
            )

            send_notification(
                "Disaster Recovery Monitoring Finished",

                (
                    f"Incident ID: {incident_id}\n"
                    f"Snapshots: {snapshot_ids}\n"
                    f"Statuses: {statuses}\n"
                    f"Final Status: {final_status}\n"
                    "Maximum monitoring attempts reached."
                )
            )

            return {
                "statusCode": 200,
                "backup_status": final_status,
                "message": "Maximum retries reached"
            }

        # ==================================
        # SCHEDULE NEXT CHECK
        # ==================================

        next_retry = retry_count + 1

        schedule_name = schedule_retry(
            incident_id,
            instance_id,
            snapshot_ids,
            failed_volumes,
            next_retry
        )

        table.update_item(
            Key={"incident_id": incident_id},

            UpdateExpression=(
                "SET retry_count = :retry, "
                "updated_at = :updated"
            ),

            ExpressionAttributeValues={
                ":retry": next_retry,
                ":updated": datetime.now(
                    timezone.utc
                ).isoformat()
            }
        )

        return {
            "statusCode": 200,
            "message": "Next monitoring attempt scheduled",
            "retry_count": next_retry,
            "schedule_name": schedule_name,
            "snapshot_statuses": statuses
        }

    # ======================================
    # STEP 5: DETERMINE FINAL STATUS
    # ======================================

    if all(status == "completed" for status in statuses):

        if failed_volumes:
            final_status = "PARTIAL_FAILURE"
        else:
            final_status = "COMPLETED"

    elif any(status == "completed" for status in statuses):

        final_status = "PARTIAL_FAILURE"

    else:

        final_status = "FAILED"

    # ======================================
    # STEP 6: UPDATE DYNAMODB
    # ======================================

    table.update_item(
        Key={"incident_id": incident_id},

        UpdateExpression=(
            "SET backup_status = :status, "
            "retry_count = :retry, "
            "updated_at = :updated"
        ),

        ExpressionAttributeValues={
            ":status": final_status,
            ":retry": retry_count,
            ":updated": datetime.now(
                timezone.utc
            ).isoformat()
        }
    )

    print("Updated DynamoDB:", final_status)

    # ======================================
    # STEP 7: SEND FINAL NOTIFICATION
    # ======================================

    message = (
        "Snapshot Monitoring Report\n\n"
        f"Incident ID: {incident_id}\n"
        f"Instance ID: {instance_id}\n"
        f"Snapshot IDs: {snapshot_ids}\n"
        f"Snapshot Statuses: {statuses}\n"
        f"Failed Volumes: {failed_volumes}\n"
        f"Final Backup Status: {final_status}\n"
        f"Monitoring Attempts: {retry_count}\n"
    )

    send_notification(
        f"Disaster Recovery Backup: {final_status}",
        message
    )

    print("Final notification sent")

    return {
        "statusCode": 200,
        "message": "Snapshot monitoring completed",
        "incident_id": incident_id,
        "snapshot_statuses": statuses,
        "backup_status": final_status
    }
