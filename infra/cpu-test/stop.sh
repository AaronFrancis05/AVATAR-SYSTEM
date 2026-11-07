#!/bin/bash
# Stops the CPU test server. The 20 GB disk stays and still costs a little until it is deleted.
set -euo pipefail
export MSYS_NO_PATHCONV=1
AWS="aws --profile avatar-system --region eu-north-1"
ID=$($AWS ec2 describe-instances --filters Name=tag:Name,Values=avatar-cpu-test Name=instance-state-name,Values=pending,running \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
[ "$ID" = "None" ] && { echo "nothing running"; exit 0; }
$AWS ec2 stop-instances --instance-ids "$ID" --query 'StoppingInstances[0].CurrentState.Name' --output text
