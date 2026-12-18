# vLLM on p1 (H100)

Happy path for serving an open-weight model with vLLM on `p1`, plus the traps
that cost time. Verified on 2026-12-01 with vLLM 0.34.0 on `p1i`
(`n-62-12-83`, H100 PCIe 80 GB, driver 620.70). Batch `p1` status is noted per
step below.

## Happy path

1. **Let the CLI find the project root.** `hpc submit` uses the nearest
   `pyproject.toml`/`uv.lock` at or above the job script, so a project in
   `examples/<x>/` works from the kit. The venv gets a suffixed name
   (`<repo>-examples-<x>`); pass `--project-root` for a script outside the
   project. `hpc sync-env --project-root examples/<x>` syncs it.
2. **Pin vLLM from PyPI; do not add a torch index.** `vllm==0.34.0` pins
   `torch==2.14.0`, and the PyPI wheel is CUDA 13.0 (`torch 2.14.0+cu130`,
   arch list up to `sm_120`). No `--extra-index-url` is needed. Our earlier
   attempt with the `cu132` index plus a nightly vLLM was the fragile path:
   it needed `LD_LIBRARY_PATH` surgery and `--torch-backend=auto` silently
   picked a CPU torch on batch nodes.

   ```toml
   [project]
   name = "my-vllm-project"
   version = "0.1.0"
   requires-python = ">=3.12,<3.13"
   dependencies = ["vllm==0.34.0"]
   ```

   `uv lock` on the Mac resolves 209 packages (`uv.lock` ~390 KB). Commit it.
   Measured install on `p1i`: `uv sync`/`uv pip install` ~3 min cold.
3. **Sync once, then submit.** `hpc sync-env` (runs `uv sync --locked` on the
   login node, bounded to 600 s) → `hpc submit jobs/<job>.lsf --dry-run` →
   `hpc submit jobs/<job>.lsf`. Verified end to end on batch `p1` (see
   "Batch `p1` verification" below).
4. **Short smoke first — human on `p1i`, or agent via batch `p1`.** Do **not**
   run `hpc exec -q p1i` from an agent: shared interactive GPU partitions are
   human debug nodes (`gpua100i` is `a100sh`-only per DTU admin policy). A human
   can verify install, import, and a full `vllm serve` + `/v1/completions`
   round trip on `p1i` (`hpc gpu p1`, or `hpc exec -q p1i --timeout 16m -- ...`;
   walltime is rejected on `*i` queues); agents should submit a small batch
   smoke on `p1` with `-W 0:15` instead.
5. **Weights cached on `/work3`, then run offline.** Set
   `HF_HOME=/work3/$USER/hf` and `HF_HUB_OFFLINE=1` only after the weights are in
   the cache. A cold download belongs in a batch job with `HF_HUB_OFFLINE=0`.
6. **Start the server with explicit limits.** Use `--max-model-len` (4096 for the
   smoke), `--gpu-memory-utilization 0.6` for a single-model smoke,
   and a model id. Poll `http://127.0.0.1:<port>/v1/models`, not a sleep.

### Working resource request

```text
#BSUB -q p1
#BSUB -n 2
#BSUB -gpu "num=1:mode=exclusive_process"
#BSUB -R "rusage[mem=16GB] span[hosts=1]"
#BSUB -M 16GB                 # must equal rusage on the current esub; see below
#BSUB -W 0:45
```

Memory is per slot: `-n 2` × 16 GB reserves 32 GB. Cold start was ~7 min
(`READY after 83x5s`) with cached weights: engine init ~2 min, torch.compile
~32 s, CUDA graph capture ~6 s, KV cache sized by `--gpu-memory-utilization`.

### Working server launch

```sh
export TMPDIR="/work3/$USER/t/$LSB_JOBID"   # short; see trap 1
export HF_HOME=/work3/$USER/hf HF_HUB_OFFLINE=1
"$VENV/bin/vllm" serve "$MODEL" --port 8011 --max-model-len 4096 \
  --gpu-memory-utilization 0.6 > "$RUN_DIR/logs/vllm.log" 2>&1 &
# poll /v1/models until ready (timeout ~20 min), then:
curl -s http://127.0.0.1:8011/v1/completions -H "Content-Type: application/json" \
  -d '{"model":"'"$MODEL"'","prompt":"The capital of Denmark is","max_tokens":12,"temperature":0}'
```

The full batch script is `examples/vllm-p1/p1-vllm-smoke.lsf`.

## Traps, and what each one looks like

| # | Symptom | Cause | Fix | Seen by |
|---|---|---|---|---|
| 1 | `zmq.error.ZMQError: ipc path ... is longer than 107 characters` at engine init | vLLM binds ZMQ unix sockets under `TMPDIR`; `sun_path` is 107 bytes. A run dir under `/work3/$USER/hpc/<repo>/jobs/<ts>-<sha>/tmp` plus a UUID exceeds it. **Reproduced here** with a realistic run-dir path. | `TMPDIR=/work3/$USER/t/$LSB_JOBID` (short; never the shared `/tmp`). | Reproduced 2026-12-01 |
| 2 | `hpc submit`: `The memory limit must not exceed the usage by more than 5%!` | Site esub. `-M 17GB` against `rusage[mem=16GB]` is 6.25%. | Keep `-M` within 5% of the per-slot rusage; equal is always safe (fixed in #89). | Reproduced; batch job submitted after fix |
| 3 | `uv.lock is not tracked in HEAD` in `hpc submit`/`sync-env` | Env manifest read the repo-root lock only (fixed in #88). | Submit uses the nearest project root; use `--project-root` for a script outside it. | Reproduced |
| 4 | `venv ... is missing; run: hpc sync-env` | First use of a new env name. | `hpc sync-env` once per env-input change. | Reproduced |
| 5 | `FlashInfer kernels are disabled: flashinfer-cubin is not installed and nvcc ... is missing` | No `nvcc` on PATH on p1 nodes (CUDA toolkits exist under `/usr/local/cuda-13.5` but are not on PATH). Harmless: attention falls back to `FLASH_ATTN`, sampler falls back. Also `DeepGEMM kernels are disabled`. | Ignore for smoke; to silence sampler warning try `VLLM_USE_FLASHINFER_SAMPLER=0` (not yet tested). To enable FlashInfer, set `CUDA_HOME=/usr/local/cuda-13.5` and put `nvcc` on PATH (not tested). | Reproduced |
| 6 | Generation ignores your `max_tokens` default | `generation_config.json` of the model sets `max_tokens: 2048`; vLLM logs a warning. | Pass `max_tokens` per request, or `--generation-config vllm`. | Reproduced |
| 7 | `resource_tracker: 1 leaked semaphore` at shutdown | Harmless multiprocessing warning after a clean server shutdown. | Ignore. | Reproduced |
| 8 | `hpc exec` returns 255 for a vLLM command | Not the wrapper: a trivial `exit 0` returns 0. The 255 came from the shell run around the server kill. Not fully diagnosed. | Check the log for `Application shutdown complete`; treat the exit code as unreliable for server runs. | Observed |
| 9 | Cold start of 5–7 min | Engine init, `torch.compile` (~32 s), CUDA graph capture, plus model load from BeeGFS (`Auto-prefetch is disabled ... BEEGFS`). | Budget 10–15 min readiness timeout; the readiness loop must allow this. | Reproduced |
| 10 | Torch is CPU-only on a batch node (`torch.cuda.is_available() == False`) | `uv` `--torch-backend=auto` picked a CPU wheel. | Use the PyPI pin above (CUDA wheel by default) and check `torch.version.cuda` in the job before serving. | Reported by another agent; not reproduced by me with the pin |

## Batch `p1` verification

Standalone project (vLLM at repo root, `vllm==0.34.0`), `-n 2`, `rusage[mem=16GB]`, `-M 16GB`, `-W 0:45`.

| Step | Result |
|---|---|
| `hpc sync-env` | ready, lock 24e566d4 |
| `hpc submit` with `-M 17GB` | rejected by esub (trap 2) |
| `hpc submit` with `-M 16GB` | job 30522748 on `p1`, node `n-62-12-84` |
| Queue wait | 196 s eligible pending |
| Job outcome | **Successfully completed**, `SMOKE OK`, 461 s run time, peak memory 2.9 GB |
| Torch on batch node | `torch 2.14.0+cu130`, CUDA available (no CPU-wheel problem, trap 10 not hit) |
| Readiness | **server ready after 311 s** (`/v1/models` answered; the script's clock started before `vllm serve`) |
| Engine init | `Loading weights took 3.19 s`, `init engine ... took 54.26 s` (compile 2.08 s, so `torch.compile` was cached from an earlier run) |
| Completion | `"The capital of Denmark is" → " Copenhagen. It is the second largest city in Denmark and the"` (`finish_reason: length`, 12 tokens) |

Readiness depends on caches: the interactive run on `p1i` took ~7 min with a cold compile (~32 s compile); the batch run reused the compile cache and took 5.2 min. Budget 10–15 min for a first run on a new node.

## Open items

- Confirm trap 5 mitigations (`CUDA_HOME` plus `nvcc`) if FlashInfer matters for throughput.
- Verify the `-M` rule against the current esub for other queues.
- `examples/vllm-p1/` now submits from the kit via the nearest-project-root rule; `hpc sync-env --project-root examples/vllm-p1` prepares its venv.
