#!/usr/bin/env bash
# Publish to webblaze.io (GitHub Pages serves docs/ on main). Only the folders you name are copied, committed and pushed:
# this repo is PUBLIC and shared, so nothing else lying around in it may go out with a deploy.
# Usage: bash deploy.sh "commit message" <slug> [slug ...]   one or more client sites/previews (public/<slug>/)
#        bash deploy.sh "commit message" --site              homepage, /terms, /privacy, 404 (runs the Next build)
set -euo pipefail
cd "${WB:-$HOME/webblaze}"
usage(){ sed -n '4,5p' sitegen/deploy.sh; exit 2; }
[ $# -ge 2 ] || usage
MSG=$1; shift; PATHS=()

git fetch -q origin main
[ "$(git rev-list --count HEAD..origin/main)" = 0 ] || { echo "STOP: GitHub has newer commits. Pull them first."; exit 1; }

if [ "$1" = --site ]; then
  [ $# = 1 ] || usage
  npm run build >/tmp/wb_build.log 2>&1 || { tail -20 /tmp/wb_build.log; echo "STOP: build failed"; exit 1; }
  # client sites and previews go out by name only, so skip every public/ folder that is a site of its own
  EX=()
  for d in public/*/; do n=$(basename "$d")
    case $n in privacy|terms|new) ;; *) if [ -f "$d/index.html" ] || [ -z "$(git ls-files "$d" | head -1)" ]; then EX+=(--exclude="/$n/"); fi;; esac
  done
  LIST=$(mktemp); rsync -rc --exclude=.DS_Store --out-format='%n' "${EX[@]}" out/ docs/ | grep -v '/$' | sed 's#^#docs/#' >"$LIST" || true
  while IFS= read -r f; do PATHS+=("$f"); done <"$LIST"
  for f in $(git ls-files -mo --exclude-standard -- public/index.html public/privacy public/terms public/new src); do PATHS+=("$f"); done
else
  for s in "$@"; do
    [[ $s =~ ^[A-Za-z0-9_-]+$ ]] && [ -f "public/$s/index.html" ] || { echo "STOP: no public/$s/index.html"; exit 1; }
  done
  for s in "$@"; do rsync -a --exclude=.DS_Store "public/$s/" "docs/$s/"; PATHS+=("public/$s" "docs/$s"); done
fi

[ ${#PATHS[@]} -gt 0 ] || { echo "Nothing to publish."; exit 0; }
git add -- "${PATHS[@]}"
if git diff --cached --quiet -- "${PATHS[@]}"; then echo "Nothing to publish."; exit 0; fi
git commit -q -m "$MSG" -- "${PATHS[@]}"
git show --stat --format='%h %s' HEAD | tail -15
git push -q origin HEAD:main && echo "PUSHED (live in a few minutes)"
