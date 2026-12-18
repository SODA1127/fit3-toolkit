# SPDX-License-Identifier: Apache-2.0
"""test_docs_sync.py: docsfile.py and docs_sync.py against a stand-in watch (mock_watch.py)."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import f3_flash as F, docsfile as D, docs_sync as S
from mock_watch import Watch
res = []
def ok(name, cond, obs=""): res.append(bool(cond)); print("%s %s %s" % ("PASS" if cond else "FAIL", name, "" if cond else obs))
j = F.Journal(None, say=lambda m: None); wd = tempfile.mkdtemp()
def doc(slot, text, title, kind="md"):
    b = D.fit(text); p = os.path.join(wd, "d%d" % slot); open(p, "wb").write(b); return {"slot": slot, "kind": kind, "size": len(b), "title": title, "path": p}
a, b = doc(0, "# 회의\n", "회의록"), doc(3, "x" * 100, "긴 글", "pdf")
w = Watch(); S.sync(w.connect, j, [a, b], 1, [0, 3], pause=lambda s: None)
ok("the documents first, then the index: only those paths", w.paths == {"/user/doc0.txt", "/user/doc3.txt", D.INDEX} and w.fs["/user/doc3.txt"] == b"x" * 100, w.paths)
ok("the index names them", [d["title"] for d in D.decode_index(w.fs[D.INDEX])["docs"]] == ["회의록", "긴 글"])
n = w.connections; S.sync(w.connect, j, [b], 2, [], pause=lambda s: None)
ok("a document taken off: one session, the index only", w.connections == n + 1 and len(D.decode_index(w.fs[D.INDEX])["docs"]) == 1)
ok("a long text is cut with a note, at a character", len(D.fit("가" * 30000)) <= D.MAX_DOC and D.fit("가" * 30000).decode().endswith(D.CUT_NOTE))
try: D.encode_index([a, dict(b, slot=0)], 1); ok("two documents in one slot are refused", False)
except ValueError: ok("two documents in one slot are refused", True)
try: D.doc_path(8); ok("a slot past 7 has no path", False)
except ValueError: ok("a slot past 7 has no path", True)
md = D.md_text("# 제목\n본문 **굵게** [링크](http://x)\n- [x] 끝\n```\ncode\n```\n")
ok("Markdown as text: the marks out, the structure kept", md == "# 제목\n본문 굵게 링크\n- [x] 끝\n  code\n", repr(md))
w = Watch(); c = doc(0, "새 글", "새 문서")
S.sync(w.connect, j, [c, b], 7, [0], shown=[0, 3], pause=lambda s: None)
ok("rewriting a slot the watch lists: off its list first, then written, then listed (seq + 1)", w.paths == {"/user/doc0.txt", D.INDEX} and D.decode_index(w.fs[D.INDEX])["seq"] == 8, w.paths)
print("%d/%d passed" % (sum(res), len(res))); sys.exit(0 if all(res) else 1)
