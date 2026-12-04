#!/usr/bin/env sh
# Profile the production stack (run on the Docker host, from the repository root,
# while `docker compose -f docker-compose.prod.yml up -d` is running):
#
#     sh scripts/profile.sh
#
# Produces:
#   reports/profiling-latency.md    TTFT / tokens per second per question (scripts/profile.py)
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
trap 'kill $SAMPLER 2>/dev/null' EXIT

# -P: do not put scripts/ first on sys.path, otherwise scripts/profile.py shadows the standard
# library module "profile" (imported by torch via cProfile) and the embedding model fails to load.
$COMPOSE exec -T app python -P scripts/profile.py > reports/profiling-latency.md

kill $SAMPLER 2>/dev/null || true
echo
cat reports/profiling-latency.md
echo
echo "Peak usage per container (from docker stats):"
awk -F, 'NR > 1 {
    cpu = $3; sub(/%/, "", cpu)
    split($4, m, " / "); mem = m[1]
    val = mem; unit = mem; gsub(/[0-9.]/, "", unit); sub(/[A-Za-z]+/, "", val)
    mib = (unit ~ /^G/) ? val * 1024 : (unit ~ /^K/) ? val / 1024 : val
    if (cpu + 0 > maxcpu[$2]) maxcpu[$2] = cpu + 0
    if (mib + 0 > maxmem[$2]) maxmem[$2] = mib + 0
  } END { for (c in maxmem) printf "  %-28s peak CPU %6.1f%%   peak memory %7.0f MiB\n", c, maxcpu[c], maxmem[c] }' \
  reports/profiling-resources.csv
