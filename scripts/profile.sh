#!/usr/bin/env sh
# Profile the production stack (run on the Docker host, from the repository root,
# while `docker compose -f docker-compose.prod.yml up -d` is running):
#
#     sh scripts/profile.sh
#
# Produces:
#   reports/profiling-latency.md    TTFT / tokens per second per question (scripts/profile_latency.py)
#   reports/profiling-resources.csv docker stats samples every 2 s during the run
#   reports/profiling-hardware.txt  CPU / RAM of the machine
# and prints the peak memory / CPU of each container.
set -e
COMPOSE="docker compose -f docker-compose.prod.yml"
mkdir -p reports

{ echo "== CPU"; lscpu 2>/dev/null | grep -E "Model name|^CPU\(s\)|Thread|Core" || true
  echo "== Memory"; free -h 2>/dev/null || true
  echo "== GPU"; (nvidia-smi --query-gpu=name,memory.total --format=csv 2>/dev/null) || echo "no NVIDIA GPU (CPU-only inference)"
} > reports/profiling-hardware.txt

echo "timestamp,container,cpu_percent,mem_usage" > reports/profiling-resources.csv
( while true; do
    docker stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}}" \
      | sed "s/^/$(date +%H:%M:%S),/" >> reports/profiling-resources.csv
    sleep 2
  done ) &
SAMPLER=$!
# "|| true": the sampler is normally already stopped below; a failing kill must not fail the script.
trap 'kill $SAMPLER 2>/dev/null || true' EXIT

# The script is called profile_latency.py (not profile.py): a file named profile.py in scripts/
# would shadow the standard-library module "profile" that torch imports (via cProfile).
$COMPOSE exec -T app python scripts/profile_latency.py > reports/profiling-latency.md

kill $SAMPLER 2>/dev/null || true
echo
cat reports/profiling-latency.md
echo
echo "Peak usage per container (from docker stats):"
# LC_ALL=C: with a comma-decimal locale (e.g. el_GR) awk would read "3.173GiB" as 3.
LC_ALL=C awk -F, 'NR > 1 {
    cpu = $3; sub(/%/, "", cpu)
    split($4, m, " / "); mem = m[1]
    val = mem; unit = mem; gsub(/[0-9.]/, "", unit); sub(/[A-Za-z]+/, "", val)
    mib = (unit ~ /^G/) ? val * 1024 : (unit ~ /^K/) ? val / 1024 : val
    if (cpu + 0 > maxcpu[$2]) maxcpu[$2] = cpu + 0
    if (mib + 0 > maxmem[$2]) maxmem[$2] = mib + 0
  } END { for (c in maxmem) printf "  %-28s peak CPU %6.1f%%   peak memory %7.0f MiB\n", c, maxcpu[c], maxmem[c] }' \
  reports/profiling-resources.csv
exit 0
