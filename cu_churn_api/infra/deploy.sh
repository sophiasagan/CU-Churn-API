#!/usr/bin/env bash
set -euo pipefail

# ---------------------------------------------------------------------------
# Configuration — override any variable via environment before running
# ---------------------------------------------------------------------------
RESOURCE_GROUP="${RESOURCE_GROUP:-cu-churn-rg}"
LOCATION="${LOCATION:-eastus}"
ACR_NAME="${ACR_NAME:-cuchurnregistry}"
CONTAINER_ENV="${CONTAINER_ENV:-cu-churn-env}"
APP_NAME="${APP_NAME:-cu-churn-api}"
AI_NAME="${AI_NAME:-cu-churn-insights}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
MODEL_VERSION="${MODEL_VERSION:-1.0.0}"

# Secrets must be supplied by the caller — never hard-coded
: "${OPENAI_API_KEY:?OPENAI_API_KEY is required}"
: "${API_KEY:?API_KEY is required}"

IMAGE_REF="${ACR_NAME}.azurecr.io/${APP_NAME}:${IMAGE_TAG}"

# ---------------------------------------------------------------------------
# 1. Resource group
# ---------------------------------------------------------------------------
echo "==> Creating resource group: $RESOURCE_GROUP"
az group create \
  --name "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --output none

# ---------------------------------------------------------------------------
# 2. Container Registry
# ---------------------------------------------------------------------------
echo "==> Creating ACR: $ACR_NAME"
az acr create \
  --resource-group "$RESOURCE_GROUP" \
  --name "$ACR_NAME" \
  --sku Basic \
  --admin-enabled true \
  --output none

# ---------------------------------------------------------------------------
# 3. Build & push image via ACR cloud builder (no local Docker required)
# ---------------------------------------------------------------------------
echo "==> Building and pushing image: $IMAGE_REF"
az acr build \
  --registry "$ACR_NAME" \
  --image "${APP_NAME}:${IMAGE_TAG}" \
  --file Dockerfile \
  .

# ---------------------------------------------------------------------------
# 4. Application Insights
# ---------------------------------------------------------------------------
echo "==> Creating Application Insights: $AI_NAME"
az monitor app-insights component create \
  --app "$AI_NAME" \
  --location "$LOCATION" \
  --resource-group "$RESOURCE_GROUP" \
  --application-type web \
  --output none

AI_CONNECTION_STRING=$(az monitor app-insights component show \
  --app "$AI_NAME" \
  --resource-group "$RESOURCE_GROUP" \
  --query connectionString \
  --output tsv)

# ---------------------------------------------------------------------------
# 5. Container Apps environment
# ---------------------------------------------------------------------------
echo "==> Creating Container Apps environment: $CONTAINER_ENV"
az containerapp env create \
  --name "$CONTAINER_ENV" \
  --resource-group "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --output none

# ---------------------------------------------------------------------------
# 6. Container App
# ---------------------------------------------------------------------------
echo "==> Creating Container App: $APP_NAME"

ACR_USERNAME=$(az acr credential show --name "$ACR_NAME" --query username --output tsv)
ACR_PASSWORD=$(az acr credential show --name "$ACR_NAME" --query "passwords[0].value" --output tsv)

az containerapp create \
  --name "$APP_NAME" \
  --resource-group "$RESOURCE_GROUP" \
  --environment "$CONTAINER_ENV" \
  --image "$IMAGE_REF" \
  --registry-server "${ACR_NAME}.azurecr.io" \
  --registry-username "$ACR_USERNAME" \
  --registry-password "$ACR_PASSWORD" \
  --min-replicas 0 \
  --max-replicas 3 \
  --cpu 0.5 \
  --memory 1.0Gi \
  --secrets \
      "openai-key=${OPENAI_API_KEY}" \
      "api-key=${API_KEY}" \
      "appinsights-cs=${AI_CONNECTION_STRING}" \
  --env-vars \
      "OPENAI_API_KEY=secretref:openai-key" \
      "API_KEY=secretref:api-key" \
      "APPLICATIONINSIGHTS_CONNECTION_STRING=secretref:appinsights-cs" \
      "MODEL_VERSION=${MODEL_VERSION}" \
  --ingress external \
  --target-port 8000 \
  --output none

# ---------------------------------------------------------------------------
# 7. Print endpoints and secrets
# ---------------------------------------------------------------------------
FQDN=$(az containerapp show \
  --name "$APP_NAME" \
  --resource-group "$RESOURCE_GROUP" \
  --query "properties.configuration.ingress.fqdn" \
  --output tsv)

echo ""
echo "==> Deployment complete."
echo "    Endpoint:              https://${FQDN}"
echo "    Health:                https://${FQDN}/health"
echo "    Docs:                  https://${FQDN}/docs"
echo "    App Insights conn str: ${AI_CONNECTION_STRING}"
