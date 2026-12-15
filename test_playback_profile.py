import os
import tempfile
import unittest
from unittest import mock

import main


class PlaybackProfileContractTest(unittest.TestCase):
    def test_h264_aac_mp4_is_safe_for_direct_playback(self):
        profile = main._classify_media_profile(
            {
                "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p"},
                    {"codec_type": "audio", "codec_name": "aac"},
                ],
            },
            "/video/control.mp4",
        )

        self.assertTrue(profile["has_video"])
        self.assertTrue(profile["direct_safe"])
        self.assertEqual(profile["preferred_route"], "direct")

    def test_hevc_audio_only_on_unsupported_video_is_routed_to_hls(self):
        profile = main._classify_media_profile(
            {
                "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
                "streams": [
                    {"codec_type": "video", "codec_name": "hevc", "pix_fmt": "yuv420p"},
                    {"codec_type": "audio", "codec_name": "aac"},
                ],
            },
            "/video/hevc.mp4",
        )

        self.assertTrue(profile["has_video"])
        self.assertFalse(profile["direct_safe"])
        self.assertEqual(profile["preferred_route"], "hls")
        self.assertEqual(profile["reason"], "video_codec_hevc")

    def test_h264_with_opus_audio_and_ten_bit_h264_use_hls(self):
        opus = main._classify_media_profile(
            {
                "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p"},
                    {"codec_type": "audio", "codec_name": "opus"},
                ],
            },
            "/video/opus.mp4",
        )
        ten_bit = main._classify_media_profile(
            {
                "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p10le"},
                    {"codec_type": "audio", "codec_name": "aac"},
                ],
            },
            "/video/ten-bit.mp4",
        )

        self.assertEqual(opus["preferred_route"], "hls")
        self.assertEqual(opus["reason"], "audio_codec_opus")
        self.assertEqual(ten_bit["preferred_route"], "hls")
        self.assertEqual(ten_bit["reason"], "pixel_format_yuv420p10le")

    def test_media_without_video_is_rejected_explicitly(self):
        profile = main._classify_media_profile(
            {
                "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2"},
                "streams": [{"codec_type": "audio", "codec_name": "aac"}],
            },
            "/audio-only.m4a",
        )

        self.assertFalse(profile["has_video"])
        self.assertEqual(profile["reason"], "no_video_stream")

    def test_profile_endpoint_is_registered(self):
        routes = {getattr(route, "path", ""): route for route in main.app.routes}

        self.assertIn("/v1/playback/profile", routes)
        self.assertIn("GET", routes["/v1/playback/profile"].methods)

    def test_hls_validation_rejects_non_h264_or_non_aac_output(self):
        self.assertTrue(main._is_hls_output_compatible({
            "streams": [
                {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p"},
                {"codec_type": "audio", "codec_name": "aac"},
            ]
        }))
        self.assertFalse(main._is_hls_output_compatible({
            "streams": [
                {"codec_type": "video", "codec_name": "hevc", "pix_fmt": "yuv420p"},
                {"codec_type": "audio", "codec_name": "aac"},
            ]
        }))

    def test_hls_validation_probes_first_local_segment_not_public_playlist_url(self):
        with tempfile.TemporaryDirectory() as session_dir:
            playlist_path = os.path.join(session_dir, "index.m3u8")
            segment_path = os.path.join(session_dir, "seg_00000.ts")
            with open(playlist_path, "w", encoding="utf-8") as playlist:
                playlist.write(
                    "#EXTM3U\n"
                    "#EXTINF:2.0,\n"
                    "/v1/hls/segment/session-id/seg_00000.ts\n"
                )
            with open(segment_path, "wb") as segment:
                segment.write(b"test")
            payload = {
                "streams": [
                    {"codec_type": "video", "codec_name": "h264", "pix_fmt": "yuv420p"},
                    {"codec_type": "audio", "codec_name": "aac"},
                ]
            }
            with mock.patch.object(main, "_run_ffprobe_json", return_value=payload) as probe:
                self.assertTrue(main._probe_hls_output_compatible(playlist_path))
            probe.assert_called_once_with(segment_path, timeout_seconds=10)


if __name__ == "__main__":
    unittest.main()
