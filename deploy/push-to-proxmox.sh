#!/bin/sh
# Copies the committed code to the panel-directory container on Proxmox (CT 108),
# rebuilds the image there and restarts the app. Saved panels in data/ are never touched.
#
#   sh deploy/push-to-proxmox.sh
#   PANEL_HOST=root@192.168.3.50 sh deploy/push-to-proxmox.sh    (another machine)
set -eu

HOST="${PANEL_HOST:-root@192.168.3.34}"
DIR=/opt/panel-directory
cd "$(dirname "$0")/.."

commit=$(git rev-parse --short HEAD)
[ -z "$(git status --porcelain)" ] || echo "Note: uncommitted changes are not deployed."
echo "Deploying $commit to $HOST ..."

# The archive is unpacked beside the live code first, so a dropped connection changes nothing.
git archive --format=tar HEAD | ssh -o BatchMode=yes -o ConnectTimeout=8 "$HOST" "
  set -e
  rm -rf $DIR.new
  mkdir -p $DIR/data $DIR.new
  tar --no-same-owner -xf - -C $DIR.new
  test -f $DIR.new/compose.yaml
  find $DIR -mindepth 1 -maxdepth 1 ! -name data -exec rm -rf {} +
  cp -a $DIR.new/. $DIR/
  rm -rf $DIR.new
  echo $commit > $DIR/.deployed-commit
  chown 10001:10001 $DIR/data
  cd $DIR
  docker compose up -d --build --wait --wait-timeout 90
  docker image prune -f > /dev/null
"
echo "Running $commit at http://${HOST#*@}:8080"
