#!/usr/bin/env bash
# Everything on the GPU, in one place. Private only. Nothing is billed for a GPU until `job` or `serve`.
#
#   bash gpu/patram.sh check                 is the token saved, are the weights here, what has been spent
#   bash gpu/patram.sh copy                  copy the weights into the private bucket (no GPU)
#   bash gpu/patram.sh dry                   everything up to the start of the server, on a machine without a GPU
#   bash gpu/patram.sh job first             read three orders, the first proof that it works
#   bash gpu/patram.sh job read|trial|answers|links|answer|removal|public|holdout|app   the evaluation steps, saved as they go; several in one go cost one start
#   bash gpu/patram.sh pull                  bring the saved replies back to runs/
#   bash gpu/patram.sh serve | stop          a private server for the app, or take it away (its cost is not in the count above: about 3.19 USD an hour while awake)
set -euo pipefail
cd "$(dirname "$0")/.."
export MSYS2_ARG_CONV_EXCL="volume=;FROM=;--args="   # Git Bash on Windows must not rewrite paths that belong to the container
PROJECT=${PROJECT:?set PROJECT to your Google Cloud project}
REGION=us-central1
BUCKET=${BUCKET:?set BUCKET to the name of a private bucket}
SA=patram-runner@$PROJECT.iam.gserviceaccount.com
IMAGE=vllm/vllm-openai:v0.30.0
CAP=${CAP:-18}                     # stop before this many USD
RATE=3.19                          # USD for one hour of the RTX PRO 6000 with 20 CPU and 80 GB: 3600 x (0.00036522 + 20 x 0.000018 + 80 x 0.000002)
HOURS=${HOURS:-1}                  # the longest one run may take; an unfinished run carries on from its saved pages
G="--project $PROJECT --region $REGION"
# BharatGen's settings need about 33 GB on the card: 15.5 for the weights, 17 for one full conversation. An L4 has 24.
GPU="--gpu 1 --gpu-type nvidia-rtx-pro-6000 --no-gpu-zonal-redundancy --cpu 20 --memory 80Gi"
PY=$(command -v python3 || command -v python); "$PY" -c 1 2>/dev/null || PY=python

token_saved() { gcloud secrets versions list patram-hf-token --project $PROJECT --filter=state=ENABLED --format='value(name)' --quiet 2>/dev/null </dev/null | grep -q .; }
weights_here() { gcloud storage objects describe gs://$BUCKET/patram15/REVISION >/dev/null 2>&1; }
spent() {   # no job yet means nothing spent; any other trouble stops us, because an unknown spend is not zero
  local names; names=$(gcloud run jobs list $G --format='value(metadata.name)' 2>/dev/null) || { echo "Could not read what has been spent. Not started." >&2; return 1; }
  grep -qx patram <<<"$names" || { echo 0; return; }
  gcloud run jobs executions list --job patram $G --format=json 2>/dev/null | "$PY" gpu/spent.py $RATE ${1:-} || { echo "Could not read what has been spent. Not started." >&2; return 1; }
}

case "${1:-check}" in
check)
  token_saved && echo "token: saved" || echo "token: not saved"
  weights_here && echo "weights: here" || echo "weights: not here"
  echo "spent on GPU jobs so far: $(spent) USD of $CAP" ;;
copy)
  token_saved || { echo "The token is not saved yet."; exit 1; }
  bash gpu/copy_weights.sh ;;
job)
  weights_here || { echo "The weights are not in the bucket yet. No GPU was started."; exit 1; }
  shift; [ $# -gt 0 ] || set -- none; CMD=true
  for step in "$@"; do case "$step" in
    first)   CMD="$CMD && python3 eval/run.py read --only doe_211,doe_163,doe_188" ;;
    read|links|answer|removal) CMD="$CMD && python3 eval/run.py $step" ;;
    trial)   CMD="$CMD && python3 eval/try_links.py" ;;
    answers) CMD="$CMD && python3 eval/try_answers.py" ;;
    both)    for f in "page" "page words"; do CMD="$CMD && ANSWER_FORM=\"$f\" python3 eval/run.py answer && ANSWER_FORM=\"$f\" python3 eval/run.py removal"; done ;;
    app)     CMD="$CMD ; python3 app/server.py first && tar czf runs/app_first.tgz app/first" ;;     # last, and never in the way of results
    public)  CMD="$CMD && python3 eval/public.py read && python3 eval/public.py trial && cp data/public/way.json runs/public_way.json && python3 eval/public.py report" ;;
    holdout) CMD="$CMD && python3 eval/run.py answer --holdout" ;;
    *) echo "Which step? first, read, trial, answers, links, answer, removal, public or holdout"; exit 1 ;;
  esac; done
  used=$(spent alone) || exit 1
  "$PY" -c "import sys; used,cap,hours,rate=map(float,sys.argv[1:]); worst=used+hours*rate; print(f'{used:.2f} USD used, this run adds at most {hours*rate:.2f}'); sys.exit(worst>cap)" "$used" $CAP $HOURS $RATE ||
    { echo "This could pass the cap of $CAP USD. Not started."; exit 1; }
  tar czf runs/work.tgz --exclude=__pycache__ src eval gpu app data/orders_files.csv data/page_counts.json
  gcloud storage cp runs/work.tgz gs://$BUCKET/work.tgz --quiet; rm runs/work.tgz
  n=$(ls data/pdfs/*.pdf | wc -l | tr -d ' ')      # the orders never change, so they are sent once
  gcloud storage objects describe "gs://$BUCKET/work/pdfs_sent_$n" >/dev/null 2>&1 ||
    { gcloud storage rsync -r data/pdfs gs://$BUCKET/work/data/pdfs --quiet; echo $n | gcloud storage cp - "gs://$BUCKET/work/pdfs_sent_$n" --quiet; }
  [ -d data/public/pdfs ] && gcloud storage rsync -r data/public gs://$BUCKET/work/data/public --quiet
  gcloud run jobs deploy patram $G --image $IMAGE $GPU --service-account $SA --max-retries 0 --task-timeout ${HOURS}h --parallelism 1 \
    --add-volume name=b,type=cloud-storage,bucket=$BUCKET --add-volume-mount volume=b,mount-path=/bucket \
    --set-env-vars "FROM=/bucket/patram15,BUCKET=$BUCKET,MODEL=/tmp/patram15,WORK=/work,STORE=/bucket/runs,IMAGE=$IMAGE,WORKERS=16,CARD=1" --command bash \
    --args="^@^-c@mkdir -p /work && tar xzf /bucket/work.tgz -C /work && cp -r /bucket/work/data/. /work/data/ && (python3 -m pip install -q pymupdf==1.28.0 || uv pip install --system -q pymupdf==1.28.0) && cd /work && python3 gpu/card.py && exec python3 gpu/server.py -- bash -c '$CMD'" --quiet
  gcloud run jobs execute patram $G --async --quiet ;;
dry)
  gcloud storage cp gpu/server.py gpu/card.py gs://$BUCKET/work/gpu/ --quiet
  gcloud run jobs deploy patram-dry $G --image $IMAGE --cpu 8 --memory 32Gi --service-account $SA --max-retries 0 --task-timeout 15m \
    --add-volume name=b,type=cloud-storage,bucket=$BUCKET,readonly=true --add-volume-mount volume=b,mount-path=/bucket \
    --set-env-vars "FROM=/bucket/patram15,BUCKET=$BUCKET,MODEL=/tmp/patram15,IMAGE=$IMAGE" --command bash \
    --args="^@^-c@python3 /bucket/work/gpu/server.py --dry && grep -n -i patram15 /usr/local/lib/python3.12/dist-packages/vllm/model_executor/models/registry.py /usr/local/lib/python3.12/dist-packages/vllm/transformers_utils/model_arch_config_convertor.py" --quiet
  gcloud run jobs execute patram-dry $G --async --quiet ;;
pull)
  mkdir -p runs; gcloud storage cp "gs://$BUCKET/runs/*.json*" runs/ --quiet ;;
serve)
  weights_here || { echo "The weights are not in the bucket yet. No GPU was started."; exit 1; }
  gcloud storage cp gpu/server.py gpu/card.py gs://$BUCKET/work/gpu/ --quiet
  gcloud run deploy patram-server $G --image $IMAGE $GPU --service-account $SA --no-allow-unauthenticated --no-cpu-throttling \
    --min-instances 0 --max-instances 1 --concurrency 8 --timeout 600 --port 8000 \
    --startup-probe tcpSocket.port=8000,periodSeconds=10,failureThreshold=150,timeoutSeconds=5 \
    --add-volume name=b,type=cloud-storage,bucket=$BUCKET,readonly=true --add-volume-mount volume=b,mount-path=/bucket \
    --set-env-vars "FROM=/bucket/patram15,BUCKET=$BUCKET,MODEL=/tmp/patram15,IMAGE=$IMAGE,CARD=1" --command python3 --args="/bucket/work/gpu/server.py" --quiet
  echo 'Then: export PATRAM_URL=$(gcloud run services describe patram-server --format="value(status.url)") PATRAM_TOKEN_CMD="gcloud auth print-identity-token" PATRAM_TOKEN=$(gcloud auth print-identity-token)' ;;
stop)
  gcloud run services delete patram-server $G --quiet ;;
*) sed -n 2,12p "$0" ;;
esac
