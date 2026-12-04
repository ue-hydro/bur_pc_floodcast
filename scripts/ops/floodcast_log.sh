#!/bin/bash
# Follow the Floodcast server loop log in colour, with clear sections per forecast and per step.
# Reconnects by itself; Ctrl-C twice to stop.
#   scripts/ops/floodcast_log.sh          # noise hidden (HDF5 diagnostics, download progress bars, retry chatter)
#   scripts/ops/floodcast_log.sh -a       # show everything
#   scripts/ops/floodcast_log.sh -n 200   # start with the last 200 lines (default 40)
#   some_command | scripts/ops/floodcast_log.sh --stdin   # colour any log text
ALL=0; N=40
while [ $# -gt 0 ]; do case "$1" in -a) ALL=1;; -n) N="$2"; shift;; --stdin) STDIN=1;; esac; shift; done
HOST=dcosta@khromeleque.uevora.pt; PORT=4242; LOG=/data/dcosta/floodcast/tmp/loop.log

colour() {
  awk -v all="$ALL" '
  BEGIN { E = sprintf("%c", 27); R = E "[0m"; B = E "[1m"; D = E "[2m"
          RED = E "[31m"; GRN = E "[32m"; YEL = E "[33m"; BLU = E "[34m"; MAG = E "[35m"; CYN = E "[36m"; GRY = E "[90m"
          W = 78; line = ""; for (i = 0; i < W; i++) line = line "═"; thin = ""; for (i = 0; i < W; i++) thin = thin "─" }
  {
    s = $0; gsub(/\r/, "", s)
    # noise
    if (!all && (s ~ /HDF5-DIAG|^ *#[0-9]+: |^ *(major|minor): |<multiple>:|multiurl\.retry: Retrying|multiurl\.base: Downloading|^ *$|^By downloading data from the ECMWF/)) next
    # timestamp -> HH:MM:SS
    ts = ""
    if (match(s, /^[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}(,[0-9]+)? ?/)) {
      ts = substr(s, 12, 8); s = substr(s, RLENGTH + 1) }
    lvl = ""
    if (match(s, /^(INFO|WARNING|ERROR|CRITICAL|DEBUG) /)) { lvl = substr(s, 1, RLENGTH - 1); s = substr(s, RLENGTH + 1) }
    src = ""
    if (match(s, /^floodcast\.[A-Za-z_.]+: /)) { src = substr(s, 1, RLENGTH - 2); s = substr(s, RLENGTH + 1) }
    else if (match(s, /^[a-z][A-Za-z_.]+: /) && s !~ /^https?:/) { src = substr(s, 1, RLENGTH - 2); s = substr(s, RLENGTH + 1) }
    sub(/^floodcast\.(operational\.)?/, "", src)
    t = (ts != "" ? GRY ts R " " : "")
    # identical message again (gauge / retry spam): count instead of printing
    key = lvl "|" src "|" s
    if (key == last && s !~ /\[[#.]+\]/) { rep++; next }
    if (rep > 0) { printf "%s         ↳ same message %d more time%s%s\n", GRY, rep, (rep > 1 ? "s" : ""), R; rep = 0 }
    last = key
    # long run commands -> what runs where
    if (s ~ /^run summa: /) { m = s; sub(/.*\/(run|work)\//, "", m); sub(/\/settings\/.*/, "", m); s = "run summa · " m }
    if (s ~ /^run fluxos: /) { m = s; sub(/\/modset\.json.*/, "", m); sub(/.*\//, "", m); s = "run fluxos · " m }

    if (s ~ /NEW FORECAST/) {
      printf "\n%s%s%s\n%s%s  ★ %s%s\n%s%s%s\n", MAG B, line, R, t, MAG B, s, R, MAG B, line, R; fflush(); next }
    if (s ~ /^----.*----$/) {            # run_cycle.sh / manual markers
      printf "\n%s%s %s%s\n", t, MAG B, s, R; fflush(); next }
    if (s ~ /^=+$/) next                 # progress separators: replaced by our own
    if (s ~ /^> [0-9]+\/[0-9]+ /) {      # step start
      sub(/^> /, "", s); printf "\n%s%s%s\n%s%s▶ STEP %s%s\n", CYN, thin, R, t, CYN B, s, R; fflush(); next }
    if (s ~ /^< [0-9]+\/[0-9]+ .*DONE/) {
      sub(/^< /, "", s); printf "%s%s✔ %s%s\n", t, GRN B, s, R; fflush(); next }
    if (s ~ /^ +[0-9]+\/[0-9]+ .*\[[#.]+\]/) {   # progress bar: colour the bar, show 0/25/50/75/100 % only
      pct = ""; if (match(s, /[0-9]+%/)) pct = substr(s, RSTART, RLENGTH - 1) + 0
      if (!all && pct != "" && pct % 25 != 0 && pct != 100) next
      gsub(/#/, "█", s); gsub(/\.\]/, "·]", s); while (s ~ /\.·/) gsub(/\.·/, "··", s)
      printf "%s   %s%s%s\n", t, BLU, s, R; fflush(); next }

    tag = (src != "" ? D "[" src "] " R : "")
    col = ""
    if (lvl == "ERROR" || lvl == "CRITICAL" || s ~ /Traceback|FAILED|[Ee]rror:|Exception/) col = RED B
    else if (lvl == "WARNING") col = YEL
    else if (s ~ /chain finished|complete \(|uploaded to|DONE|published/) col = GRN B
    else if (s ~ /^cycle .* -> /) col = MAG
    else if (s ~ /idle until|checked ECMWF|not published yet/) col = GRY
    else if (src ~ /gauges/ || s ~ /APA gauge/) col = CYN
    else if (s ~ /^run (summa|fluxos)/) col = D
    printf "%s%s%s%s%s\n", t, (lvl == "WARNING" ? YEL "⚠ " R : (col == RED B ? RED B "✖ " R : "")), tag, col, s R; fflush()
  }'
}

[ "$STDIN" = 1 ] && { colour; exit; }
trap '' INT
while true; do
  ( trap - INT; ssh -p $PORT -o ServerAliveInterval=15 -o ServerAliveCountMax=3 -o ConnectTimeout=10 "$HOST" "tail -n $N -F $LOG" 2>/dev/null | colour )
  rc=$?
  [ $rc -eq 130 ] && { stop=$((${stop:-0}+1)); [ $stop -ge 2 ] && break; } || stop=0
  printf '\033[33m%s connection lost (code %s), retrying in 10 s… (Ctrl-C twice to stop)\033[0m\n' "$(date '+%H:%M:%S')" "$rc"
  sleep 10 || break
done
