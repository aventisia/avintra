"""Home chat PowerPoint slide previews: deck validation, real LibreOffice conversion, the queue, the cache and access.

Run from ``apis/llmpipeline`` (the conversion tests need ``soffice`` and ``pdftoppm`` installed):

    ENV=local venv/bin/python -m pytest tests/test_slide_previews.py -q
"""

import asyncio
import base64
import io
import shutil
import subprocess
import os
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from PIL import Image
from starlette.testclient import TestClient

from app.dependencies import authorize as authorize_module
from app.features.slide_previews import slide_previews_service as service
from app.features.slide_previews.slide_previews_routes import router

needs_libreoffice = pytest.mark.skipif(
    not (shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo")),
    reason="LibreOffice and poppler are not installed",
)

SLIDE_PAGE = """<draw:page draw:name="{name}" draw:style-name="dp1" draw:master-page-name="Default">{shapes}</draw:page>"""
RED_SHAPE = '<draw:rect draw:style-name="red" svg:x="1cm" svg:y="1cm" svg:width="8cm" svg:height="5cm"/>'
IMAGE_SHAPE = (
    '<draw:frame svg:x="12cm" svg:y="1cm" svg:width="8cm" svg:height="5cm"><draw:image>'
    "<office:binary-data>{png}</office:binary-data></draw:image></draw:frame>"
)
TEXT_SHAPE = (
    '<draw:frame svg:x="1cm" svg:y="8cm" svg:width="20cm" svg:height="3cm"><draw:text-box>'
    "<text:p>Quarterly results</text:p></draw:text-box></draw:frame>"
)
FLAT_DECK = """<?xml version="1.0" encoding="UTF-8"?>
<office:document xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
 xmlns:style="urn:oasis:names:tc:opendocument:xmlns:style:1.0"
 xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"
 xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"
 xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"
 xmlns:fo="urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0"
 office:version="1.2" office:mimetype="application/vnd.oasis.opendocument.presentation">
<office:automatic-styles>
<style:page-layout style:name="pm1"><style:page-layout-properties fo:page-width="28cm" fo:page-height="15.75cm"/></style:page-layout>
<style:style style:name="red" style:family="graphic"><style:graphic-properties draw:fill="solid" draw:fill-color="#ff0000" draw:stroke="none"/></style:style>
<style:style style:name="dp1" style:family="drawing-page"/>
</office:automatic-styles>
<office:master-styles><style:master-page style:name="Default" style:page-layout-name="pm1"/></office:master-styles>
<office:body><office:presentation>{pages}</office:presentation></office:body></office:document>"""


def _solid_png(color: tuple[int, int, int]) -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (40, 25), color).save(buffer, "PNG")
    return base64.b64encode(buffer.getvalue()).decode()


def _build_deck(tmp_path: Path, slide_count: int = 2) -> bytes:
    pages = SLIDE_PAGE.format(
        name="s1", shapes=RED_SHAPE + IMAGE_SHAPE.format(png=_solid_png((0, 0, 255))) + TEXT_SHAPE
    )
    pages += "".join(SLIDE_PAGE.format(name=f"s{n}", shapes=TEXT_SHAPE) for n in range(2, slide_count + 1))
    source = tmp_path / "source.fodp"
    source.write_text(FLAT_DECK.replace("{pages}", pages), encoding="utf-8")
    subprocess.run(
        [
            "soffice", "--headless", "--norestore",
            f"-env:UserInstallation={(tmp_path / 'fixture-profile').as_uri()}",
            "--convert-to", "pptx", "--outdir", str(tmp_path), str(source),
        ],
        check=True, capture_output=True, timeout=120,
    )
    return (tmp_path / "source.pptx").read_bytes()


def _count_pixels(png: bytes, near: tuple[int, int, int]) -> int:
    image = Image.open(io.BytesIO(png)).convert("RGB")
    return sum(
        1 for pixel in image.getdata() if all(abs(channel - target) < 40 for channel, target in zip(pixel, near))
    )


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "_root", None)
    monkeypatch.setattr(service.tempfile, "gettempdir", lambda: str(tmp_path / "tmp"))
    monkeypatch.setattr(service, "_slots", asyncio.Semaphore(service.CONCURRENT_CONVERSIONS))
    app = FastAPI()
    app.include_router(router)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def signed_in(client, monkeypatch):
    monkeypatch.setattr(authorize_module, "get_jwt", lambda _request: "token")
    monkeypatch.setattr(authorize_module, "get_user_from_jwt", lambda *_args, **_kwargs: SimpleNamespace(roles=[]))
    return client


def _post(client, body: bytes):
    return client.post("/slide-previews", content=body, headers={"content-type": "application/octet-stream"})


def test_requests_without_a_token_are_refused(client):
    assert _post(client, b"x").status_code == 401
    assert client.get("/slide-previews/" + "a" * 64 + "/1").status_code == 401


def test_rejects_files_that_are_not_decks(signed_in):
    not_a_deck = io.BytesIO()
    with zipfile.ZipFile(not_a_deck, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
    assert _post(signed_in, b"").status_code == 422
    assert _post(signed_in, b"plain text").status_code == 422
    assert _post(signed_in, not_a_deck.getvalue()).status_code == 422


def test_rejects_a_deck_whose_archive_is_damaged_or_encrypted(signed_in):
    source = io.BytesIO()
    with zipfile.ZipFile(source, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("ppt/presentation.xml", "x" * 5000)
    damaged = bytearray(source.getvalue())
    data_start = 30 + len("ppt/presentation.xml")
    damaged[data_start : data_start + 6] = b"\xff" * 6
    encrypted = bytearray(source.getvalue())
    encrypted[6] |= 1
    encrypted[encrypted.find(b"PK\x01\x02") + 8] |= 1

    assert _post(signed_in, bytes(damaged)).status_code == 422
    assert _post(signed_in, bytes(encrypted)).status_code == 422


def test_rejects_an_oversized_deck(signed_in):
    assert _post(signed_in, b"0" * (service.MAX_DECK_BYTES + 1)).status_code == 413


def test_rejects_an_archive_that_unpacks_too_large(signed_in, monkeypatch):
    monkeypatch.setattr(service, "MAX_UNPACKED_BYTES", 10)
    deck = io.BytesIO()
    with zipfile.ZipFile(deck, "w") as archive:
        archive.writestr("ppt/presentation.xml", "<p:presentation>" + "x" * 100 + "</p:presentation>")
    assert _post(signed_in, deck.getvalue()).status_code == 413


@pytest.mark.parametrize("path", ["../../etc/passwd/1", "A" * 64 + "/1", "short/1", "0" * 64 + "/0", "0" * 64 + "/101", "0" * 64 + "/abc"])
def test_slide_lookups_with_a_bad_hash_or_number_are_refused(signed_in, path):
    assert signed_in.get(f"/slide-previews/{path}").status_code in (404, 422)


def test_an_unknown_slide_is_not_found(signed_in):
    assert signed_in.get("/slide-previews/" + "0" * 64 + "/1").status_code == 404


@needs_libreoffice
def test_renders_every_slide_as_a_1600_px_picture_with_its_shapes_and_images(signed_in, tmp_path):
    deck = _build_deck(tmp_path, slide_count=2)

    response = _post(signed_in, deck)

    assert response.status_code == 200
    body = response.json()
    assert body["slideCount"] == 2
    assert body["contentHash"] == service.content_hash_of(deck)
    first = signed_in.get(f"/slide-previews/{body['contentHash']}/1")
    assert first.status_code == 200
    assert first.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(first.content)).width == 1600
    assert _count_pixels(first.content, (255, 0, 0)) > 10_000
    assert _count_pixels(first.content, (0, 0, 255)) > 10_000
    assert signed_in.get(f"/slide-previews/{body['contentHash']}/2").status_code == 200
    assert signed_in.get(f"/slide-previews/{body['contentHash']}/3").status_code == 404


@needs_libreoffice
def test_a_deck_is_converted_once_and_then_served_from_the_cache(signed_in, tmp_path, monkeypatch):
    deck = _build_deck(tmp_path, slide_count=1)
    assert _post(signed_in, deck).status_code == 200

    async def refuse(*_args, **_kwargs):
        raise AssertionError("converted again")

    monkeypatch.setattr(service, "_convert", refuse)
    assert _post(signed_in, deck).json()["slideCount"] == 1


@needs_libreoffice
def test_a_deck_over_the_slide_limit_is_refused(signed_in, tmp_path, monkeypatch):
    monkeypatch.setattr(service, "MAX_SLIDES", 1)
    response = _post(signed_in, _build_deck(tmp_path, slide_count=2))
    assert response.status_code == 413


@needs_libreoffice
def test_a_conversion_over_the_time_limit_is_killed_and_reported_unavailable(signed_in, tmp_path, monkeypatch):
    deck = _build_deck(tmp_path, slide_count=1)
    monkeypatch.setattr(service, "CONVERSION_TIMEOUT_SECONDS", 0.5)
    assert _post(signed_in, deck).status_code == 503
    assert list(service._work_dir().iterdir()) == []


class _HeldConversion:
    """Stands in for LibreOffice: stores slide 1 of 2, then waits for ``release`` before slide 2."""

    def __init__(self, fails: bool = False):
        self.started = 0
        self.release = threading.Event()
        self._fails = fails

    async def __call__(self, conversion, _deck, slides):
        self.started += 1
        slides.mkdir()
        conversion.slide_count = 2
        (slides / "1.png").write_bytes(b"one")
        await conversion.report_rendered(1)
        while not self.release.is_set():
            await asyncio.sleep(0.01)
        if self._fails:
            raise RuntimeError("broken")
        (slides / "2.png").write_bytes(b"two")
        await conversion.report_rendered(2)


@pytest.fixture
def held(monkeypatch):
    conversion = _HeldConversion()
    monkeypatch.setattr(service, "_convert", conversion)
    yield conversion
    conversion.release.set()


def test_the_first_slide_is_served_before_the_rest_are_ready(signed_in, held):
    body = _post(signed_in, b"deck").json()

    assert body["slideCount"] == 2
    assert signed_in.get(f"/slide-previews/{body['contentHash']}/1").content == b"one"
    with ThreadPoolExecutor() as pool:
        second = pool.submit(signed_in.get, f"/slide-previews/{body['contentHash']}/2")
        time.sleep(0.2)
        assert not second.done()
        held.release.set()
        assert second.result(timeout=5).content == b"two"


def test_a_deck_opened_twice_at_once_is_converted_once(signed_in, held):
    with ThreadPoolExecutor() as pool:
        answers = list(pool.map(lambda _: _post(signed_in, b"deck"), range(4)))

    assert [answer.json()["slideCount"] for answer in answers] == [2] * 4
    assert held.started == 1


def test_a_conversion_that_fails_midway_leaves_no_partial_deck(signed_in, monkeypatch):
    failing = _HeldConversion(fails=True)
    monkeypatch.setattr(service, "_convert", failing)
    content_hash = _post(signed_in, b"deck").json()["contentHash"]
    with ThreadPoolExecutor() as pool:
        second = pool.submit(signed_in.get, f"/slide-previews/{content_hash}/2")
        failing.release.set()
        assert second.result(timeout=5).status_code in (404, 500)

    assert list(service._cache_dir().iterdir()) == []
    assert service._conversions == {}


def test_a_full_queue_answers_busy(signed_in, held, monkeypatch):
    monkeypatch.setattr(service, "MAX_WAITING_CONVERSIONS", 1)
    _post(signed_in, b"first")
    _post(signed_in, b"second")
    with ThreadPoolExecutor() as pool:
        waiting = pool.submit(_post, signed_in, b"third")
        while service._waiting == 0:
            time.sleep(0.01)
        assert _post(signed_in, b"fourth").status_code == 503
        held.release.set()
        assert waiting.result(timeout=5).status_code == 200


def test_the_cache_drops_the_oldest_decks_over_its_size_cap(signed_in, monkeypatch):
    cache = service._cache_dir()
    for name in ("a", "b", "c"):
        folder = cache / (name * 64)
        folder.mkdir()
        (folder / "1.png").write_bytes(b"0" * 100)
        os.utime(folder, (time.time() - 10 * (ord("d") - ord(name)),) * 2)
    monkeypatch.setattr(service, "CACHE_MAX_BYTES", 250)

    service._evict()

    assert sorted(path.name[0] for path in cache.iterdir()) == ["b", "c"]


def test_the_cache_drops_decks_older_than_its_age_cap(signed_in, monkeypatch):
    cache = service._cache_dir()
    stale = cache / ("a" * 64)
    stale.mkdir()
    (stale / "1.png").write_bytes(b"0")
    os.utime(stale, (time.time() - 7200,) * 2)

    service._evict()

    assert list(cache.iterdir()) == []
