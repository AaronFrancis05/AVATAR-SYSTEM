#!/bin/bash
# Creates or restarts the CPU test server and uploads the code and keys. Prints the instance ID.
# No inbound ports, and it stops itself 2 hours after each boot. Run from the repo root.
# The CDK stack replaces this once the GPU quota lands. Stop it with infra/cpu-test/stop.sh.
set -euo pipefail
export MSYS_NO_PATHCONV=1

ACCOUNT=760660184030
NAME=avatar-cpu-test
BUCKET=$NAME-$ACCOUNT
PARAM=/avatar/cpu-test/env
AWS="aws --profile avatar-system --region eu-north-1"

[ "$($AWS sts get-caller-identity --query Account --output text)" = "$ACCOUNT" ] || { echo "wrong account"; exit 1; }

# Role: Session Manager, plus reading only this bucket and this parameter.
if ! $AWS iam get-role --role-name $NAME >/dev/null 2>&1; then
  $AWS iam create-role --role-name $NAME --output text --query Role.Arn --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >&2
  $AWS iam attach-role-policy --role-name $NAME --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
  $AWS iam put-role-policy --role-name $NAME --policy-name read-test-inputs --policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":\"s3:GetObject\",\"Resource\":\"arn:aws:s3:::$BUCKET/*\"},{\"Effect\":\"Allow\",\"Action\":\"ssm:GetParameter\",\"Resource\":\"arn:aws:ssm:eu-north-1:$ACCOUNT:parameter$PARAM\"}]}"
  $AWS iam create-instance-profile --instance-profile-name $NAME --output text --query InstanceProfile.Arn >&2
  $AWS iam add-role-to-instance-profile --instance-profile-name $NAME --role-name $NAME
fi

# Code bundle, in a private bucket.
if ! $AWS s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  $AWS s3api create-bucket --bucket "$BUCKET" --create-bucket-configuration LocationConstraint=eu-north-1 --output text --query Location >&2
  $AWS s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
    BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
fi
# The agent's viseme timelines use the asset pipeline's lip-sync rules and phoneme table.
tar --force-local -czf bundle.tgz $(git ls-files services/agent tools/gatebot avatar-assets/scripts/blender/lib avatar-assets/specs) \
  infra/cpu-test tools/gatebot/audio
$AWS s3 cp bundle.tgz "s3://$BUCKET/bundle.tgz" --only-show-errors
rm bundle.tgz

# Keys go straight from the file into an encrypted parameter, never onto a command line.
$AWS ssm put-parameter --name $PARAM --type SecureString --overwrite --value file://.env.local --output text --query Version >/dev/null

ID=$($AWS ec2 describe-instances --filters "Name=tag:Name,Values=$NAME" "Name=instance-state-name,Values=pending,running,stopping,stopped" \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)

if [ "$ID" = "None" ]; then
  VPC=$($AWS ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)
  SG=$($AWS ec2 describe-security-groups --filters "Name=group-name,Values=$NAME" --query 'SecurityGroups[0].GroupId' --output text)
  if [ "$SG" = "None" ]; then
    SG=$($AWS ec2 create-security-group --group-name $NAME --description "CPU test server, no inbound" --vpc-id "$VPC" --query GroupId --output text)
  fi
  AMI=$($AWS ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 --query Parameter.Value --output text)
  ID=""
  for attempt in 1 2 3 4 5 6; do  # a new instance profile takes a few seconds to appear
    ID=$($AWS ec2 run-instances --image-id "$AMI" --instance-type c7i-flex.large --count 1 \
      --security-group-ids "$SG" --iam-instance-profile Name=$NAME \
      --metadata-options HttpTokens=required,HttpEndpoint=enabled \
      --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,Encrypted=true,DeleteOnTermination=true}' \
      --instance-initiated-shutdown-behavior stop \
      --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=$NAME}]" "ResourceType=volume,Tags=[{Key=Name,Value=$NAME}]" \
      --user-data file://infra/cpu-test/auto-stop.sh \
      --query 'Instances[0].InstanceId' --output text) && break
    ID=""
    sleep 8
  done
  [ -n "$ID" ] || { echo "launch failed"; exit 1; }
else
  $AWS ec2 start-instances --instance-ids "$ID" --output text --query 'StartingInstances[0].CurrentState.Name' >/dev/null
fi
echo "$ID"
