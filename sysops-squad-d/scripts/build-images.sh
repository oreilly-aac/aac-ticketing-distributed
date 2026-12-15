#!/usr/bin/env bash
# Builds every Sysops Squad D image with Docker alone (the multi-stage Dockerfiles compile
# inside the containers). Default tags are registry-less: local/<name>:latest.
#
#   scripts/build-images.sh                      # local/<name>:latest
#   IMAGE_TAG=build-42 scripts/build-images.sh   # a fresh tag per build (recommended)
#   REGISTRY=localhost:5001 IMAGE_TAG=build-42 PUSH=1 scripts/build-images.sh
#
# Environment: REGISTRY (prefix, default none), IMAGE_PREFIX (default local), IMAGE_TAG
# (default latest), PUSH=1 to push after building, ONLY="name1 name2" to build a subset.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REGISTRY="${REGISTRY:-}"
IMAGE_PREFIX="${IMAGE_PREFIX:-local}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
PUSH="${PUSH:-0}"
ONLY="${ONLY:-}"

# name|build context|Dockerfile
IMAGES=(
  "registration-service|customer/registration-service|customer/registration-service/Dockerfile"
  "profile-service|customer/profile-service|customer/profile-service/Dockerfile"
  "ticket-creation-service|customer/ticket-creation-service|customer/ticket-creation-service/Dockerfile"
  "assignment-service|ticketing|ticketing/assignment-service/Dockerfile"
  "notification-service|ticketing|ticketing/notification-service/Dockerfile"
  "ticket-completion-service|ticketing|ticketing/ticket-completion-service/Dockerfile"
  "customer-web|ui/customer-web|ui/customer-web/Dockerfile"
  "iphone-web|ui/iphone-web|ui/iphone-web/Dockerfile"
)

image_ref() {
  local name="$1"
  if [[ -n "$REGISTRY" ]]; then
    printf '%s/%s/%s:%s' "$REGISTRY" "$IMAGE_PREFIX" "$name" "$IMAGE_TAG"
  else
    printf '%s/%s:%s' "$IMAGE_PREFIX" "$name" "$IMAGE_TAG"
  fi
}

for entry in "${IMAGES[@]}"; do
  IFS='|' read -r name context dockerfile <<<"$entry"
  if [[ -n "$ONLY" && " $ONLY " != *" $name "* ]]; then
    continue
  fi
  ref="$(image_ref "$name")"
  echo "==> docker build $ref"
  docker build -f "$ROOT/$dockerfile" -t "$ref" "$ROOT/$context"
  if [[ "$PUSH" == "1" ]]; then
    echo "==> docker push $ref"
    docker push "$ref"
  fi
done

echo
echo "Built images (tag $IMAGE_TAG):"
for entry in "${IMAGES[@]}"; do
  IFS='|' read -r name _ _ <<<"$entry"
  if [[ -z "$ONLY" || " $ONLY " == *" $name "* ]]; then
    echo "  $(image_ref "$name")"
  fi
done
echo
echo "Next: scripts/load-images.sh <kind|minikube|registry>, then helm install (see README)."
