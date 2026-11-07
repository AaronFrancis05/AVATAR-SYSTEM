#!/bin/bash
# Runs the worker and gatebot on the test server and prints the results.
#   infra/cpu-test/run.sh <instance-id> <rounds> <asr-model> [<asr-model> ...]
set -euo pipefail
export MSYS_NO_PATHCONV=1
AWS="aws --profile avatar-system --region eu-north-1"
ID=$1; shift
BUCKET=avatar-cpu-test-760660184030

for _ in $(seq 1 60); do
  [ "$($AWS ssm describe-instance-information --filters "Key=InstanceIds,Values=$ID" --query 'InstanceInformationList[0].PingStatus' --output text)" = "Online" ] && break
  sleep 5
done

COMMAND=$($AWS ssm send-command --instance-ids "$ID" --document-name AWS-RunShellScript --query Command.CommandId --output text \
  --parameters "{\"executionTimeout\":[\"1800\"],\"commands\":[\"mkdir -p /opt/avatar && cd /opt/avatar && aws s3 cp s3://$BUCKET/bundle.tgz - | tar xz\",\"bash /opt/avatar/infra/cpu-test/remote.sh $*\"]}")

while :; do
  STATUS=$($AWS ssm get-command-invocation --command-id "$COMMAND" --instance-id "$ID" --query Status --output text 2>/dev/null || echo Pending)
  case "$STATUS" in Pending|InProgress|Delayed) sleep 15 ;; *) break ;; esac
done
echo "status: $STATUS"
$AWS ssm get-command-invocation --command-id "$COMMAND" --instance-id "$ID" --query '[StandardOutputContent,StandardErrorContent]' --output text
