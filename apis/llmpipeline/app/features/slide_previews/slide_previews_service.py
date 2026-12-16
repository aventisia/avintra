import asyncio
import hashlib
import io
import os
import re
import shutil
import signal
import tempfile
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import HTTPException

from app.core.logger import logger

MAX_DECK_BYTES = 10 * 1024 * 1024
MAX_SLIDES = 100
MAX_UNPACKED_BYTES = 200 * 1024 * 1024
SLIDE_WIDTH_PX = 1600
CONCURRENT_CONVERSIONS = 2
# IMPORTANT NOTE: the queue and conversion limits together must stay below the 120 s that the Workspace API and the browser wait.
QUEUE_TIMEOUT_SECONDS = 20.0
CONVERSION_TIMEOUT_SECONDS = 80.0
CACHE_MAX_BYTES = 512 * 1024 * 1024
CACHE_MAX_AGE_SECONDS = 3600.0
MAX_WAITING_CONVERSIONS = 8
MAX_PAGE_ASPECT_RATIO = 4.0

CONTENT_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
_PAGES_LINE_PATTERN = re.compile(rb"^Pages:\s+(\d+)\s*$", re.MULTILINE)
_PAGE_SIZE_PATTERN = re.compile(rb"^Page\s+\d+ size:\s+([\d.]+) x ([\d.]+) pts", re.MULTILINE)
_SCRUBBED_PATH = "/usr/local/bin:/usr/bin:/bin"


@dataclass
class _Conversion:
    slide_count: int = 0
    rendered: int = 0
    is_finished: bool = False
    failure: HTTPException | None = None
    progress: asyncio.Condition = field(default_factory=asyncio.Condition)
    task: "asyncio.Task[None] | None" = None

    async def wait_for_slide(self, number: int) -> None:
        async with self.progress:
            await self.progress.wait_for(lambda: self.rendered >= number or self.is_finished)
        if self.rendered < number:
            raise self.failure or HTTPException(status_code=404, detail="Slide not found.")

    async def report_rendered(self, number: int) -> None:
        async with self.progress:
            self.rendered = number
            self.progress.notify_all()

    async def finish(self) -> None:
        async with self.progress:
            self.is_finished = True
            self.progress.notify_all()


_slots = asyncio.Semaphore(CONCURRENT_CONVERSIONS)
_conversions: dict[str, _Conversion] = {}
_root: Path | None = None
_waiting = 0


def _cache_dir() -> Path:
    return _storage_root() / "cache"


def _work_dir() -> Path:
    return _storage_root() / "work"


def _storage_root() -> Path:
    # IMPORTANT NOTE: a process start empties the folder, so cached slides never outlive a restart; the port keeps processes on one machine apart.
    global _root
    if _root is None:
        root = Path(tempfile.gettempdir()) / f"avintra-slide-previews-{os.getenv('UVICORN_PORT') or '4003'}"
        shutil.rmtree(root, ignore_errors=True)
        (root / "cache").mkdir(parents=True)
        (root / "work").mkdir()
        _root = root
    return _root


def content_hash_of(deck: bytes) -> str:
    return hashlib.sha256(deck).hexdigest()


def validate_deck(deck: bytes) -> None:
    if not deck:
        raise HTTPException(status_code=422, detail="The deck is empty.")
    if len(deck) > MAX_DECK_BYTES:
        raise HTTPException(status_code=413, detail="The deck is too large.")
    try:
        with zipfile.ZipFile(io.BytesIO(deck)) as archive:
            _require_unpacked_size_within_limit(archive)
            if "ppt/presentation.xml" not in archive.namelist():
                raise HTTPException(status_code=422, detail="The file is not a PowerPoint deck.")
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError):
        raise HTTPException(status_code=422, detail="The file is not a PowerPoint deck.")


def _require_unpacked_size_within_limit(archive: zipfile.ZipFile) -> None:
    # IMPORTANT NOTE: the sizes declared in a zip are written by its author, so the bytes are counted as they unpack.
    unpacked = 0
    for entry in archive.infolist():
        with archive.open(entry) as stream:
            while chunk := stream.read(1024 * 1024):
                unpacked += len(chunk)
                if unpacked > MAX_UNPACKED_BYTES:
                    raise HTTPException(status_code=413, detail="The deck is too large.")


def _slide_dir(content_hash: str) -> Path:
    return _cache_dir() / content_hash


def _cached_slide_count(content_hash: str) -> int:
    folder = _slide_dir(content_hash)
    if not folder.is_dir():
        return 0
    os.utime(folder)
    return sum(1 for _ in folder.glob("*.png"))


async def prepare_slides(deck: bytes) -> tuple[str, int]:
    content_hash = content_hash_of(deck)
    conversion = _conversions.get(content_hash)
    if conversion is None:
        cached = _cached_slide_count(content_hash)
        if cached:
            return content_hash, cached
        conversion = _Conversion()
        _conversions[content_hash] = conversion
        conversion.task = asyncio.create_task(_convert_and_store(conversion, content_hash, deck))
    await conversion.wait_for_slide(1)
    return content_hash, conversion.slide_count


async def read_slide(content_hash: str, number: int) -> bytes:
    if not CONTENT_HASH_PATTERN.fullmatch(content_hash) or not 1 <= number <= MAX_SLIDES:
        raise HTTPException(status_code=404, detail="Slide not found.")
    conversion = _conversions.get(content_hash)
    if conversion is not None:
        await conversion.wait_for_slide(number)
    cache_root = os.path.realpath(_cache_dir())
    path = os.path.realpath(os.path.join(cache_root, content_hash, f"{number}.png"))
    if not path.startswith(cache_root + os.sep):
        raise HTTPException(status_code=404, detail="Slide not found.")
    try:
        with open(path, "rb") as slide:
            data = slide.read()
        os.utime(os.path.dirname(path))
    except OSError:
        raise HTTPException(status_code=404, detail="Slide not found.")
    return data


async def _convert_and_store(conversion: _Conversion, content_hash: str, deck: bytes) -> None:
    slides = _slide_dir(content_hash)
    is_complete = False
    try:
        await _take_slot()
        try:
            async with asyncio.timeout(CONVERSION_TIMEOUT_SECONDS):
                await _convert(conversion, deck, slides)
            is_complete = True
            _evict()
        finally:
            _slots.release()
    except HTTPException as error:
        conversion.failure = error
    except TimeoutError:
        logger.warning("Slide conversion timed out for %s", content_hash)
        conversion.failure = HTTPException(status_code=503, detail="The deck took too long to convert.")
    except Exception as error:
        logger.warning("Slide conversion failed for %s: %s", content_hash, error)
        conversion.failure = HTTPException(status_code=500, detail="The deck could not be converted.")
    finally:
        if not is_complete:
            shutil.rmtree(slides, ignore_errors=True)
        _conversions.pop(content_hash, None)
        await conversion.finish()


async def _take_slot() -> None:
    global _waiting
    if _waiting >= MAX_WAITING_CONVERSIONS:
        raise HTTPException(status_code=503, detail="Slide previews are busy.")
    _waiting += 1
    try:
        await asyncio.wait_for(_slots.acquire(), QUEUE_TIMEOUT_SECONDS)
    except TimeoutError:
        raise HTTPException(status_code=503, detail="Slide previews are busy.")
    finally:
        _waiting -= 1


async def _convert(conversion: _Conversion, deck: bytes, slides: Path) -> None:
    await asyncio.to_thread(validate_deck, deck)
    work = Path(tempfile.mkdtemp(dir=_work_dir()))
    env = {"PATH": _SCRUBBED_PATH, "HOME": str(work), "TMPDIR": str(work), "LANG": "C.UTF-8"}
    try:
        pdf = await _convert_to_pdf(deck, work, env)
        conversion.slide_count = await _count_pages(pdf, work, env)
        shutil.rmtree(slides, ignore_errors=True)
        slides.mkdir()
        for number in range(1, conversion.slide_count + 1):
            await _render_slide(pdf, number, slides, work, env)
            await conversion.report_rendered(number)
    finally:
        shutil.rmtree(work, ignore_errors=True)


async def _convert_to_pdf(deck: bytes, work: Path, env: dict[str, str]) -> Path:
    source = work / "deck.pptx"
    source.write_bytes(deck)
    await _run(
        [
            "soffice",
            "--headless",
            "--norestore",
            "--nolockcheck",
            f"-env:UserInstallation={(work / 'profile').as_uri()}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(work),
            str(source),
        ],
        work,
        env,
    )
    pdf = work / "deck.pdf"
    if not pdf.is_file():
        raise RuntimeError("LibreOffice produced no PDF.")
    return pdf


async def _count_pages(pdf: Path, work: Path, env: dict[str, str]) -> int:
    info = await _run(["pdfinfo", "-f", "1", "-l", str(MAX_SLIDES), str(pdf)], work, env)
    match = _PAGES_LINE_PATTERN.search(info)
    pages = int(match.group(1)) if match else 0
    if pages < 1:
        raise RuntimeError("The PDF has no pages.")
    if pages > MAX_SLIDES:
        raise HTTPException(status_code=413, detail="The deck has too many slides.")

    for width, height in _PAGE_SIZE_PATTERN.findall(info):
        if float(width) <= 0 or float(height) / float(width) > MAX_PAGE_ASPECT_RATIO:
            raise HTTPException(status_code=422, detail="A slide has unsupported proportions.")
    return pages


async def _render_slide(pdf: Path, number: int, slides: Path, work: Path, env: dict[str, str]) -> None:
    picture = work / "slide"
    await _run(
        [
            "pdftoppm",
            "-png",
            "-singlefile",
            "-f",
            str(number),
            "-l",
            str(number),
            "-scale-to-x",
            str(SLIDE_WIDTH_PX),
            "-scale-to-y",
            "-1",
            str(pdf),
            str(picture),
        ],
        work,
        env,
    )
    os.replace(picture.with_suffix(".png"), slides / f"{number}.png")


async def _run(args: list[str], cwd: Path, env: dict[str, str]) -> bytes:
    process = await asyncio.create_subprocess_exec(
        *args,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        output, _ = await process.communicate()
    except BaseException:
        _kill_group(process)
        await process.wait()
        raise
    if process.returncode != 0:
        raise RuntimeError(f"{args[0]} exited with {process.returncode}.")
    return output


def _kill_group(process: "asyncio.subprocess.Process") -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _evict() -> None:
    now = time.time()
    total = 0
    entries = []
    for folder in _cache_dir().iterdir():
        try:
            size = sum(file.stat().st_size for file in folder.glob("*.png"))
            total += size
            if folder.name not in _conversions:
                entries.append((folder.stat().st_mtime, size, folder))
        except OSError:
            continue
    entries.sort()
    for modified, size, folder in entries:
        if total <= CACHE_MAX_BYTES and now - modified <= CACHE_MAX_AGE_SECONDS:
            break
        shutil.rmtree(folder, ignore_errors=True)
        total -= size
