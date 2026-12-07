#!/bin/bash
# Prueba la API de Vale ya desplegada en Cloud Run.
# Uso:  bash probar_api.sh            (solo texto)
#       bash probar_api.sh nota.mp3   (además prueba con un audio)
URL=$(gcloud run services describe vale-api --region=us-central1 --format='value(status.url)')
TOKEN=$(gcloud auth print-identity-token)
YO=$(gcloud config get-value account 2>/dev/null)
echo "API: $URL"; echo "Usuario de prueba: $YO"

echo; echo "=== 1. Salud ==="
curl -s -H "Authorization: Bearer $TOKEN" "$URL/salud"; echo

echo; echo "=== 2. Interpretar texto ==="
curl -s -H "Authorization: Bearer $TOKEN" -X POST "$URL/interpretar" \
  -F "texto=salí a cine con mi novia y me gasté 200 mil"; echo

if [ -n "$1" ]; then
  echo; echo "=== 2b. Interpretar audio: $1 ==="
  curl -s -H "Authorization: Bearer $TOKEN" -X POST "$URL/interpretar" -F "audio=@$1"; echo
fi

echo; echo "=== 3. Guardar movimiento confirmado ==="
curl -s -H "Authorization: Bearer $TOKEN" -X POST "$URL/movimientos" \
  -H "Content-Type: application/json" \
  -d "{\"usuario\":\"$YO\",\"tipo\":\"gasto\",\"valor\":200000,\"categoria\":\"entretenimiento\",\"naturaleza\":\"gusto\",\"frecuencia\":\"ocasional\",\"descripcion\":\"cine con la novia\",\"origen\":\"texto\"}"; echo

echo; echo "=== 4. Movimientos del mes ==="
curl -s -H "Authorization: Bearer $TOKEN" "$URL/movimientos?usuario=$YO" | python3 -m json.tool | head -40
