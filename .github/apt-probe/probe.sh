#!/bin/bash
# Temporary measurement for the whisper job's apt step (removed before the pull request).
# A: the old step (plain apt, Retries=3), download only, 300 s cap.
# C: scripts/ci_apt.py with a local mirror that trickles packages put first in the list.
# B: the new step as in ci.yml (ci_apt.py, install --no-download, espeak-ng --version), 600 s cap.
set -u
host=$(awk 'NR==1{print $1}' /etc/apt/apt-mirrors.txt)
echo "PROBE runner mirror: $host ($(wc -c < /etc/apt/apt-mirrors.txt) B)"
apt-config dump | grep -iE '^Acquire::(Retries|http::Timeout|https::Timeout) '
sudo cp /etc/apt/apt-mirrors.txt /tmp/apt-mirrors.orig
reset() {
  sudo apt-get clean -q
  sudo rm -rf /var/lib/apt/lists/*
  sudo cp /tmp/apt-mirrors.orig /etc/apt/apt-mirrors.txt
}
t=$(date +%s)
timeout 300 bash -c 'sudo apt-get update -q -o Acquire::Retries=3 && sudo apt-get install -q -y --no-install-recommends --download-only espeak-ng' > /tmp/a.log 2>&1
a=$?
echo "PROBE A old-step exit=$a secs=$(( $(date +%s) - t )) debs=$(ls /var/cache/apt/archives/*.deb 2>/dev/null | wc -l) ign=$(grep -c '^Ign:' /tmp/a.log)"
reset
python3 .github/apt-probe/slow_mirror.py 8765 '/pool/' 2> /tmp/slow.log &
sleep 1
{ printf 'http://127.0.0.1:8765/ubuntu/\tpriority:0\n'; cat /tmp/apt-mirrors.orig; } | sudo tee /etc/apt/apt-mirrors.txt > /dev/null
t=$(date +%s)
timeout 600 sudo python3 scripts/ci_apt.py espeak-ng > /tmp/c.log 2>&1
c=$?
echo "PROBE C slow-first exit=$c secs=$(( $(date +%s) - t )) debs=$(ls /var/cache/apt/archives/*.deb 2>/dev/null | wc -l) struck=$(grep -c 'struck from' /tmp/c.log) left=$(wc -l < /etc/apt/apt-mirrors.txt) slow_requests=$(grep -c '^slow:' /tmp/slow.log)"
grep '^ci_apt:' /tmp/c.log
reset
t=$(date +%s)
timeout 600 bash -c 'sudo python3 scripts/ci_apt.py espeak-ng && sudo apt-get install -y --no-install-recommends espeak-ng --no-download && espeak-ng --version' > /tmp/b.log 2>&1
b=$?
echo "PROBE B new-step exit=$b secs=$(( $(date +%s) - t )) struck=$(grep -c 'struck from' /tmp/b.log) version=$(grep -c 'eSpeak NG text-to-speech' /tmp/b.log)"
grep '^ci_apt:' /tmp/b.log
for f in a c b; do echo "::group::log $f"; cat /tmp/$f.log; echo "::endgroup::"; done
