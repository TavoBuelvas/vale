# Variables del proyecto Vale (cargar con: source infra/env.sh)
export PROJECT_ID="proyecto-uao-513102"
export PROJECT_NUMBER="$(gcloud projects describe $PROJECT_ID --format='value(projectNumber)')"
export REGION="us-central1"
export BQ_LOCATION="US"
export DATASET="vale"
export TOPICO="movimiento-registrado"
