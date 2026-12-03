from urllib import request
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.routing import Route

MAX_DOWNLOAD_SIZE = 100_000_000

def validate_size(size):
    # validate that the size is valid
    try:
        size = int(request.path_params["size"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Size must be integer")

    if size < 0:
        raise HTTPException(status_code=400, detail="Size must be positive")
    if size > MAX_DOWNLOAD_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Size cannot exceed {MAX_DOWNLOAD_SIZE} bytes",
        )
    return size

async def download(request):
    
    size = validate_size(request)

    # return response with num of bytes
    return Response(
        content=b"x" * size,
        media_type="application/octet-stream",
        headers={
            "Content-Length": str(size),
            "Cache-Control": "no-store",
        },
    )

# register routes
routes = [
    Route("/download/{size}", download),
]

# create app instance
app = Starlette(routes=routes)