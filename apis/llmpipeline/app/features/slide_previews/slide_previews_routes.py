from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.dependencies.authorize import authorize
from .slide_previews_schemas import SlidePreviewResponse
from .slide_previews_service import MAX_DECK_BYTES, prepare_slides, read_slide

router = APIRouter()


async def _read_deck(request: Request) -> bytes:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_DECK_BYTES:
        raise HTTPException(status_code=413, detail="The deck is too large.")
    deck = bytearray()
    async for chunk in request.stream():
        deck.extend(chunk)
        if len(deck) > MAX_DECK_BYTES:
            raise HTTPException(status_code=413, detail="The deck is too large.")
    return bytes(deck)


@router.post("/slide-previews", response_model=SlidePreviewResponse, dependencies=[Depends(authorize())])
async def create_slide_preview_route(request: Request):
    content_hash, slide_count = await prepare_slides(await _read_deck(request))
    return SlidePreviewResponse(content_hash=content_hash, slide_count=slide_count)


@router.get("/slide-previews/{content_hash}/{number}", dependencies=[Depends(authorize())])
async def get_slide_preview_route(content_hash: str, number: int):
    return Response(
        content=await read_slide(content_hash, number),
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )
