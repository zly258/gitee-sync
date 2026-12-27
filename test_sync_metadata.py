import copy
import unittest
from unittest.mock import patch
import sync_metadata as m

SOURCE = {"owner":{"login":"zly258"}, "private":False,"fork":False,"name":"P3dPyPad",
          "description":'AI 驱动 "Plant 3D"',"homepage":"https://zly258.github.io/P3dPyPad/",
          "topics":["plant3d","parametric-modeling","agent-skills","catalog","piping","cad","ai"]}
DEST = {"full_name":"zhangly258/P3dPyPad","name":"P3dPyPad","private":False,"description":"old","homepage":None}

class Tests(unittest.TestCase):
    def setUp(self):
        self.dest = copy.deepcopy(DEST)
        self.tags = []
        self.source = copy.deepcopy(SOURCE)
        self.writes = []
    def fake(self, host, path, token, *, method="GET", body=None, gitee=False):
        if host == "api.github.com":
            if method != "GET": raise AssertionError("GitHub mutation")
            return copy.deepcopy(self.source)
        if method != "GET": self.writes.append((method,path,copy.deepcopy(body)))
        if path.endswith("/project_labels"):
            if method == "PUT": self.tags = [dict(name=n) for n in body]
            return copy.deepcopy(self.tags)
        if method == "PATCH": self.dest.update(body)
        return copy.deepcopy(self.dest)
    def test_real_selection_and_idempotent(self):
        with patch.object(m,"request",side_effect=self.fake):
            self.assertEqual(m.sync_one(SOURCE,"g","t"),"updated")
            self.assertEqual(m.sync_one(SOURCE,"g","t"),"unchanged")
        self.assertEqual(len(self.writes),2)
        self.assertEqual(self.dest["description"],SOURCE["description"])
        self.assertEqual(self.tags,[dict(name=x) for x in ["plant3d","parametric-modeling","agent-skills","catalog","piping"]])
        self.assertNotIn("private",self.writes[0][2])
    def test_private_fork_and_wrong_owner_never_write(self):
        for field,value in [("private",True),("fork",True),("owner",{"login":"other"})]:
            self.source=copy.deepcopy(SOURCE);self.source[field]=value
            with patch.object(m,"request",side_effect=self.fake):
                self.assertEqual(m.sync_one(SOURCE,"g","t"),"skip")
        self.source=copy.deepcopy(SOURCE);self.dest["private"]=True
        with patch.object(m,"request",side_effect=self.fake):
            self.assertEqual(m.sync_one(SOURCE,"g","t"),"skip")
        self.assertEqual(self.writes,[])
    def test_dry_run(self):
        with patch.object(m,"request",side_effect=self.fake):
            self.assertEqual(m.sync_one(SOURCE,"g","t",True),"pending")
        self.assertEqual(self.writes,[])
    def test_empty_preserves(self):
        self.source.update(description="",homepage=None,topics=[])
        self.tags=[{"name":"local"}]
        with patch.object(m,"request",side_effect=self.fake):
            self.assertEqual(m.sync_one(SOURCE,"g","t"),"unchanged")
        self.assertEqual(self.writes,[])
    def test_unsafe_topic_and_limit(self):
        self.assertEqual(m.select_labels("new",["f","e","d","c","b","a","x/","-a","x"*35]),["a","b","c","d","e"])
    def test_reject_readback_mismatch(self):
        def bad(*args,**kw):
            r=self.fake(*args,**kw)
            if kw.get("method")=="PATCH": self.dest["description"]="bad"
            return r
        with patch.object(m,"request",side_effect=bad):
            with self.assertRaisesRegex(RuntimeError,"read-back mismatch"):
                m.sync_one(SOURCE,"g","t")
        self.assertEqual(len(self.writes),1)

if __name__=="__main__": unittest.main()
