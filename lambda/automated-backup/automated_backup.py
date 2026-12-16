import boto3
import json
from botocore.exceptions import ClientError
from datetime import datetime, timezone

# ==========================================
# CONFIGURATION
# ==========================================

REGION = "ap-south-1"
INSTANCE_ID = "i-063a9650e07424c22"

TABLE_NAME = "DR-Backup-Execution-Tracker"

NOTIFICATION_TOPIC_ARN = (
    "arn:aws:sns:ap-south-1:919437050084:"
    "DR-Backup-Notifications"
)

EXPECTED_ALARM = "DR-EC2-Status-Check-Failed"
MONITOR_LAMBDA = "DR-Snapshot-Monitor"

# ==========================================
# AWS CONNECTIONS
# ==========================================

ec2 = boto3.client("ec2", region_name=REGION)

dynamodb = boto3.resource(
    "dynamodb",
    region_name=REGION
)

sns = boto3.client("sns", region_name=REGION)

lambda_client = boto3.client(
    "lambda",
    region_name=REGION
)

table = dynamodb.Table(TABLE_NAME)


# ==========================================
# HELPER FUNCTIONS
# ==========================================

def send_notification(subject, message):

    response = sns.publish(
        TopicArn=NOTIFICATION_TOPIC_ARN,
        Subject=subject,
        Message=message
    )

    print("SNS Message ID:", response["MessageId"])

    return response


def discover_volumes():

    response = ec2.describe_instances(
        InstanceIds=[INSTANCE_ID]
    )

    instances = [
        instance
        for reservation in response["Reservations"]
        for instance in reservation["Instances"]
    ]

    if not instances:
        raise Exception("EC2 instance not found")

    instance = instances[0]

    volume_ids = [
        mapping["Ebs"]["VolumeId"]
        for mapping in instance.get(
            "BlockDeviceMappings", []
        )
        if mapping.get("Ebs")
    ]

    if not volume_ids:
        raise Exception("No attached EBS volumes found")

    return volume_ids


def invoke_snapshot_monitor(
    incident_id,
    snapshot_ids,
    failed_volumes
):

    payload = {
        "incident_id": incident_id,
        "instance_id": INSTANCE_ID,
        "snapshot_ids": snapshot_ids,
        "failed_volumes": failed_volumes,
        "retry_count": 0
    }

    response = lambda_client.invoke(
        FunctionName=MONITOR_LAMBDA,
        InvocationType="Event",
        Payload=json.dumps(payload)
    )

    if response["StatusCode"] != 202:
        raise Exception("Lambda 2 invocation failed")

    table.update_item(
        Key={"incident_id": incident_id},

        UpdateExpression=(
            "SET monitor_invocation_status = :status, "
            "monitor_invoked_at = :time"
        ),

        ExpressionAttributeValues={
            ":status": "INVOKED",
            ":time": datetime.now(timezone.utc).isoformat()
        }
    )

    print("Snapshot Monitor invoked successfully")

    return True


# ==========================================
# SAFE TEST MODE
# ==========================================

def run_dry_test(event):

    alarm_name = event.get("alarm_name")
    alarm_state = event.get("alarm_state")
    timestamp = event.get("state_timestamp")

    if alarm_name != EXPECTED_ALARM:
        raise ValueError("Unexpected alarm name")

    if alarm_state != "ALARM":
        raise ValueError("Alarm state must be ALARM")

    if not timestamp:
        raise ValueError("Missing state timestamp")

    volumes = discover_volumes()

    incident_id = (
        f"{INSTANCE_ID}#{alarm_name}#{timestamp}"
    )

    print("DRY RUN SUCCESSFUL")
    print("Incident ID:", incident_id)
    print("Discovered volumes:", volumes)

    return {
        "statusCode": 200,
        "test_mode": "DRY_RUN",
        "incident_id": incident_id,
        "discovered_volumes": volumes,
        "snapshots_created": False,
        "dynamodb_modified": False
    }


# ==========================================
# MAIN LAMBDA HANDLER
# ==========================================

def lambda_handler(event, context):

    print("Starting automated disaster recovery workflow")
    print("Received event:", json.dumps(event))

    # ======================================
    # DRY RUN TEST
    # ======================================

    if event.get("test_mode") == "dry_run":
        return run_dry_test(event)

    # ======================================
    # SNS PERMISSION TEST
    # ======================================

    if event.get("test_notification") is True:

        response = send_notification(
            "Lambda 1 SNS Permission Test",
            "SUCCESS: DR-Automated-Backup can publish to SNS."
        )

        return {
            "statusCode": 200,
            "message": "SNS notification successful",
            "sns_message_id": response["MessageId"]
        }

    # ======================================
    # PARSE CLOUDWATCH SNS EVENT
    # ======================================

    records = event.get("Records", [])

    if not records:
        print("No SNS records found")
        return {"status": "IGNORED"}

    sns_message = records[0]["Sns"]["Message"]

    alarm_data = json.loads(sns_message)

    alarm_name = alarm_data.get("AlarmName")
    alarm_state = alarm_data.get("NewStateValue")
    state_timestamp = alarm_data.get("StateChangeTime")

    print("Alarm:", alarm_name)
    print("State:", alarm_state)

    if alarm_name != EXPECTED_ALARM:
        return {"status": "IGNORED"}

    if alarm_state != "ALARM":
        return {"status": "IGNORED"}

    if not state_timestamp:
        raise ValueError("Missing alarm timestamp")

    # ======================================
    # GENERATE INCIDENT ID
    # ======================================

    incident_id = (
        f"{INSTANCE_ID}#{alarm_name}#{state_timestamp}"
    )

    print("Incident ID:", incident_id)

    # ======================================
    # REGISTER INCIDENT
    # ======================================

    try:

        table.put_item(
            Item={
                "incident_id": incident_id,
                "instance_id": INSTANCE_ID,
                "alarm_name": alarm_name,
                "backup_status": "IN_PROGRESS",
                "state_timestamp": state_timestamp,
                "created_at": datetime.now(
                    timezone.utc
                ).isoformat()
            },

            ConditionExpression=(
                "attribute_not_exists(incident_id)"
            )
        )

        print("Incident registered")

    except ClientError as error:

        if error.response["Error"]["Code"] == (
            "ConditionalCheckFailedException"
        ):

            print("Duplicate incident detected")

            return {"status": "DUPLICATE"}

        raise

    snapshot_ids = []
    failed_volumes = []

    try:

        # ==================================
        # DISCOVER EBS VOLUMES
        # ==================================

        volume_ids = discover_volumes()

        print("Discovered volumes:", volume_ids)

        # ==================================
        # CREATE SNAPSHOTS
        # ==================================

        for volume_id in volume_ids:

            try:

                snapshot = ec2.create_snapshot(
                    VolumeId=volume_id,

                    Description=(
                        f"Automated DR backup for {INSTANCE_ID}"
                    ),

                    TagSpecifications=[
                        {
                            "ResourceType": "snapshot",

                            "Tags": [
                                {
                                    "Key": "Project",
                                    "Value": "AWS-Disaster-Recovery"
                                },
                                {
                                    "Key": "IncidentID",
                                    "Value": incident_id
                                },
                                {
                                    "Key": "BackupType",
                                    "Value": "Automated"
                                }
                            ]
                        }
                    ]
                )

                snapshot_ids.append(
                    snapshot["SnapshotId"]
                )

                print(
                    "Snapshot requested:",
                    snapshot["SnapshotId"]
                )

            except Exception as error:

                print(
                    f"Snapshot failed for {volume_id}: {error}"
                )

                failed_volumes.append(volume_id)

        # ==================================
        # DETERMINE INITIAL BACKUP STATUS
        # ==================================

        if not snapshot_ids:

            backup_status = "FAILED"

        else:

            # Lambda 2 determines the final status.
            backup_status = "IN_PROGRESS"

        # ==================================
        # UPDATE DYNAMODB
        # ==================================

        table.update_item(
            Key={"incident_id": incident_id},

            UpdateExpression=(
                "SET backup_status = :status, "
                "snapshot_ids = :snapshots, "
                "failed_volumes = :failed, "
                "updated_at = :updated"
            ),

            ExpressionAttributeValues={
                ":status": backup_status,
                ":snapshots": snapshot_ids,
                ":failed": failed_volumes,
                ":updated": datetime.now(
                    timezone.utc
                ).isoformat()
            }
        )

        print("DynamoDB updated:", backup_status)

        # ==================================
        # INVOKE LAMBDA 2
        # ==================================

        monitor_invoked = False

        if snapshot_ids:

            try:

                monitor_invoked = invoke_snapshot_monitor(
                    incident_id,
                    snapshot_ids,
                    failed_volumes
                )

            except Exception as error:

                print(
                    "Monitor invocation failed:",
                    str(error)
                )

                table.update_item(
                    Key={"incident_id": incident_id},

                    UpdateExpression=(
                        "SET monitor_invocation_status = :status, "
                        "monitor_invocation_error = :error"
                    ),

                    ExpressionAttributeValues={
                        ":status": "INVOCATION_FAILED",
                        ":error": str(error)
                    }
                )

        # ==================================
        # SEND BACKUP NOTIFICATION
        # ==================================

        message = (
            "AWS Automated Disaster Recovery Report\n\n"
            f"Instance ID: {INSTANCE_ID}\n"
            f"Alarm: {alarm_name}\n"
            f"Incident ID: {incident_id}\n"
            f"Backup Status: {backup_status}\n"
            f"Snapshot IDs: {snapshot_ids}\n"
            f"Failed Volumes: {failed_volumes}\n"
            f"Monitor Invoked: {monitor_invoked}\n"
        )

        try:

            send_notification(
                "AWS Disaster Recovery Backup Report",
                message
            )

            print("Backup notification sent")

        except Exception as error:

            print("Notification failed:", str(error))

        return {
            "status": backup_status,
            "incident_id": incident_id,
            "snapshots": snapshot_ids,
            "failed_volumes": failed_volumes,
            "monitor_invoked": monitor_invoked
        }

    except Exception as error:

        print("Backup workflow failed:", str(error))

        table.update_item(
            Key={"incident_id": incident_id},

            UpdateExpression=(
                "SET backup_status = :status, "
                "updated_at = :updated"
            ),

            ExpressionAttributeValues={
                ":status": "FAILED",
                ":updated": datetime.now(
                    timezone.utc
                ).isoformat()
            }
        )

        raise
