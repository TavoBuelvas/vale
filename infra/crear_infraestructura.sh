#!/bin/bash
# Vale · Infraestructura completa en Google Cloud, en el orden en que se creó.
# Ejecutar en Cloud Shell desde la raíz del repositorio:  bash infra/crear_infraestructura.sh
set -e
source "$(dirname "$0")/env.sh"
gcloud config set project $PROJECT_ID

echo "== 1. APIs =="
gcloud services enable run.googleapis.com aiplatform.googleapis.com firestore.googleapis.com \
  pubsub.googleapis.com bigquery.googleapis.com cloudscheduler.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com

echo "== 2. Cuentas de servicio (una por componente, mínimo privilegio) =="
for SA in sa-vale-api sa-vale-app sa-vale-scheduler; do
  gcloud iam service-accounts create $SA --display-name="Vale - $SA" || true
done
API_SA="sa-vale-api@${PROJECT_ID}.iam.gserviceaccount.com"
for ROLE in roles/aiplatform.user roles/datastore.user roles/pubsub.publisher \
            roles/bigquery.dataViewer roles/bigquery.jobUser roles/logging.logWriter; do
  gcloud projects add-iam-policy-binding $PROJECT_ID --member="serviceAccount:${API_SA}" \
    --role="$ROLE" --condition=None > /dev/null
done

echo "== 3. Firestore (modo nativo, multirregión nam5) =="
gcloud firestore databases create --location=nam5 --type=firestore-native || true

echo "== 4. BigQuery: dataset y tabla particionada por mes =="
bq --location=$BQ_LOCATION mk --dataset --description="Vale: movimientos" $PROJECT_ID:$DATASET || true
bq mk --table --time_partitioning_field=fecha --time_partitioning_type=MONTH \
  $PROJECT_ID:$DATASET.movimientos \
  id:STRING,usuario:STRING,fecha:TIMESTAMP,tipo:STRING,valor:NUMERIC,categoria:STRING,naturaleza:STRING,descripcion:STRING,origen:STRING || true

echo "== 5. Pub/Sub con suscripción directa a BigQuery =="
gcloud pubsub topics create $TOPICO || true
gcloud beta services identity create --service=pubsub.googleapis.com
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:service-${PROJECT_NUMBER}@gcp-sa-pubsub.iam.gserviceaccount.com" \
  --role="roles/bigquery.dataEditor" --condition=None > /dev/null
sleep 60   # propagación del permiso
gcloud pubsub subscriptions create movimientos-a-bigquery --topic=$TOPICO \
  --bigquery-table=$PROJECT_ID:$DATASET.movimientos --use-table-schema || true

echo "== 6. API privada en Cloud Run =="
gcloud run deploy vale-api --source api --region $REGION \
  --service-account $API_SA --no-allow-unauthenticated \
  --set-env-vars PROJECT_ID=$PROJECT_ID,GEMINI_MODEL=gemini-3.8-flash \
  --memory 512Mi --max-instances 3
API_URL=$(gcloud run services describe vale-api --region $REGION --format='value(status.url)')

echo "== 7. App pública en Cloud Run =="
gcloud run deploy vale-app --source app --region $REGION \
  --service-account sa-vale-app@${PROJECT_ID}.iam.gserviceaccount.com --allow-unauthenticated \
  --set-env-vars API_URL=$API_URL --memory 512Mi --max-instances 2 --session-affinity

echo "== 8. Solo la app y el Scheduler pueden invocar la API =="
for SA in sa-vale-app sa-vale-scheduler; do
  gcloud run services add-iam-policy-binding vale-api --region $REGION \
    --member="serviceAccount:${SA}@${PROJECT_ID}.iam.gserviceaccount.com" --role="roles/run.invoker" > /dev/null
done

echo "== 9. Cloud Scheduler: resumen mensual el día 1 a las 7:00 (Colombia) =="
gcloud scheduler jobs create http vale-resumen-mensual --location $REGION \
  --schedule "0 7 1 * *" --time-zone "America/Bogota" \
  --uri "$API_URL/resumenes/generar" --http-method POST \
  --oidc-service-account-email sa-vale-scheduler@${PROJECT_ID}.iam.gserviceaccount.com \
  --oidc-token-audience "$API_URL" || true

echo "Listo. App: $(gcloud run services describe vale-app --region $REGION --format='value(status.url)')"
echo "Falta (consola): Facturación > Presupuestos > vale-presupuesto, 80.000 COP, alertas 50/80/100 %, sin créditos promocionales."
