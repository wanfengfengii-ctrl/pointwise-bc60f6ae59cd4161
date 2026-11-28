from tests.fixture import CaptionCase


class HandoffContextTests(CaptionCase):
    def test_ordinary_receipt_outlives_the_frame(self):
        release = self.release()
        self.assertTrue(self.load(release["release_id"], screens={
            "left": "es", "right": "es",
        })["ready"])
        earlier = self.advance(1)["orders"]["right"]["receipt"]
        self.assertEqual(earlier["frame"]["source"]["segment_id"], "E1")
        self.screens.hold_next("display", "left")
        second = self.advance(2)["orders"]
        self.assertEqual(second["left"]["status"], "pending")
        self.assertEqual(self.state("left")["frame"]["source"]["segment_id"], "E1")
        empty = {"text": None, "source": None}
        self.assertEqual(self.state("right")["frame"], empty)
        self.assertEqual(self.original("right", earlier["request_id"]), earlier)
        self.assertIn(earlier, self.progress()["screens"]["right"]["display"])
        stopped = self.blank("left", "ordinary-clear-left")
        self.assertEqual((stopped["kind"], stopped["seq"], stopped["frame"]),
                         ("blank", 2, empty))
        self.assertEqual(self.state("left")["frame"], empty)
        self.assertEqual(self.state("right")["frame"], empty)
