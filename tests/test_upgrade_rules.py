from proveit.upgrade import graph as G
from proveit.upgrade import rules as R


def snap(base_res, head_res, imports, base_decl=(), head_decl=(), pin=None):
    def man(d): return [{"path": "package.json", "name": "r", "deps": {}, "dev": {n: "*" for n in d}, "peer": {}, "optional": {}, "engines": {}}]
    lk = lambda r: {"package-lock.json": {"kind": "npm", "resolved": {k: list(v) for k, v in r.items()}}}
    return {"base": {"manifests": man(base_decl), "locks": lk(base_res), "imports": imports, "pins": {pin: pin} if pin else {}},
            "head": {"manifests": man(head_decl), "locks": lk(head_res)}}


def build(s, reg):
    if s["base"]["pins"]:
        s["base"]["pins"] = {"22.1.0": "22.1.0"}
    return G.DictGraph(G.rows(s, reg))


def test_r1_phantom_dependency_is_found_and_declared_one_is_not():
    s = snap({"eslint": ["9.0.0"], "@eslint/js": ["9.0.0"], "lodash": ["4.0.0"]}, {"eslint": ["10.0.0"], "lodash": ["4.0.0"]},
             [("a.js", "@eslint/js"), ("b.js", "lodash")], base_decl=["eslint"], head_decl=["eslint"])
    v = R.evaluate(build(s, {}), "eslint")
    assert v.state == "breaks" and [f.subject for f in v.findings] == ["@eslint/js"]
    s["base"]["manifests"][0]["dev"]["@eslint/js"] = "*"
    assert R.evaluate(build(s, {}), "eslint").state == "no_finding"


def test_r2_engines_and_r3_peers_with_preexisting_filtered():
    reg = {"eslint": {"10.0.0": {"peer": {}, "engines": {"node": ">=22.13"}, "deps": {}, "bin": True}},
           "plug": {"1.0.0": {"peer": {"eslint": "^7 || ^8 || ^9"}, "engines": {}, "deps": {}, "bin": False}},
           "old": {"1.0.0": {"peer": {"eslint": "^6"}, "engines": {}, "deps": {}, "bin": False}}}
    s = snap({"eslint": ["9.0.0"], "plug": ["1.0.0"], "old": ["1.0.0"]}, {"eslint": ["10.0.0"], "plug": ["1.0.0"], "old": ["1.0.0"]}, [],
             pin="22.1.0")
    v = R.evaluate(build(s, reg), "eslint")
    assert sorted(f.rule for f in v.findings) == ["R2", "R3"]
    assert [f.subject for f in v.findings if f.rule == "R3"] == ["plug"]


def test_abstains_when_unreadable_or_no_new_version():
    s = snap({"eslint": ["9.0.0"]}, {"eslint": ["9.0.0"]}, [])
    assert R.evaluate(build(s, {}), "eslint").state == "cannot_determine"
    assert R.evaluate(build(s, {}), "eslint", readable=False).state == "cannot_determine"


def test_parity_detects_difference():
    s = snap({"eslint": ["9.0.0"]}, {"eslint": ["10.0.0"]}, [])
    a = build(s, {}); b = build(s, {})
    assert G.parity(a, b, []) == []
    b._pin = "20.0.0"
    assert G.parity(a, b, []) == ["pin"]
