from proveit import support

PASSAGES = ["[nodejs | tls | versions 10.x]. `tls.createServer` accepts ecdhCurve. SSL_OP_CIPHER_SERVER_PREFERENCE makes the server "
            "choose the cipher. Added in v10.3.0."]


def test_terms_found_in_passages_are_not_flagged():
    r = support.check("In Node.js 10.3.0, SSL_OP_CIPHER_SERVER_PREFERENCE makes `tls.createServer` choose the cipher.", PASSAGES)
    assert r == {"checked": 3, "found": 3, "missing": []}


def test_invented_version_and_function_are_flagged():
    r = support.check("It was added in 12.4.1 and you call tls.makeServer or setEcdhCurve.", PASSAGES)
    assert set(r["missing"]) == {"12.4.1", "tls.makeServer", "setEcdhCurve"} and r["found"] == 0


def test_plain_prose_has_nothing_to_check():
    assert support.check("Not covered: the corpus has no such version. Refusing instead of guessing.", PASSAGES) is None
    assert support.check("No information provided", PASSAGES) is None


def test_v_prefix_and_case_are_ignored():
    assert support.check("Added in v10.3.0.", PASSAGES) == {"checked": 1, "found": 1, "missing": []}
    assert support.check("Use `ECDHCURVE`.", PASSAGES)["found"] == 1


def test_missing_list_is_capped():
    r = support.check(" ".join(f"{i}.{i}.1" for i in range(20, 40)), PASSAGES)
    assert r["checked"] == 20 and len(r["missing"]) == support.MAX_MISSING
