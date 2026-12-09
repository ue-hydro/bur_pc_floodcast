#!/bin/bash
# CPU backup of scenario.sbatch: one floodcast scenario at 2 m (4.06 M cells) on one whole CPU node
# (128 cores: 4 MPI ranks x 32 OpenMP threads, the fastest layout measured on these grids).
# The loop submits it ONLY while every GPU node is out of service ([hydraulics.remote] cpu_backup):
#   sbatch -A <cpu account> -J fc2m_<scen> --export=ALL,CYCLE=<YYYYMMDDHH>,SCEN=<p10|p50|p90> scenario_cpu.sbatch
# Expected ~40-75 min per scenario, i.e. ~85-160 core-h (the node is billed whole).
#SBATCH -p normal-x86
#SBATCH -N 1
#SBATCH --exclusive
#SBATCH --ntasks=4
#SBATCH --cpus-per-task=32
#SBATCH -t 01:30:00
#SBATCH -o logs/%x_%j.out
set -uo pipefail
ROOT=${FC2M_ROOT:-$SLURM_SUBMIT_DIR}             # the driver submits from the runs folder
CPU=${FLUXOS_CPU_BIN:-$ROOT/bin/fluxos_mpi}    # FLUXOS CPU build (OpenMP + MPI), same source as the GPU one
C=$ROOT/cycles/$CYCLE/$SCEN; RUN=$ROOT/run_$SLURM_JOB_ID; mkdir -p "$RUN"
W=${TMPDIR:-/tmp}/fc2m_$SLURM_JOB_ID; mkdir -p "$W/out" || exit 1     # raw snapshots on the node's own disk
trap 'rm -rf "$W"' EXIT
module purge
module load foss/2023a CUDA/12.1.1 Armadillo/12.6.2-foss-2023a HDF5/1.14.0-gompi-2023a \
            Python/3.11.3-GCCcore-12.3.0 SciPy-bundle/2023.07-gfbf-2023a
export OMP_NUM_THREADS=32 OMP_PROC_BIND=close OMP_PLACES=cores
cp "$C"/{modset.json,inflow.fluxos,tide_level.csv} "$W"/; ln -s "$ROOT/grid/dem.asc" "$W/dem.asc"
cd "$W"; t0=$(date +%s)
timeout 5100 srun -n 4 -c 32 --cpu-bind=cores "$CPU" modset.json > run.log 2>&1
st=$?; t1=$(date +%s)
cp run.log "$C/run.log"; [ -f out/water_level_bc_balance.csv ] && cp out/water_level_bc_balance.csv "$C"/
echo "$SCEN cycle=$CYCLE backend=cpu exit=$st wall_s=$((t1-t0)) $(grep INFLOW run.log | tail -1) | $(grep Performance run.log | tail -1)" | tee "$RUN/summary.txt"
if [ $st -eq 0 ] && grep -q "Simulation complete" run.log; then
  p=$(python3 "$ROOT/products.py" "$W/out" "$C/products.npz" "${WARMUP_S:-86400}" 2>&1 | tail -1)
  echo "${SCEN}_products cycle=$CYCLE exit=$? wall_s=$(( $(date +%s)-t1 )) $p" | tee -a "$RUN/summary.txt"
  [ -f "$C/products.npz" ] && date -u +%FT%TZ > "$C/done"
else
  echo failed > "$C/failed"
fi
