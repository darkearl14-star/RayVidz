"""Resumable, bounded-concurrency HTTP range downloads for approved model files."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CHUNK_BYTES = 32 * 1024 * 1024
WORKERS = 12
PRINT_LOCK = threading.Lock()
DONE = 0


def head_size(url: str) -> int:
    request = Request(url, method="HEAD", headers={"User-Agent": "RayVidz-local-setup/1.0"})
    try:
        with urlopen(request, timeout=60) as response:
            size = response.headers.get("Content-Length") or response.headers.get("X-Linked-Size")
            if size:
                return int(size)
    except (HTTPError, URLError, TimeoutError, OSError):
        pass

    # Some GitHub release redirects do not answer HEAD reliably. A one-byte
    # range GET returns the total size without transferring the archive.
    request = Request(url, headers={"Range": "bytes=0-0", "User-Agent": "RayVidz-local-setup/1.0"})
    with urlopen(request, timeout=90) as response:
        content_range = response.headers.get("Content-Range", "")
        if response.status != 206 or "/" not in content_range:
            raise RuntimeError(f"Could not determine file size from range response: {content_range!r}")
        response.read(1)
        return int(content_range.rsplit("/", 1)[1])


def fetch_chunk(
    url: str,
    target: Path,
    start: int,
    end: int,
    expected_total: int,
    total_chunks: int,
    transport: str,
) -> None:
    global DONE
    expected = end - start + 1
    if target.exists() and target.stat().st_size == expected:
        with PRINT_LOCK:
            DONE += 1
        return

    target.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 7):
        try:
            temporary = target.with_suffix(".part.tmp")
            if transport == "curl":
                curl = shutil.which("curl.exe") or shutil.which("curl")
                if not curl:
                    raise RuntimeError("curl.exe is not available on PATH")
                result = subprocess.run(
                    [
                        curl, "--fail", "--location", "--silent", "--show-error",
                        "--max-time", "900", "--range", f"{start}-{end}",
                        "--output", str(temporary), "--write-out", "%{http_code}", url,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=910,
                    check=False,
                )
                if result.returncode != 0 or result.stdout.strip() != "206":
                    temporary.unlink(missing_ok=True)
                    raise RuntimeError(result.stderr.strip() or f"curl exited {result.returncode} with HTTP {result.stdout.strip()}")
                if temporary.stat().st_size != expected:
                    temporary.unlink(missing_ok=True)
                    raise RuntimeError("curl returned a range with an unexpected size")
                temporary.replace(target)
                with PRINT_LOCK:
                    DONE += 1
                    if DONE % 8 == 0 or DONE == total_chunks:
                        print(f"Downloaded range {DONE}/{total_chunks}", flush=True)
                return

            request = Request(
                url,
                headers={"Range": f"bytes={start}-{end}", "User-Agent": "RayVidz-local-setup/1.0"},
            )
            with urlopen(request, timeout=180) as response:
                if response.status != 206:
                    raise RuntimeError(f"Server ignored range request (HTTP {response.status})")
                content_range = response.headers.get("Content-Range", "")
                expected_prefix = f"bytes {start}-{end}/{expected_total}"
                if content_range != expected_prefix:
                    raise RuntimeError(f"Unexpected Content-Range: {content_range!r}")
                with temporary.open("wb") as handle:
                    while True:
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        handle.write(block)
                if temporary.stat().st_size != expected:
                    temporary.unlink(missing_ok=True)
                    raise RuntimeError(f"Short range body: expected {expected} bytes")
                temporary.replace(target)
            with PRINT_LOCK:
                DONE += 1
                if DONE % 8 == 0 or DONE == total_chunks:
                    print(f"Downloaded range {DONE}/{total_chunks}", flush=True)
            return
        except (HTTPError, URLError, TimeoutError, OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            target.with_suffix(".part.tmp").unlink(missing_ok=True)
            if attempt == 6:
                raise RuntimeError(f"Range {start}-{end} failed after {attempt} attempts: {error}") from error
            time.sleep(min(2 * attempt, 15))


def download(url: str, destination: Path, known_size: int | None = None, transport: str = "urllib") -> None:
    global DONE
    DONE = 0
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = known_size or head_size(url)
    chunk_dir = destination.parent / "chunks" / destination.name
    ranges: list[tuple[int, int, Path]] = []
    for index, start in enumerate(range(0, size, CHUNK_BYTES)):
        end = min(start + CHUNK_BYTES, size) - 1
        ranges.append((start, end, chunk_dir / f"{index:05d}.bin"))
    print(f"{destination.name}: {size:,} bytes in {len(ranges)} ranges", flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [
            pool.submit(fetch_chunk, url, path, start, end, size, len(ranges), transport)
            for start, end, path in ranges
        ]
        for future in as_completed(futures):
            future.result()

    temporary_output = destination.with_suffix(destination.suffix + ".assembling")
    with temporary_output.open("wb") as output:
        for _, _, path in ranges:
            with path.open("rb") as chunk:
                while True:
                    block = chunk.read(4 * 1024 * 1024)
                    if not block:
                        break
                    output.write(block)
    if temporary_output.stat().st_size != size:
        raise RuntimeError(f"Assembled file size mismatch for {destination.name}")
    os.replace(temporary_output, destination)
    for path in chunk_dir.iterdir():
        path.unlink()
    chunk_dir.rmdir()
    print(f"Ready: {destination.relative_to(ROOT)} ({size:,} bytes)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("destination", type=Path)
    parser.add_argument("--size", type=int, default=None, help="Known file size in bytes; skips HEAD discovery")
    parser.add_argument("--transport", choices=("urllib", "curl"), default="urllib")
    args = parser.parse_args()
    destination = (ROOT / args.destination).resolve()
    if not destination.is_relative_to(ROOT):
        raise SystemExit("Destination must stay inside the RayVidz workspace")
    download(args.url, destination, known_size=args.size, transport=args.transport)


if __name__ == "__main__":
    main()
