#!/bin/bash
# push-release: build current HEAD into an OTA bundle and upload it to the portal.
#
# Usage (bash/zsh/sh - or run directly from fish with ./tools/push-release.sh):
#   NSL_USER_TOKEN="<token>" NSL_ORG_ID="<org-id>" ./tools/push-release.sh [--channel stable] [--notes "..."] [--version X]
#
# Fleet OTA (every controller in every org, operator key only):
#   NSL_OPERATOR_KEY="<key>" ./tools/push-release.sh --fleet [--channel stable] [--notes "..."] [--version X] [--no-update-now]
#
# The portal signs the bundle automatically (NSL_RELEASE_PRIVATE_KEY on the host).
# Then: portal -> Remote control -> select controller -> Update now.
# With --fleet the script queues update_now on all online controllers itself.
set -euo pipefail

PORTAL="${PORTAL_URL:-https://nsldisplays.com}"
CHANNEL="stable"
NOTES=""
VERSION=""
ALLOW_DIRTY=0
FLEET=0
UPDATE_NOW=1

while [ $# -gt 0 ]; do
  case "$1" in
    --channel) CHANNEL="${2:?}"; shift 2;;
    --notes) NOTES="${2:?}"; shift 2;;
    --version) VERSION="${2:?}"; shift 2;;
    --allow-dirty) ALLOW_DIRTY=1; shift;;
    --fleet) FLEET=1; shift;;
    --no-update-now) UPDATE_NOW=0; shift;;
    -h|--help) sed -n '1,9p' "$0"; exit 0;;
    *) echo "unknown flag: $1" >&2; exit 1;;
  esac
done

if [ "$FLEET" -eq 1 ]; then
  : "${NSL_OPERATOR_KEY:?set NSL_OPERATOR_KEY (portal host NSL_OPERATOR_API_KEY value)}"
else
  : "${NSL_USER_TOKEN:?set NSL_USER_TOKEN (portal sign-in token)}"
  : "${NSL_ORG_ID:?set NSL_ORG_ID (organisation id)}"
fi

cd "$(dirname "$0")/.."
HEAD_SHA="$(git rev-parse --short HEAD)"
if [ -z "$VERSION" ]; then
  VERSION="$(date +%Y.%m.%d)-$HEAD_SHA"
fi
if ! git diff --quiet HEAD -- . ':!tfl-ibus-announcements'; then
  if [ "$ALLOW_DIRTY" -eq 1 ]; then
    echo "WARNING: working tree has uncommitted changes (release still builds from HEAD)" >&2
  else
    echo "ERROR: working tree has uncommitted changes." >&2
    echo "The bundle is built from HEAD (git archive), so uncommitted work would NOT ship," >&2
    echo "yet the new version string would make the Pi report up-to-date. Commit first" >&2
    echo "or re-run with --allow-dirty." >&2
    exit 1
  fi
fi
# Warn if HEAD is not pushed: the "git pull shows new stuff" confusion usually
# means the release was built from a stale checkout.
if git rev-parse --abbrev-ref --symbolic-full-name @{u} >/dev/null 2>&1; then
  AHEAD="$(git rev-list --count @{u}..HEAD 2>/dev/null || echo 0)"
  BEHIND="$(git rev-list --count HEAD..@{u} 2>/dev/null || echo 0)"
  [ "$BEHIND" -gt 0 ] 2>/dev/null && echo "WARNING: HEAD is $BEHIND commit(s) behind its upstream - git pull first? (release builds from local HEAD=$HEAD_SHA)" >&2 || true
  [ "$AHEAD" -gt 0 ] 2>/dev/null && echo "NOTE: HEAD is $AHEAD commit(s) ahead of upstream (unpushed work ships in this bundle)" >&2 || true
fi

BUNDLE="/tmp/nsl-release-${VERSION}.tar.gz"
git archive --format=tar.gz HEAD -o "$BUNDLE"
echo "built $BUNDLE ($(du -h "$BUNDLE" | cut -f1)) from $HEAD_SHA"

if [ "$FLEET" -eq 1 ]; then
  echo "uploading fleet release $VERSION ($CHANNEL) ..."
  curl -s -X POST "$PORTAL/api/admin/releases/fleet" \
    -H "Authorization: Bearer $NSL_OPERATOR_KEY" \
    -F version="$VERSION" -F channel="$CHANNEL" \
    -F notes="${NOTES:-fleet $HEAD_SHA}" \
    -F file="@$BUNDLE"
  echo
  if [ "$UPDATE_NOW" -eq 1 ]; then
    echo "queuing update_now on all online $CHANNEL controllers ..."
    curl -s -X POST "$PORTAL/api/admin/fleet/update-now" \
      -H "Authorization: Bearer $NSL_OPERATOR_KEY" \
      -H "Content-Type: application/json" \
      -d "{\"channel\":\"$CHANNEL\",\"version\":\"$VERSION\"}"
    echo
  else
    echo "skipped fleet update-now (--no-update-now)"
  fi
  echo "done: buses poll every ~10 s when online"
  exit 0
fi

curl -s -X POST "$PORTAL/api/admin/releases" \
  -H "Authorization: Bearer $NSL_USER_TOKEN" \
  -F organisation_id="$NSL_ORG_ID" -F version="$VERSION" -F channel="$CHANNEL" \
  -F notes="${NOTES:-$HEAD_SHA}" \
  -F file="@$BUNDLE"
echo
echo "done: portal -> Remote control -> Update now (bus polls every ~10 s when online)"
