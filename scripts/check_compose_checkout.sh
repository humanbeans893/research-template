#!/usr/bin/env bash
# Compose scopes resources by project name, which can be shared by checkouts.
set -euo pipefail

service=$1
action=${2:-check}
container_ids=$(docker compose ps --all --quiet "$service")
for id in $container_ids; do
    source_dir=$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/workspace"}}{{.Source}}{{end}}{{end}}' "$id")
    if [[ ! "$source_dir" -ef . ]]; then
        echo "Compose container $id mounts $source_dir at /workspace. Current checkout: $(pwd -P)." >&2
        echo "Set a different COMPOSE_PROJECT_NAME in this checkout's .env." >&2
        exit 1
    fi
done

[[ "$action" != check ]] || exit 0
if [[ -f .git ]]; then
    common_dir=$(git rev-parse --path-format=absolute --git-common-dir)
    configured_dir=$(docker compose config --environment | sed -n 's/^HOST_GIT_COMMON_DIR=//p')
    if [[ "$configured_dir" != "$common_dir" ]]; then
        echo "This linked worktree needs HOST_GIT_COMMON_DIR=$common_dir in its .env." >&2
        exit 1
    fi
fi

running_ids=$(docker compose ps --status running --quiet "$service")
if [[ "$action" == up || -z "$running_ids" ]]; then
    docker compose up -d
else
    config_hash=$(docker compose config --hash "$service")
    for id in $running_ids; do
        active_hash=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.config-hash"}}' "$id")
        if [[ "$config_hash" != "$service $active_hash" ]]; then
            echo "Compose settings have changed. After active jobs finish, run make up." >&2
            exit 1
        fi
    done
fi

if [[ -f .git ]] && ! docker compose exec -T "$service" git -C /workspace rev-parse --git-dir >/dev/null; then
    echo "Git cannot read the worktree metadata. Check HOST_GIT_COMMON_DIR in .env." >&2
    exit 1
fi
