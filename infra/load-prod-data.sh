#!/usr/bin/env bash
# Carga las fuentes legales, el indice de busqueda, las sanciones verificadas y los agentes autorizados en la base de
# PRODUCCION. Se corre desde TU computadora, en la raiz del repositorio:   bash infra/load-prod-data.sh
#
# La cadena de la base se teclea sin mostrarse y solo vive mientras corre este script: no se escribe en archivos ni en
# el historial. La clave de OpenAI (para los embeddings) se toma de backend/.env o de la variable OPENAI_API_KEY.
# Se puede volver a correr: lo que ya esta cargado no se duplica.
set -euo pipefail
cd "$(dirname "$0")/../backend"

echo "Pega la cadena DIRECTA de Neon de produccion (sin -pooler). No se mostrara."
read -rsp "DATABASE_URL: " DATABASE_URL
echo
DATABASE_URL="${DATABASE_URL//[$'\r\n ']/}"
case "$DATABASE_URL" in
  *-pooler*) echo "ERROR: esa es la cadena con pooler. Usa la directa."; exit 1 ;;
  postgresql://*:*@*.neon.tech/* | postgresql+psycopg://*:*@*.neon.tech/*) ;;
  *) echo "ERROR: no parece una cadena de Neon (postgresql://...neon.tech/...). No se hizo nada."; exit 1 ;;
esac
export DATABASE_URL

echo "Preparando dependencias..."
uv sync --quiet --group dev --group ingest

target="$(uv run python -c 'from app.core.config import get_settings; print(get_settings().database_url.split("@")[-1].split("?")[0])')"
echo
echo "Se va a ESCRIBIR en:  $target"
read -rp 'Escribe "produccion" para continuar: ' answer
[ "$answer" = "produccion" ] || { echo "Cancelado. No se hizo nada."; exit 1; }

step() { printf '\n== %s\n' "$*"; }
step "1/5 Esquema (no hace nada si el despliegue ya migro)"
uv run alembic upgrade head
step "2/5 Registrar fuentes oficiales (solo descarga las que no tengas ya)"
uv run python -m scripts.fetch_sources
step "3/5 Indexar (usa OpenAI; tarda varios minutos). Tambien carga las sanciones verificadas"
uv run python -m scripts.ingest_sources
step "4/5 Personal autorizado para infraccionar"
uv run python -m scripts.import_agents
step "5/5 Resumen de sanciones (esperado: 250 verified, 0 pending, 0 stale)"
uv run python -m scripts.sanctions status
printf '\nLISTO.\n'
