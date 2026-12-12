#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

k() { kubectl --context=lab4 -n notes "$@"; }

# Build directly in the Docker daemon of this single-node profile.
docker_env=$(minikube -p lab4 docker-env --shell bash)
(
  eval "$docker_env"
  docker build -t notes-api:1.0.0 .
  docker image inspect notes-api:1.0.0 --format '{{.Id}}'
)
kubectl --context=lab4 create namespace notes --dry-run=client -o yaml |
  kubectl --context=lab4 apply -f -

# Reuse the password of the existing PostgreSQL volume on subsequent runs.
secret=$(k get secret db-password --ignore-not-found -o name)
if [[ -z "$secret" ]]; then
  claim=$(k get pvc pgdata-db-0 --ignore-not-found -o name)
  if [[ -n "$claim" ]]; then
    echo "Restore secret db-password for the existing database before deploying." >&2
    exit 1
  fi
  openssl rand -hex 24 | tr -d '\n' | k create secret generic db-password --from-file=password=/dev/stdin
fi

existing=$(k get deployment app --ignore-not-found -o name)
k apply -k k8s
# Pick up a rebuilt image with the same local tag.
if [[ -n "$existing" ]]; then
  k rollout restart deployment/app
fi
for resource in statefulset/db deployment/app deployment/nginx; do
  k rollout status "$resource" --timeout=900s
done
url="http://$(minikube -p lab4 ip):30080"
curl --noproxy '*' -fsS --retry 10 --retry-all-errors --retry-delay 2 --max-time 8 "$url/health"
printf '\n%s/\n' "$url"
