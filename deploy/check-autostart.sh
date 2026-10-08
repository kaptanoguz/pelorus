#!/usr/bin/env bash
# Is this machine set up to bring Pelorus back by itself after a power cut? Run on the ship server, from deploy/.
#   ./check-autostart.sh          (read-only: only reports)
set -u
cd "$(dirname "$0")"
ok=0
say() { printf '%-9s %s\n' "$1" "$2"; }

if command -v systemctl >/dev/null 2>&1; then
  if [ "$(systemctl is-enabled docker 2>/dev/null)" = "enabled" ]; then
    say OK "Docker starts at boot"
  else
    say FIX "Docker does not start at boot:  sudo systemctl enable docker"; ok=1
  fi
else
  say CHECK "no systemd here; make sure the Docker service starts at boot"
fi

for s in backend frontend caddy; do
  cid=$(docker compose ps -q "$s" 2>/dev/null)
  if [ -z "$cid" ]; then say FIX "$s is not created:  docker compose up -d"; ok=1; continue; fi
  policy=$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$cid" 2>/dev/null)
  if [ "$policy" = "always" ]; then say OK "$s restarts by itself"; else
    say FIX "$s restart policy is '$policy':  docker compose up -d"; ok=1; fi
done

say CHECK "BIOS/UEFI: set 'Restore on AC power loss' (or 'After power failure') to Power On, or the PC stays off after a cut"
say CHECK "Only if you do not need a login to see Pelorus: the server needs no one to log in; clients just open https://<host>"
exit $ok
