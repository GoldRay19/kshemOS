import unittest

from app.services.voice_spectral_buffer import BoundedAudioFrameBuffer


class AudioRetryTests(unittest.TestCase):
    def test_rejected_audio_can_be_retried_without_losing_samples(self):
        for rejected in (b"", b"\x01"):
            with self.subTest(rejected=rejected):
                buf = BoundedAudioFrameBuffer(max_bytes=4)
                buf.append_chunk(b"\x00\x20", sequence_id=0)
                failed = buf.append_chunk(rejected, sequence_id=1)
                self.assertFalse(failed["accepted"])
                self.assertEqual(buf.total_bytes, 2)
                retry = buf.append_chunk(b"\x00\x40", sequence_id=1)
                self.assertTrue(retry["accepted"])
                self.assertEqual(buf.get_samples(), [0.25, 0.5])
                self.assertEqual(buf.evicted_frames, 0)

    def test_aligned_prefix_consumes_sequence_once(self):
        buf = BoundedAudioFrameBuffer()
        first = buf.append_chunk(b"\x00\x40\xff", sequence_id=0)
        self.assertTrue(first["accepted"])
        duplicate = buf.append_chunk(b"\x00\x40", sequence_id=0)
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(buf.get_samples(), [0.5])
