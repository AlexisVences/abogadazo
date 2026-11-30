#!/usr/bin/env bash
# Prepara un proyecto de Google Cloud para desplegar Avizum en Cloud Run. Se corre UNA vez, en Google Cloud Shell:
#
#   git clone https://github.com/AlexisVences/avizum.git && cd avizum
#   bash infra/gcp-setup.sh ID_DE_TU_PROYECTO
#
# Se puede volver a correr: lo que ya existe no se duplica y los secretos existentes no se sobrescriben.
# Los secretos se teclean sin mostrarse y van directo a Secret Manager; no se escriben en archivos ni en el historial.
set -euo pipefail

PROJECT="${1:?Uso: bash infra/gcp-setup.sh ID_DE_TU_PROYECTO}"
REGION="us-west1"
GITHUB_REPO="AlexisVences/avizum"
RUNTIME="avizum-run@${PROJECT}.iam.gserviceaccount.com"
DEPLOYER="avizum-deploy@${PROJECT}.iam.gserviceaccount.com"

step() { printf '\n== %s\n' "$*"; }
exists() { "$@" >/dev/null 2>&1; }

gcloud config set project "$PROJECT" >/dev/null
NUMBER="$(gcloud projects describe "$PROJECT" --format 'value(projectNumber)')"

step "Activando APIs (tarda un par de minutos)"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com

step "Repositorio de imagenes"
exists gcloud artifacts repositories describe avizum --location "$REGION" ||
  gcloud artifacts repositories create avizum --repository-format docker --location "$REGION"
# Conserva las 3 imagenes mas recientes y borra el resto, para que el almacenamiento no crezca sin limite.
policy="$(mktemp)"
cat >"$policy" <<'JSON'
[
  {"name": "borrar-antiguas", "action": {"type": "Delete"}, "condition": {"tagState": "any"}},
  {"name": "conservar-3", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 3}}
]
JSON
gcloud artifacts repositories set-cleanup-policies avizum --location "$REGION" --policy "$policy" --no-dry-run
rm -f "$policy"

step "Cuentas de servicio (una para correr la app, otra para desplegarla)"
exists gcloud iam service-accounts describe "$RUNTIME" ||
  gcloud iam service-accounts create avizum-run --display-name "Avizum API (ejecucion)"
exists gcloud iam service-accounts describe "$DEPLOYER" ||
  gcloud iam service-accounts create avizum-deploy --display-name "Avizum despliegue desde GitHub"
sleep 15 # las cuentas nuevas tardan unos segundos en ser visibles para IAM

# crea_secreto NOMBRE VALOR
create_secret() {
  printf '%s' "$2" | gcloud secrets create "$1" --replication-policy automatic --data-file=-
}
grant_runtime() {
  gcloud secrets add-iam-policy-binding "$1" --member "serviceAccount:${RUNTIME}" \
    --role roles/secretmanager.secretAccessor >/dev/null
}

step "Secretos"
if ! exists gcloud secrets describe avizum-database-url; then
  echo "Pega la cadena DIRECTA de Neon (postgresql+psycopg://..., sin -pooler). No se mostrara."
  read -rsp "DATABASE_URL: " value; echo
  case "$value" in
    postgresql+psycopg://*-pooler*) echo "ERROR: esa es la cadena con pooler. Usa la directa."; exit 1 ;;
    postgresql+psycopg://*) ;;
    *) echo "ERROR: debe empezar por postgresql+psycopg://"; exit 1 ;;
  esac
  create_secret avizum-database-url "$value"
fi
if ! exists gcloud secrets describe avizum-openai-key; then
  echo "Pega la clave de OpenAI de PRODUCCION. No se mostrara."
  read -rsp "OPENAI_API_KEY: " value; echo
  case "$value" in sk-*) ;; *) echo "ERROR: una clave de OpenAI empieza por sk-"; exit 1 ;; esac
  create_secret avizum-openai-key "$value"
fi
exists gcloud secrets describe avizum-jwt-secret || create_secret avizum-jwt-secret "$(openssl rand -hex 32)"
unset value
for name in avizum-database-url avizum-openai-key avizum-jwt-secret; do grant_runtime "$name"; done

step "Permisos de la cuenta de despliegue (los minimos para desplegar)"
gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:${DEPLOYER}" \
  --role roles/run.admin --condition None >/dev/null
gcloud artifacts repositories add-iam-policy-binding avizum --location "$REGION" \
  --member "serviceAccount:${DEPLOYER}" --role roles/artifactregistry.writer >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME" --member "serviceAccount:${DEPLOYER}" \
  --role roles/iam.serviceAccountUser >/dev/null

step "Workload Identity Federation: GitHub entra sin claves, solo este repo y solo desde main"
exists gcloud iam workload-identity-pools describe github --location global ||
  gcloud iam workload-identity-pools create github --location global --display-name "GitHub Actions"
exists gcloud iam workload-identity-pools providers describe avizum-repo --location global \
  --workload-identity-pool github ||
  gcloud iam workload-identity-pools providers create-oidc avizum-repo --location global \
    --workload-identity-pool github --display-name "Repo avizum" \
    --attribute-mapping "google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition "assertion.repository == '${GITHUB_REPO}' && assertion.ref == 'refs/heads/main'" \
    --issuer-uri "https://token.actions.githubusercontent.com"
POOL="projects/${NUMBER}/locations/global/workloadIdentityPools/github"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER" --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/${POOL}/attribute.repository/${GITHUB_REPO}" >/dev/null

cat <<EOF

LISTO. En GitHub: Settings > Secrets and variables > Actions > pestana "Variables" > New repository variable.
Ninguno de estos valores es secreto. Crea estas 4:

  GCP_PROJECT_ID    ${PROJECT}
  GCP_WIF_PROVIDER  ${POOL}/providers/avizum-repo
  GCP_DEPLOY_SA     ${DEPLOYER}
  GCP_RUNTIME_SA    ${RUNTIME}
EOF
