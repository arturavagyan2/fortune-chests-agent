"""Synthetic frame/timeline and real local H.264 encoding tests; no observed outcomes."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from fortune_chests.models import DataError
AVAILABLE=all(importlib.util.find_spec(x) for x in ('PIL','imageio_ffmpeg'))
@unittest.skipUnless(AVAILABLE,'install presentation extras')
class VideoTests(unittest.TestCase):
    def test_timeline_has_exact_checkpoint_anchors_and_is_monotone(self):
        from fortune_chests.presentation.video import replay_count
        self.assertEqual([replay_count(t,20000) for t in (0,18,26,34,42,50,70,90)],[0,0,200,500,1000,2000,20000,20000])
        counts=[replay_count(i/10,20000) for i in range(901)]
        self.assertEqual(counts,sorted(counts))
        self.assertEqual(replay_count(70,3),3)
    def test_provenance_labels_are_derived_from_dataset(self):
        from fortune_chests.presentation.data import registered_sources,load_bundle
        from fortune_chests.presentation.video import Renderer
        with tempfile.TemporaryDirectory() as d:
            b=load_bundle(registered_sources()[3],d);r=Renderer(b)
            self.assertIn('SYNTHETIC',r.marker);self.assertIn('NO GAME SPINS',r.marker)
            for t in (0,12,26,78,88):self.assertEqual(r.draw(t).size,(1920,1080))
    def test_short_preview_really_encodes_and_decodes_h264(self):
        import imageio_ffmpeg
        from fortune_chests.presentation.data import registered_sources
        from fortune_chests.presentation.video import render_video
        with tempfile.TemporaryDirectory() as d:
            source=registered_sources()[3];out=Path(d)/'preview.mp4'
            metadata=render_video(out,manifest=source.manifest,origin='synthetic',duration=1,fps=10)
            self.assertEqual(metadata['frame_count'],10)
            reader=imageio_ffmpeg.read_frames(str(out));actual=next(reader)
            self.assertEqual(actual['size'],(1920,1080));self.assertAlmostEqual(actual['duration'],1,places=1)
            count=sum(1 for _ in reader);self.assertEqual(count,10)
            with self.assertRaises(DataError):render_video(out,manifest=source.manifest,duration=1,fps=10)
