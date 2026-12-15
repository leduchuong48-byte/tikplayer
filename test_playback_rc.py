import asyncio, sys, unittest, time
from unittest.mock import patch, AsyncMock
import main

class PlaybackRC(unittest.IsolatedAsyncioTestCase):
    async def test_shared_start(self):
        gate = asyncio.Event()
        async def producer(*args):
            await gate.wait()
            return "ready"
        with patch.object(main, "_ensure_hls_session", side_effect=producer) as call:
            a,b=[asyncio.create_task(main.shared_start("Disk","/a","default",None,2)) for _ in range(2)]
            await asyncio.sleep(.03)
            a.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await a
            gate.set()
            self.assertEqual(await b,"ready")
            self.assertEqual(call.call_count,1)
            self.assertFalse(main.starts)

    async def test_abandoned(self):
        stopped=asyncio.Event()
        async def producer(*args):
            try: await asyncio.sleep(20)
            finally: stopped.set()
        with patch.object(main,"_ensure_hls_session", side_effect=producer):
            with self.assertRaises(TimeoutError):
                await main.shared_start("Disk","/b","default",None,.1)
            await asyncio.wait_for(stopped.wait(),1)
            self.assertFalse(main.starts)

    async def test_stalled_pipe_timeout(self):
        with patch.object(main,"get_effective_transcode_backends",return_value=["cpu"]), patch.object(main,"_build_ffmpeg_cmd",return_value=[sys.executable,"-c","import time; time.sleep(30)"]):
            with self.assertRaises(TimeoutError):
                await asyncio.wait_for(anext(main.ffmpeg_transcode_generator("x",None,.15)),1)
    async def test_close_active_pipe(self):
        with patch.object(main,"get_effective_transcode_backends",return_value=["cpu"]), patch.object(main,"_build_ffmpeg_cmd",return_value=[sys.executable,"-u","-c","import time;print('abc');time.sleep(30)"]):
            stream=main.ffmpeg_transcode_generator("x",None,1)
            self.assertEqual(await anext(stream),b'abc\n')
            await asyncio.wait_for(stream.aclose(),1)

    async def test_mixed_capacity(self):
        from starlette.requests import Request
        request=Request({"type":"http","method":"GET","headers":[]})
        resolved=main.PlaybackResolveResult(status="ok",url="http://fixture")
        with patch.object(main,"MAX_ENCODERS",1),patch.object(main,"_hls_active_session_count",return_value=1),patch.object(main,"_source_driver",return_value="fixture"),patch.object(main,"resolve_media_playback",AsyncMock(return_value=resolved)):
            with self.assertRaises(main.HTTPException) as err:
                await main.transcode_video(request,"Test","/clip")
            self.assertEqual(err.exception.status_code,503)
            self.assertEqual(main.mp4_active,0)

    async def test_disconnect_before_first_byte(self):
        from starlette.requests import Request
        async def disconnect():
            return {"type":"http.disconnect"}
        request=Request({"type":"http","method":"GET","headers":[]},disconnect)
        resolved=main.PlaybackResolveResult(status="ok",url="http://fixture")
        with patch.object(main,"_source_driver",return_value="fixture"),patch.object(main,"resolve_media_playback",AsyncMock(return_value=resolved)):
            response=await main.transcode_video(request,"Test","/clip")
            self.assertEqual(response.status_code,499)
            self.assertEqual(main.mp4_active,0)

    async def test_raw_range_data(self):
        import httpx, gzip
        from starlette.requests import Request
        payload=gzip.compress(b'abcdefgh'*500)
        class Raw(httpx.AsyncByteStream):
            closed=False
            async def __aiter__(self):
                yield payload
            async def aclose(self):
                self.closed=True
        for code in (200,206,416):
            raw=Raw()
            async def serve(req):
                self.assertEqual(req.headers['accept-encoding'],'identity')
                return httpx.Response(code,headers={'content-encoding':'gzip','content-length':str(len(payload))},stream=raw)
            req=Request({"type":"http","method":"GET","headers":[]})
            resolved=main.PlaybackResolveResult(status="ok",url="http://fixture")
            async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
                with patch.object(main,"shared_http_client",client),patch.object(main,"resolve_media_playback",AsyncMock(return_value=resolved)):
                    response=await main.stream_video(req,"Test","/clip")
                    data=[]
                    async def send(message):
                        data.append(message.get('body',b''))
                    await response({'type':'http','asgi':{'spec_version':'2.4'}},None,send)
                    self.assertTrue(raw.closed)
                    self.assertEqual(response.status_code,code)
                    self.assertEqual(b''.join(data),payload)
                    self.assertEqual(response.headers['content-encoding'],'gzip')
