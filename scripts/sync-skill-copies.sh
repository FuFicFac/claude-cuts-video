#!/usr/bin/env bash
# Push this repo's skill to every non-canonical copy on this machine.
#
# THIS REPO IS CANONICAL. Edit skills/watch/ here, run this, commit, push.
#
# Copies kept in sync:
#   ~/.claude/skills/watch                  -> symlink to this repo (nothing to do)
#   D Second Brain/Skills/claude-cuts-video -> flat copy (SKILL.md + scripts/ + docs/)
#   D Second Brain/Skills/watch             -> flat copy, same layout
#
# The flat copies use a different layout than the repo (docs/ sits beside
# SKILL.md instead of at the root), so this is a mapped copy, not a mirror.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$REPO/skills/watch"
DROPBOX="$HOME/Library/CloudStorage/Dropbox/D Second Brain/Skills"

TARGETS=(
  "$DROPBOX/claude-cuts-video"
  "$DROPBOX/watch"
)

[ -f "$SRC/SKILL.md" ] || { echo "no SKILL.md under $SRC" >&2; exit 1; }

for T in "${TARGETS[@]}"; do
  if [ ! -d "$T" ]; then
    echo "skip (missing): $T"
    continue
  fi
  echo "syncing -> $T"
  mkdir -p "$T/scripts" "$T/references" "$T/docs"
  cp "$SRC/SKILL.md" "$T/SKILL.md"
  rsync -a --delete --exclude '__pycache__' "$SRC/scripts/" "$T/scripts/"
  rsync -a --delete "$SRC/references/" "$T/references/"
  cp "$REPO/docs/"*.md "$T/docs/"
  cat > "$T/DO-NOT-EDIT-HERE.txt" <<EOF
SYNCED COPY — do not edit here.
Canonical source: $REPO (github.com/FuFicFac/claude-cuts-video)
Edit there, run scripts/sync-skill-copies.sh, commit, push.
EOF
done

echo
echo "verifying…"
FAIL=0
for T in "${TARGETS[@]}"; do
  [ -d "$T" ] || continue
  diff -q "$SRC/SKILL.md" "$T/SKILL.md" >/dev/null || { echo "DRIFT: $T/SKILL.md"; FAIL=1; }
  diff -rq --exclude '__pycache__' "$SRC/scripts" "$T/scripts" >/dev/null || { echo "DRIFT: $T/scripts"; FAIL=1; }
done
[ "$FAIL" -eq 0 ] && echo "all copies identical to $SRC"
exit "$FAIL"
