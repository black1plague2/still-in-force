#!/usr/bin/env bash
# Private bucket, a service account that can touch only this bucket and this secret, and one copy job.
set -euo pipefail
PROJECT=${PROJECT:?set PROJECT to your Google Cloud project}
REGION=us-central1
BUCKET=${BUCKET:?set BUCKET to the name of a private bucket}
SA=patram-runner@$PROJECT.iam.gserviceaccount.com
cd "$(dirname "$0")"

gcloud storage buckets describe gs://$BUCKET --project $PROJECT >/dev/null 2>&1 ||
  gcloud storage buckets create gs://$BUCKET --project $PROJECT --location $REGION \
    --uniform-bucket-level-access --public-access-prevention
gcloud iam service-accounts describe $SA --project $PROJECT >/dev/null 2>&1 ||
  gcloud iam service-accounts create patram-runner --project $PROJECT --display-name "Patram hackathon"
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member serviceAccount:$SA --role roles/storage.objectAdmin >/dev/null
SOURCE=${SOURCE:-huggingface}      # or modelscope
SECRET=(--set-secrets HF_TOKEN=patram-hf-token:latest)
[ "$SOURCE" = modelscope ] && SECRET=(--clear-secrets) ||
  gcloud secrets add-iam-policy-binding patram-hf-token --project $PROJECT --member serviceAccount:$SA --role roles/secretmanager.secretAccessor >/dev/null

gcloud storage cp patram15_files.json gs://$BUCKET/patram15_files.json --quiet
SCRIPT=$(base64 -w0 copy_weights.py)
gcloud run jobs deploy patram-copy-weights --project $PROJECT --region $REGION --service-account $SA \
  --image python:3.12-slim --cpu 2 --memory 4Gi --max-retries 1 --task-timeout 3600 \
  "${SECRET[@]}" --set-env-vars "SOURCE=$SOURCE,BUCKET=$BUCKET,SCRIPT=$SCRIPT" \
  --command bash --args="-c,pip install -q requests google-cloud-storage && echo \$SCRIPT | base64 -d > /tmp/copy_weights.py && python /tmp/copy_weights.py"
gcloud run jobs execute patram-copy-weights --project $PROJECT --region $REGION --async
