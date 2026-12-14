import json

from proveit.upgrade import facts


def test_package_of():
    p = facts.package_of
    assert p("@eslint") is None  # a lone scope with no name is not a package
    assert p("@eslint/js/sub") == "@eslint/js" and p("lodash/fp") == "lodash" and p("react") == "react"
    assert p("./x") is None and p("node:fs") is None and p("fs") is None and p("#internal") is None


def test_imports_find_static_dynamic_and_require():
    src = "import a from 'react';\nimport {b} from \"@x/y/z\";\nexport * from 'lodash';\nconst c = require('chalk');\nawait import('zod');\nimport './local.css';\nimport fs from 'fs';"
    assert [p for _, p in facts.imports("a.ts", src)] == ["react", "@x/y", "lodash", "chalk", "zod"]
    assert facts.imports("a.md", src) == []


def test_manifest_and_declared():
    m = facts.manifest("package.json", json.dumps({"name": "a", "dependencies": {"x": "^1"}, "devDependencies": {"y": "2"}, "workspaces": ["apps/*"]}))
    assert facts.declared([m]) == {"x", "y"} and m["workspaces"] == ["apps/*"]
    assert facts.manifest("package.json", "{not json") is None


def test_lockfiles():
    npm = json.dumps({"lockfileVersion": 3, "packages": {"": {}, "node_modules/eslint": {"version": "10.1.0"},
                                                          "node_modules/a/node_modules/@eslint/js": {"version": "9.0.0"}}})
    assert facts.lock("package-lock.json", npm)["resolved"] == {"eslint": ["10.1.0"], "@eslint/js": ["9.0.0"]}
    pnpm = "lockfileVersion: '9.0'\n\npackages:\n\n  '@eslint/js@9.39.5':\n    resolution: {}\n\n  eslint@10.17.0:\n    resolution: {}\n\nsnapshots:\n\n  eslint@10.17.0(jiti@2.2.0):\n    dependencies: {}\n"
    assert facts.lock("pnpm-lock.yaml", pnpm)["resolved"] == {"@eslint/js": ["9.39.5"], "eslint": ["10.17.0"]}
    yarn = '# yarn lockfile v1\n\n"@eslint/js@^9.0.0", "@eslint/js@^9.1.0":\n  version "9.5.0"\n\neslint@^10:\n  version "10.0.1"\n'
    assert facts.lock("yarn.lock", yarn)["resolved"] == {"@eslint/js": ["9.5.0"], "eslint": ["10.0.1"]}
    assert facts.lock("Gemfile.lock", "x") is None


def test_pins():
    got = facts.pins({".nvmrc": "v22.24.0\n", ".github/workflows/ci.yml": "      node-version: '20'\n"})
    assert got == {"node": "22.24.0"}


def test_malformed_manifest_fields_do_not_crash():
    m = facts.manifest("package.json", '{"name":"x","dependencies":"oops","engines":["node"],"scripts":null}')
    assert m["deps"] == {} and m["engines"] == {} and m["scripts"] == {}
