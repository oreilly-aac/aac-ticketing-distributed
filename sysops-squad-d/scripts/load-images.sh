#!/usr/bin/env bash
# Loads the locally built images into a local Kubernetes cluster. EVERY local distribution
# needs this step: under IfNotPresent a node keeps serving whatever image already carries the
# tag, so a rebuilt :latest that was never loaded is a stale binary in a crash loop.
#
#   scripts/load-images.sh kind        # kind load docker-image (KIND_CLUSTER, default "kind")
#   scripts/load-images.sh minikube    # minikube image load
#   scripts/load-images.sh registry    # re-tag and push to a local registry (REGISTRY, e.g.
#                                      # localhost:5001) under a FRESH tag; this is the path
#                                      # for Docker Desktop, whose Kubernetes runs its own
#                                      # containerd and does not see the Docker image store.
#
# Environment: IMAGE_PREFIX / IMAGE_TAG (the tag that was built, default local / latest),
# KIND_CLUSTER, REGISTRY, PUSH_TAG (fresh tag for the registry path, default IMAGE_TAG).
set -euo pipefail

TARGET="${1:-}"
IMAGE_PREFIX="${IMAGE_PREFIX:-local}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
KIND_CLUSTER="${KIND_CLUSTER:-kind}"
REGISTRY="${REGISTRY:-localhost:5001}"
PUSH_TAG="${PUSH_TAG:-$IMAGE_TAG}"

NAMES=(registration-service profile-service ticket-creation-service
       assignment-service notification-service ticket-completion-service
       customer-web iphone-web)

usage() {
  echo "usage: $0 <kind|minikube|registry>" >&2
  exit 2
}

case "$TARGET" in
  kind)
    for name in "${NAMES[@]}"; do
      ref="${IMAGE_PREFIX}/${name}:${IMAGE_TAG}"
      echo "==> kind load docker-image $ref --name $KIND_CLUSTER"
      kind load docker-image "$ref" --name "$KIND_CLUSTER"
    done
    echo
    echo "Loaded. Install with the default image values:"
    echo "  helm install sysops charts/sysops-d -n sysops-d --create-namespace --set global.image.tag=${IMAGE_TAG}"
    ;;
  minikube)
    for name in "${NAMES[@]}"; do
      ref="${IMAGE_PREFIX}/${name}:${IMAGE_TAG}"
      echo "==> minikube image load $ref"
      minikube image load "$ref"
    done
    echo
    echo "Loaded. Install with the default image values:"
    echo "  helm install sysops charts/sysops-d -n sysops-d --create-namespace --set global.image.tag=${IMAGE_TAG}"
    ;;
  registry)
    for name in "${NAMES[@]}"; do
      src="${IMAGE_PREFIX}/${name}:${IMAGE_TAG}"
      dst="${REGISTRY}/${IMAGE_PREFIX}/${name}:${PUSH_TAG}"
      echo "==> docker tag $src $dst && docker push $dst"
      docker tag "$src" "$dst"
      docker push "$dst"
    done
    echo
    echo "Pushed. Install pointing the chart at the registry and the fresh tag:"
    echo "  helm install sysops charts/sysops-d -n sysops-d --create-namespace \\"
    echo "    --set global.image.registry=${REGISTRY} --set global.image.tag=${PUSH_TAG}"
    ;;
  *)
    usage
    ;;
esac
