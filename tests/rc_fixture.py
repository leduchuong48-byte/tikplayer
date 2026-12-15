"""Isolated image test only. No NAS account or production volume."""
import os, subprocess, tempfile
import main, httpx, uvicorn
from fastapi.responses import FileResponse
assert os.environ.get("TIKPLAYER_FIXTURE")=="1"
port=int(os.environ.get('FIXTURE_PORT','8000'))
app=main.app
clip=tempfile.TemporaryDirectory()
video=clip.name+'/test.mp4'
main.PLAYBACK_STORE.initialize()
main.OPERATION_STORE.initialize()
os.makedirs(main.HLS_ROOT_DIR,exist_ok=True)
main.shared_http_client=httpx.AsyncClient()
main.TRANSCODE_CAPABILITIES.update(main.probe_transcode_capabilities())
print(main.get_effective_transcode_backends(),flush=True)
subprocess.run("ffmpeg -loglevel error -f lavfi -i testsrc2=size=320x240:rate=24 -f lavfi -i sine -t 9 -c:v libx264 -threads 2 -pix_fmt yuv420p -c:a aac -movflags faststart".split()+[video],check=True)
@app.api_route('/fixture',methods=['GET','HEAD'])
async def fixture():
    return FileResponse(video,media_type='video/mp4')
async def resolve(source,path,**kw):
    return main.PlaybackResolveResult(status='ok',source=source,path=path,url=f'http://127.0.0.1:{port}/fixture')
main.resolve_media_playback=resolve
main._source_driver=lambda *args:"fixture"
@app.middleware("http")
async def simulate(request,call_next):
    from fastapi.responses import JSONResponse
    path=request.url.path
    if path=="/v1/config/sources":return JSONResponse({"revision":"rc","items":[{"name":"Test","root_path":"/","sourceKey":"Test"}]})
    if path=="/v1/sources": return JSONResponse([{"name":"Test","root_path":"/"}])
    if path in ("/v1/folders","/v1/operations"):return JSONResponse([])
    if path=="/v1/get_video":
        return JSONResponse(main.build_media_response(request,{"source":"Test","path":"/demo.mp4"}))
    return await call_next(request)
uvicorn.run(app,host='127.0.0.1',port=port,lifespan='off',access_log=False)
