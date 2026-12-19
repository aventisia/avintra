
import os
import tempfile
from pathlib import Path
from urllib.parse import urlparse
import requests
from fastapi import HTTPException
import pypandoc
from PIL import Image
from app.core.logger import logger
from app.features.custom_tools.url_guard import UnsafeUrlError, validate_public_http_url
from app.utils.file_converter_utils import MAX_FILE_SIZE_MB, file_to_local_path

SUPPORTED_DOC_FORMATS = ['.docx', '.rtf', '.odt']
SUPPORTED_IMG_FORMATS = ['.tif', '.tiff']
DOWNLOAD_TIMEOUT_SECONDS = 30

def _download_public_file(url: str) -> str:
	try:
		validate_public_http_url(url)
	except UnsafeUrlError as error:
		raise HTTPException(status_code=400, detail=str(error))
	max_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
	suffix = Path(urlparse(url).path).suffix.lower()
	temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
	try:
		with temp_file, requests.get(url, stream=True, timeout=DOWNLOAD_TIMEOUT_SECONDS, allow_redirects=False) as response:
			if response.status_code != 200:
				raise HTTPException(status_code=400, detail="Failed to download file from URL.")
			size = 0
			for chunk in response.iter_content(chunk_size=8192):
				size += len(chunk)
				if size > max_bytes:
					raise HTTPException(status_code=400, detail=f"File size exceeds {MAX_FILE_SIZE_MB}MB.")
				temp_file.write(chunk)
	except HTTPException:
		os.unlink(temp_file.name)
		raise
	except requests.RequestException:
		os.unlink(temp_file.name)
		raise HTTPException(status_code=400, detail="Failed to download file from URL.")
	return temp_file.name

def _resolve_source(file: str) -> tuple[str, bool]:
	source = file.strip()
	if source.lower().startswith(("http://", "https://")):
		return _download_public_file(source), True
	if source.lower().startswith("data:"):
		return file_to_local_path(source)
	raise HTTPException(status_code=400, detail="Only public http(s) URLs and data URIs are supported.")

def convert_to_pdf(file: str) -> dict:
	"""
	Convert supported file types to PDF.
	Accepts a public http(s) URL or a data URI.
	Returns a dict with file details for the new PDF file.
	"""
	local_path, is_temp = _resolve_source(file)

	file_obj = Path(local_path)
	if not file_obj.exists() or not file_obj.is_file():
		raise HTTPException(status_code=404, detail=f"File not found: {local_path}")
	ext = file_obj.suffix.lower()
	pdf_path = str(file_obj.with_suffix('.pdf'))
	try:
		if ext in SUPPORTED_DOC_FORMATS:
			output = pypandoc.convert_file(local_path, 'pdf', outputfile=pdf_path)
			if output != "":
				logger.warning(f"pypandoc output: {output}")
			if not os.path.exists(pdf_path):
				raise Exception("PDF not created.")
		elif ext in SUPPORTED_IMG_FORMATS:
			image = Image.open(local_path)
			image.save(pdf_path, "PDF", resolution=100.0)
		else:
			raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")
		os.remove(local_path)
		logger.debug(f"Deleted original file: {local_path}")
		pdf_file = Path(pdf_path)
		return {
			"name": pdf_file.name[:255],
			"extension": pdf_file.suffix,
			"size": pdf_file.stat().st_size if pdf_file.exists() else 0,
			"path": str(pdf_file)
		}
	except HTTPException:
		raise
	except Exception as e:
		logger.error(f"Error converting file to PDF: {e}")
		raise HTTPException(status_code=500, detail="Error converting file to PDF.")
	finally:
		# Clean up temp source file if conversion failed and it still exists
		if is_temp and os.path.exists(local_path):
			try:
				os.unlink(local_path)
			except Exception:
				pass
