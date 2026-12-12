# Batch performance on Apple Silicon

With the default two conversion slots, the median time for 100 mixed files fell from 49.49 s to 18.50 s, a 62.6% reduction. The first verified output arrived in 0.40 s. Four slots finished fastest on these small files. Two remain the default to leave more of the 4 GB Docker allocation available for full-resolution camera files, OCR and higher-resolution video, which are outside this timing sample. For batches like the one measured here, run `MULT_WORKERS=4 docker compose up -d`.

| Workload | Version | Total (s) | First result (s) | Peak memory (MiB) | Peak disk (MiB) |
|---|---|---:|---:|---:|---:|
| Mixed | Before, 2 slots | 49.49 | 0.74 | 407.6 | 21.4 |
| Mixed | After, 1 slot | 32.81 | 0.41 | 234.0 | 23.5 |
| Mixed | After, 2 slots | 18.50 | 0.40 | 281.2 | 23.5 |
| Mixed | After, 4 slots | 9.96 | 0.37 | 335.0 | 23.5 |
| Photo | Before, 2 slots | 8.26 | 0.72 | 389.6 | 1.0 |
| Photo | After, 1 slot | 4.40 | 0.56 | 142.0 | 1.4 |
| Photo | After, 2 slots | 2.84 | 0.57 | 185.3 | 1.4 |
| Photo | After, 4 slots | 1.65 | 0.59 | 281.1 | 1.3 |
| Media | Before, 2 slots | 6.79 | 1.01 | 439.3 | 7.0 |
| Media | After, 1 slot | 4.56 | 0.41 | 211.8 | 7.4 |
| Media | After, 2 slots | 2.59 | 0.39 | 232.2 | 7.3 |
| Media | After, 4 slots | 1.71 | 0.66 | 336.7 | 7.3 |

## How the measurement works

Each cell is the median of three independent runs on the same Apple Silicon Mac with Docker Desktop configured for eight CPUs and about 4 GB of memory. The baseline used the pre-optimization local image. Each trial starts a fresh API, worker and SQLite queue, attaches an event-stream reader, and uploads generated fixtures using the regular API. Timing starts at batch submission and ends at the recorded completion of the last validated output. Upload and inspection time are excluded.

The mixed batch repeats ten times a sequence totaling 30 PNG-to-JPEG jobs (1920 × 1280), 30 four-page PDF rotations, 20 five-second WAV-to-MP3 jobs, 10 three-second 360p MP4 encodes and 10 DOCX-to-PDF conversions. The photo workload uses 16 images. The media workload uses six audio and six video files.

Memory is sampled cgroup anonymous plus shared memory across the container. Disk is sampled allocated blocks under the per-trial data and temporary directories, including inputs, outputs, the database and engine scratch files. Sampling every 150 ms can miss short peaks. The optimized mixed run used 2.1 MiB more peak disk than the baseline at two slots. Docker layers, the host file cache and source fixture generation are outside these figures.

## Reproduce

Build the engine once, then run a separate offline container for each slot count. Change `MULT_WORKERS` to 1, 2 or 4. The runner emits one JSON object per trial and one median per workload.

```sh
docker build --target engine -t multthaeverter-engine:local .
docker run --rm --network none -v "$PWD/backend:/project/backend:ro" -v "$PWD/tests:/project/tests:ro" -w /project -e PYTHONPATH=/project -e MULT_WORKERS=2 multthaeverter-engine:local python tests/batch_benchmark.py
```

The regression checks in `tests/performance_regressions.py` exercise the two-query queue snapshot, ZIP methods and bounded RAW cache. Set `RAW_TEST_FILE` and `EXPECTED_RAW_PNG` to read-only mounts to additionally compare a real RAW preview/export workflow against a known full-resolution PNG.
