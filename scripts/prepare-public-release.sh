#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_ROOT=""
SOURCE_REF=""
PUBLIC_REPO=""
BRANCH=""
STAGE=""

cleanup() {
  [[ -z "$STAGE" ]] || rm -rf -- "$STAGE"
}
trap cleanup EXIT

fail() {
  printf 'prepare_failed code=%s\n' "$1" >&2
  exit 1
}

usage() {
  printf 'Usage: %s --source-root PATH --source-ref REF --public-repo PATH --branch NAME\n' "${0##*/}" >&2
  exit 2
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --source-root) SOURCE_ROOT="${2:-}"; shift 2 ;;
    --source-ref) SOURCE_REF="${2:-}"; shift 2 ;;
    --public-repo) PUBLIC_REPO="${2:-}"; shift 2 ;;
    --branch) BRANCH="${2:-}"; shift 2 ;;
    *) usage ;;
  esac
done

[[ -n "$SOURCE_ROOT" && -n "$SOURCE_REF" && -n "$PUBLIC_REPO" && -n "$BRANCH" ]] || usage
SOURCE_ROOT="$(cd -- "$SOURCE_ROOT" && pwd -P)" || fail invalid_source_root
PUBLIC_REPO="$(cd -- "$PUBLIC_REPO" && pwd -P)" || fail invalid_public_repo
git -C "$PUBLIC_REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail invalid_public_repo
git check-ref-format --branch "$BRANCH" >/dev/null 2>&1 || fail invalid_branch
checkout_status="$(git -C "$PUBLIC_REPO" status --porcelain --untracked-files=all --ignored)" || fail public_status_failed
[[ -z "$checkout_status" ]] || fail dirty_public_repo
git -C "$PUBLIC_REPO" show-ref --verify --quiet "refs/heads/$BRANCH" && fail branch_exists

STAGE="$(mktemp -d)"
python3 "$SCRIPT_DIR/export_public_repo.py" \
  --source-root "$SOURCE_ROOT" \
  --source-ref "$SOURCE_REF" \
  --output-dir "$STAGE/tree" || fail export_failed

if git -C "$PUBLIC_REPO" rev-parse --verify --quiet refs/heads/main >/dev/null; then
  [[ "$BRANCH" != main ]] || fail protected_main
  git -C "$PUBLIC_REPO" checkout main >/dev/null 2>&1 || fail main_checkout_failed
  git -C "$PUBLIC_REPO" checkout -b "$BRANCH" main >/dev/null 2>&1 || fail branch_create_failed
else
  [[ "$BRANCH" == main ]] || fail bootstrap_requires_main
  git -C "$PUBLIC_REPO" checkout --orphan main >/dev/null 2>&1 || fail branch_create_failed
fi
git -C "$PUBLIC_REPO" rm -r --ignore-unmatch -- . >/dev/null || fail public_tree_removal_failed
cp -a "$STAGE/tree/." "$PUBLIC_REPO/"
printf 'prepared branch=%s files=%s\n' "$BRANCH" "$(find "$STAGE/tree" -type f | wc -l | tr -d '[:space:]')"
