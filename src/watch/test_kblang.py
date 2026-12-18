# SPDX-License-Identifier: Apache-2.0
"""test_kblang.py: the keyboard layouts (kblang.py) are consistent: python3 -I src/watch/test_kblang.py
(the glyph checks need Roboto, found with fc-match or given in F3_KB_FONT, and a Korean font, found by mkfont.find_korean_font or given in F3_KB_FONT_KO; each is skipped without its font)"""
import os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.path.insert(0, os.path.join(HERE, "..", "assets"))
import kblang as K
ok = 0
def good(what):
    global ok; ok += 1; print("  ok  ", what)

assert len(K.LANG_CODES) == 69 and len(set(K.LANG_CODES)) == 69
good("69 language codes, as the firmware's table")
seen = {}
for n in K.LANGS:
    for i in K.ids_of(n):
        assert i not in seen, "system language %d (%s) belongs to %s and %s" % (i, K.LANG_CODES[i], seen[i], n); seen[i] = n
    assert K.ids_of(n), "%s matches no system language" % n
good("every layout matches at least one system language and none is claimed twice (%d of 69 ids covered)" % len(seen))
for n, (cap, pref, layout, extra) in K.LANGS.items():
    assert len(cap) == 2 and cap.isupper() and len(set(extra)) == len(extra)
    assert len(K.ROWS[layout][0]) <= 10 and len(K.ROWS[layout][1]) <= 10 and len(K.ROWS[layout][2]) <= 7
    assert len(extra) <= 20, "%s: the extra letters take at most two rows" % n
    if K.is_hangul(n): continue                                  # the pad of Korean is Cheonjiin, checked below
    g = K.groups(extra)
    assert len(g) == 10 and all(len(x.encode()) <= 23 for x in g), (n, g)
    assert all(c in "".join(g) for c in extra), "%s: an extra letter is in no multi-tap group" % n
    for i in range(2, 10): assert g[i].endswith(str(i)) and g[i].startswith(K.T9_BASE[i])
good("rows fit the keys, at most 20 extra letters, every extra letter has a multi-tap group, groups fit a key's buffer")
# Korean: Dubeolsik rows of jamo, the Cheonjiin pad, the shift pairs, and the jamo the keyboard types are the ones hangul.h composes
jamo = lambda c: 0x3131 <= ord(c) <= 0x3163 or ord(c) == 0x318d
assert K.is_hangul("ko") and [n for n in K.LANGS if K.is_hangul(n)] == ["ko"]
rows = "".join(K.rows_of("ko")); g = K.groups_of("ko")
assert len(set(rows)) == len(rows) == 26 and all(jamo(c) for c in rows), "the 19 + 7 keys of Dubeolsik, all jamo"
assert len(g) == 10 and g[1:4] == ["ㅣ", "ㆍ", "ㅡ"] and all(len(x.encode()) <= 23 and all(jamo(c) for c in x) for x in g), g
assert set("".join(g[4:]) + g[0]) == set("ㄱㅋㄲㄴㄹㄷㅌㄸㅂㅍㅃㅅㅎㅆㅈㅊㅉㅇㅁ"), "every initial consonant is on the pad"
assert all(K.upper(a, ["ko"]) == b and len(a.encode()) == len(b.encode()) == 3 for a, b in K.HANGUL_SHIFT.items()) and all(b in rows or b in K.HANGUL_SHIFT.values() for b in K.HANGUL_SHIFT.values())
h = K.header(["ko", "en"]); assert "#define KB_HANGUL 1" in h and '"KO", KB_IDS_ko' in h and ", 0, 1 }" in h and "#define KB_HANGUL" not in K.header(["en"])
assert set(K.hangul_chars(["ko"])) == set(rows) | set(K.HANGUL_SHIFT.values()) | {"ㆍ"} and not K.hangul_chars(list(n for n in K.LANGS if n != "ko"))
good("Korean: Dubeolsik rows and shift, the Cheonjiin pad covers every initial consonant, the header marks the layout and the build (KB_HANGUL)")
for n in K.LANGS:
    h = K.header([n]); assert "KB_LANGS" in h and "KB_NPAIRS" in h
    if K.is_hangul(n): continue
    for ch in K.LANGS[n][3]:
        u = K.upper(ch, [n])
        if u: assert len(ch.encode()) == 2 and len(u.encode()) in (1, 2), (n, ch, u)
good("capitals of the extra letters are one or two bytes, as the keyboard's table expects")
assert "İ" in K.alphabet(["tr"]) and "ı" in K.alphabet(["tr"]) and "İ" not in K.alphabet(["pl"])
good("the Turkish dotted capital is in the Turkish alphabet only")
import mkfont
ttf = os.environ.get("F3_KB_FONT") or subprocess.run(["fc-match", "-f", "%{file}", "Roboto:medium"], capture_output=True, text=True).stdout
latin = [c for c in K.alphabet(list(K.LANGS)) if c not in K.hangul_chars(list(K.LANGS))]
if os.path.exists(ttf) and "oboto" in os.path.basename(ttf):
    have = mkfont.ttf_codepoints(ttf); miss = [c for c in latin if ord(c) not in have]
    assert not miss, "Roboto lacks: %s" % miss; good("Roboto Medium has a glyph for every character of every layout but the jamo")
else: print("  skip: no Roboto found")
ko = os.environ.get("F3_KB_FONT_KO") or mkfont.find_korean_font()
if ko and os.path.exists(ko):
    have = mkfont.ttf_codepoints(ko); miss = [c for c in K.hangul_chars(list(K.LANGS)) if ord(c) not in have]
    assert not miss, "%s lacks: %s" % (os.path.basename(ko), miss); good("the Korean font (%s) has every jamo of the keys" % os.path.basename(ko))
else: print("  skip: no Korean font found")
print("%d checks passed" % ok)
