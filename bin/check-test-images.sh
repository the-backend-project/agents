#!/usr/bin/env bash
# Checks that the images the scripts bin/start-*.sh pin, in their lines image=..., are the images that the Java kit's
# startup hook keeps in its cache, in the list images='...' of docker-sbx/java/java.yaml, one to a line. Fails for an
# image of a script that the list doesn't have, as a sandbox would then pull it at every start of the database, and for
# an image of the list that no script pins, which the cache would keep for nothing.
#
#   bin/check-test-images.sh
#
# The workflow Check the test databases' images runs it on the pull requests that change the scripts or the kit.
set -euo pipefail

dir=$(cd "$(dirname "$0")/.." && pwd)
kit=$dir/docker-sbx/java/java.yaml

scripts=$(grep -ho '^image=.*' "$dir"/bin/start-*.sh | sed 's/^image=//' | sort -u)
listed=$(awk '
  /^ *images='"'"'$/ { inside = 1; found++; next }
  inside && /^ *'"'"'$/ { inside = 0; next }
  inside { gsub(/^ +| +$/, ""); if ($0 != "") print }
  END { exit found == 1 ? 0 : 1 }
' "$kit" | sort -u) || {
  echo "$kit must have one list images='...', with one image to a line." >&2
  exit 1
}
if [ -z "$scripts" ]; then
  echo "No line image=... in $dir/bin/start-*.sh" >&2
  exit 1
fi

failed=false
error() {
  echo "::error file=docker-sbx/java/java.yaml::$1"
  failed=true
}
for image in $(comm -23 <(echo "$scripts") <(echo "$listed")); do
  error "$image, which bin/start-*.sh pins, isn't in the list images of the startup hook"
done
for image in $(comm -13 <(echo "$scripts") <(echo "$listed")); do
  error "$image, in the list images of the startup hook, isn't pinned by bin/start-*.sh"
done
if $failed; then
  echo "Change a digest in bin/start-*.sh and in the list images of docker-sbx/java/java.yaml together." >&2
  exit 1
fi
echo "The list images of docker-sbx/java/java.yaml has the images of bin/start-*.sh:"
echo "$scripts" | sed 's/^/  /'
