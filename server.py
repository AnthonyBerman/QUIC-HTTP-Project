from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

async def download(request):
    size = int(request.path_params["size"])
    data = b"X" * size
    return Response(data, media_type="application/octet-stream")

app = Starlette(routes=[
    Route("/download/{size:int}", download)
])
