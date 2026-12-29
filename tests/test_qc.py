import json, unittest
from pathlib import Path
from qc import normalize, analyse, stamp
class QC(unittest.TestCase):
    def setUp(self):
        self.segs=normalize(json.loads(Path("demo.json").read_text(encoding="utf-8")))
    def row(self,r,k):return next(x for x in r["rows"] if x["id"]==k)
    def test_speaker_gate(self):
        r=analyse(self.segs)
        self.assertEqual(r["suggested_interviewer"],"B")
        self.assertEqual(self.row(r,"dual")["result"],"Pending")
        self.assertEqual(self.row(analyse(self.segs,"A"),"dual")["result"],"Pending")
    def test_confirmed_requests(self):
        r=analyse(self.segs,"B")
        for k in ["dual","camera_request","room","screen","gadgets","jee","paper","cross"]:
            self.assertEqual(self.row(r,k)["result"],"Yes",k)
        self.assertEqual(self.row(r,"room")["evidence"][0]["time"],"00:18.600")
        self.assertEqual(self.row(r,"candidate_camera")["result"],"Manual")
        self.assertEqual(self.row(r,"jee_verify")["result"],"Manual")
    def test_negation(self):
        s=normalize({"sentences":[{"text":"Please do not share your entire screen.","start":0,"end":3000,"speaker":"B"}]})
        self.assertEqual(self.row(analyse(s,"B"),"screen")["result"],"Pending")
    def test_single_tab(self):
        s=normalize({"sentences":[{"text":"Please share this tab.","start":0,"end":3000,"speaker":"B"}]})
        self.assertEqual(self.row(analyse(s,"B"),"screen")["result"],"Pending")
    def test_no_visual_assumption(self):
        self.assertEqual(self.row(analyse(self.segs,"B"),"duration")["result"],"Pending")
        self.assertEqual(self.row(analyse(self.segs,"B",2800000),"duration")["result"],"Yes")
    def test_score(self):
        s=normalize({"sentences":[{"text":"What was your 12th percentage?","start":0,"end":1000,"speaker":"B"},{"text":"Twelfth mein overall seventy five point six three.","start":1100,"end":5000,"speaker":"A"}]})
        self.assertEqual(self.row(analyse(s,"B"),"12_overall")["result"],"75.63")
    def test_word_import_speaker(self):
        s=normalize({"words":[{"text":"Hello.","start":0,"end":1000,"speaker":"A"},{"text":"Hi","start":1200,"end":2000,"speaker":"B"}]})
        self.assertEqual(len(s),2);self.assertEqual(s[1]["speaker"],"B")
    def test_bad_time(self):
        with self.assertRaises(ValueError):normalize({"sentences":[{"text":"a","start":5,"end":2}]})
if __name__=="__main__":unittest.main()
