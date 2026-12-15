import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from .data import make_data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="proveit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("data", help="freeze questions.jsonl and corpus.jsonl from MuSiQue dev")
    d.add_argument("--n-tune", type=int, required=True)
    d.add_argument("--n-eval", type=int, required=True)
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--raw", type=Path, default=Path("data/raw/musique_validation.jsonl"))
    d.add_argument("--out", type=Path, default=Path("data"))
    i = sub.add_parser("ingest", help="extract paragraphs into a SelfGraph SQLite store and export a snapshot")
    i.add_argument("--split", choices=["tune", "eval"], default=None, help="default: all questions")
    i.add_argument("--extractor", required=True, help="provider spec, e.g. gemini:<model> or azure:<deployment>")
    i.add_argument("--store", type=Path, default=Path("results/graph.sqlite"))
    i.add_argument("--snapshot", type=Path, default=Path("results/snapshot.jsonl"))
    i.add_argument("--data", type=Path, default=Path("data"))
    i.add_argument("--cache", type=Path, default=Path("cache"))
    i.add_argument("--ledger", type=Path, default=Path("results/results.sqlite"))
    i.add_argument("--hydra-uri", default=None, help="write to HydraDB (bolt://host:7687; token in PROVEIT_HYDRA_TOKEN) instead of SQLite")
    i.add_argument("--namespace", default="default")
    i.add_argument("--mode", choices=["replay", "live", "fresh"], default="live", help="replay = cache only, $0, a miss is a failure")
    i.add_argument("--log", type=Path, default=None, help="ingest log path; default: <store>.ingest.sqlite")
    i.add_argument("--first-questions", type=int, default=None, help="pilot: only the first N questions by id")
    i.add_argument("--run-id", default="ingest")
    i.add_argument("--concurrency", type=int, default=4)
    i.add_argument("--cap-usd", type=float, default=None, help="hard spend cap; requires prices")
    r = sub.add_parser("recall", help="evidence recall of retrieval-only arms (no LLM, no key needed)")
    r.add_argument("--split", choices=["tune", "eval"], required=True)
    r.add_argument("--budget", type=int, required=True)
    r.add_argument("--data", type=Path, default=Path("data"))
    e = sub.add_parser("eval", help="run arms through the reader, score, write the report")
    e.add_argument("--split", choices=["tune", "eval"], required=True)
    e.add_argument("--arms", default="closed,bm25,dense,hybrid")
    e.add_argument("--reader", required=True, help="provider spec for the reader")
    e.add_argument("--embedder", default=None, help="provider spec for dense/hybrid")
    e.add_argument("--budget", type=int, required=True, help="context token budget (chars/4 units)")
    e.add_argument("--mode", choices=["replay", "live", "fresh"], default="replay")
    e.add_argument("--run-id", required=True)
    e.add_argument("--reference", default="hybrid")
    e.add_argument("--concurrency", type=int, default=4)
    e.add_argument("--cap-usd", type=float, default=None)
    e.add_argument("--data", type=Path, default=Path("data"))
    e.add_argument("--cache", type=Path, default=Path("cache"))
    e.add_argument("--results", type=Path, default=Path("results/results.sqlite"))
    e.add_argument("--store", type=Path, default=Path("results/graph.sqlite"),
                   help="SelfGraph SQLite store built by `ingest` (graph, graph+dense, plain, plain+dense arms)")
    e.add_argument("--r-max", type=int, default=30, help="max relations whose evidence the graph arms fetch")
    e.add_argument("--hydra-uri", default=None, help="dsge arm reads the graph from HydraDB (token in PROVEIT_HYDRA_TOKEN)")
    e.add_argument("--namespace", default="full")
    e.add_argument("--frozen", type=Path, default=Path("bench/frozen.json"), help="DSGE setting frozen by `proveit tune`")
    e.add_argument("--snapshot", type=Path, default=Path("results/snapshot.jsonl"), help="Evidence rows for the dsge-dict control")
    f = sub.add_parser("facts", help="save export_facts of a SQLite store to JSON (fast; HydraDB export takes ~30 min)")
    f.add_argument("--store", type=Path, default=Path("results/graph.sqlite"))
    f.add_argument("--out", type=Path, default=Path("results/facts.json"))
    g = sub.add_parser("gate", help="retrieval-only S4 gate: evidence recall of every arm, no reader LLM")
    g.add_argument("--split", choices=["tune", "eval"], default="tune")
    g.add_argument("--first-questions", type=int, default=None)
    g.add_argument("--budget", type=int, required=True)
    g.add_argument("--embedder", required=True)
    g.add_argument("--store", type=Path, default=Path("results/graph.sqlite"))
    g.add_argument("--hydra-uri", default=None, help="read the graph from HydraDB (token in PROVEIT_HYDRA_TOKEN)")
    g.add_argument("--namespace", default="default")
    g.add_argument("--facts", type=Path, default=None, help="facts JSON for the plain-store control (export_facts is very slow on HydraDB)")
    g.add_argument("--ingest-log", type=Path, default=None, help="default: <store>.ingest.sqlite; corpus is limited to its ok pids")
    g.add_argument("--data", type=Path, default=Path("data"))
    g.add_argument("--cache", type=Path, default=Path("cache"))
    g.add_argument("--ledger", type=Path, default=Path("results/results.sqlite"))
    g.add_argument("--run-id", default="gate")
    g.add_argument("--mode", choices=["replay", "live", "fresh"], default="live")
    g.add_argument("--r-max", type=int, default=30)
    g.add_argument("--seeds", default="embeddings")
    g.add_argument("--strategy", default="bfs")
    g.add_argument("--depth", type=int, default=3)
    t = sub.add_parser("tune", help="run the declared DSGE grid on the tune split and freeze the chosen setting")
    t.add_argument("--embedder", required=True)
    t.add_argument("--budget", type=int, default=1000)
    t.add_argument("--hydra-uri", required=True, help="graph is read from HydraDB (token in PROVEIT_HYDRA_TOKEN)")
    t.add_argument("--namespace", default="full")
    t.add_argument("--ingest-log", type=Path, default=Path("results/graph-gate.ingest.sqlite"))
    t.add_argument("--data", type=Path, default=Path("data"))
    t.add_argument("--cache", type=Path, default=Path("cache"))
    t.add_argument("--ledger", type=Path, default=Path("results/results.sqlite"))
    t.add_argument("--out", type=Path, default=Path("bench"))
    t.add_argument("--run-id", default="tune")
    v = sub.add_parser("serve", help="run the demo API and page (needs the graph in HydraDB and provider env vars)")
    v.add_argument("--reader", required=True)
    v.add_argument("--embedder", required=True)
    v.add_argument("--hydra-uri", help="HydraDB bolt uri; omit with --snapshot to read the graph from a snapshot file")
    v.add_argument("--snapshot", type=Path, help="Evidence rows (JSONL): serve the plain-dict control graph, no HydraDB (local viewing)")
    v.add_argument("--namespace", default="full")
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8000)
    v.add_argument("--data", type=Path, default=Path("data"))
    v.add_argument("--cache", type=Path, default=Path("cache"))
    v.add_argument("--ledger", type=Path, default=Path("results/demo-ledger.sqlite"))
    v.add_argument("--frozen", type=Path, default=Path("bench/frozen.json"))
    v.add_argument("--ingest-log", type=Path, default=Path("results/graph-gate.ingest.sqlite"))
    v.add_argument("--cap-usd", type=float, default=5.0, help="stop admitting provider calls after this settled spend threshold")
    v.add_argument("--rate-per-min", type=int, default=10)
    v.add_argument("--screen-example", action="append", default=[], help="person name shown as a clickable example on the screening panel (repeat)")
    v.add_argument("--behind-proxy", action="store_true", help="trust X-Forwarded-For (per-visitor rate limit behind Caddy); only when the app port is reachable by the proxy alone")
    v.add_argument("--cors-origin", action="append", default=[], help="origin allowed to call the API, e.g. https://<user>.github.io (repeatable)")
    v.add_argument("--outcomes-run", help="eval run id in results/results.sqlite: sample questions are real graph-won / vector-won outcomes")
    v.add_argument("--results-db", default="results/results.sqlite")
    v.add_argument("--examples-split", default="tune", help="split the sample questions come from; falls back to all questions")
    x = sub.add_parser("export-static", help="static site for GitHub Pages: the page plus recorded answers to the sample questions, read from a running `serve`")
    x.add_argument("--from", dest="src", default="http://127.0.0.1:8077", help="running demo server to record from")
    x.add_argument("--out", type=Path, default=Path("site"))
    x.add_argument("--live-api", default=None, help="public URL of the live server the page should try; omit for replay only")
    w = sub.add_parser("data2wiki", help="freeze a fixed-seed 2WikiMultihopQA dev sample (all split=eval, no tuning on it)")
    w.add_argument("--raw", type=Path, default=Path("data2wiki/raw/dev.jsonl"))
    w.add_argument("--out", type=Path, default=Path("data2wiki"))
    w.add_argument("--n", type=int, default=500)
    w.add_argument("--seed", type=int, default=0)
    w.add_argument("--exclude", type=Path, nargs="*", default=[], help="questions.jsonl of earlier samples; their ids are not drawn")
    m = sub.add_parser("data-mhrag", help="freeze the seeded, chunk-capped MultiHop-RAG subset with a tune/eval split (bench/prereg-mhrag.md)")
    m.add_argument("--raw", type=Path, default=Path("data_mhrag/raw"))
    m.add_argument("--out", type=Path, default=Path("data_mhrag"))
    m.add_argument("--seed", type=int, default=0)
    m.add_argument("--max-chunks", type=int, required=True, help="extraction budget: most chunks the kept articles may have")
    m.add_argument("--n-tune", type=int, default=200)
    v = sub.add_parser("data-vqs", help="freeze VersionQA-Software (pinned revision) with a seeded dev/test split (bench/prereg-vqs.md)")
    v.add_argument("--repo", type=Path, default=Path("data_vqs/raw"), help="checkout of the dataset repo at the pinned revision")
    v.add_argument("--out", type=Path, default=Path("data_vqs"))
    v.add_argument("--seed", type=int, default=0)
    v.add_argument("--n-dev", type=int, default=150)
    a = ap.parse_args(argv)
    if a.cmd == "export-static":
        from .export import export_static

        print(json.dumps(export_static(a.src, a.out, a.live_api), indent=2))
    elif a.cmd == "data2wiki":
        from .data_2wiki import make_data as make_2wiki

        print(json.dumps(make_2wiki(a.raw, a.out, a.n, a.seed, a.exclude), indent=2))
    elif a.cmd == "data-mhrag":
        from .data_mhrag import make_data as make_mhrag

        print(json.dumps(make_mhrag(a.raw, a.out, seed=a.seed, max_chunks=a.max_chunks, n_tune=a.n_tune), indent=2))
    elif a.cmd == "data-vqs":
        from .data_vqs import make_data as make_vqs

        print(json.dumps(make_vqs(a.repo, a.out, seed=a.seed, n_dev=a.n_dev), indent=2))
    elif a.cmd == "serve":
        asyncio.run(_serve(a))
    elif a.cmd == "tune":
        print(asyncio.run(_tune(a)))
    elif a.cmd == "facts":
        print(asyncio.run(_facts(a)))
    elif a.cmd == "gate":
        print(asyncio.run(_gate(a)))
    elif a.cmd == "recall":
        print(json.dumps(_recall(a), indent=2))
    elif a.cmd == "eval":
        print(asyncio.run(_eval(a)))
    elif a.cmd == "data":
        print(json.dumps(make_data(a.raw, a.out, a.n_tune, a.n_eval, a.seed), indent=2))
    elif a.cmd == "ingest":
        print(json.dumps(asyncio.run(_ingest(a)), indent=2))
    return 0


async def _ingest(a) -> dict:
    # imported here so `make data` works without selfgraph installed
    from selfgraph import SelfGraph, SQLiteStore

    from .gateway import Gateway, Ledger, SelfGraphLLM, make_provider
    from .ingest import LLM_TASKS, IngestLog, export_snapshot_file, ingest, load_jsonl, pids_for_split

    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))  # {"gemini:model": [usd_per_m_in, usd_per_m_out]}
    questions = load_jsonl(a.data / "questions.jsonl")
    corpus = {c["pid"]: c for c in load_jsonl(a.data / "corpus.jsonl")}
    ledger = Ledger(a.ledger)
    gw = Gateway(cache_dir=a.cache, ledger=ledger, run_id=a.run_id, mode=a.mode, cap_usd=a.cap_usd,
                 concurrency=a.concurrency)
    llm = SelfGraphLLM(gw, make_provider(a.extractor, prices))
    log = IngestLog(a.log or a.store.with_suffix(".ingest.sqlite"))
    if a.hydra_uri:
        from selfgraph import HydraDBStore

        store = HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"])
    else:
        store = SQLiteStore(str(a.store))
    async with SelfGraph(store=store, namespace=a.namespace, llm=llm, llm_tasks=LLM_TASKS) as g:
        rep = await ingest(g, corpus, pids_for_split(questions, a.split, a.first_questions), log, concurrency=a.concurrency)
        if not a.hydra_uri:  # HydraDB export takes ~30 minutes and times out on a large graph; export from SQLite instead
            rep["snapshot_sha256"] = await export_snapshot_file(g, a.snapshot)
    rep["llm"] = ledger.totals(a.run_id)
    return rep



def _recall(a) -> dict:
    from statistics import mean

    from .ingest import load_jsonl
    from .metrics import evidence
    from .retrievers import Bm25

    qs = [q for q in load_jsonl(a.data / "questions.jsonl") if q["split"] == a.split]
    bm = Bm25(load_jsonl(a.data / "corpus.jsonl"))
    out = {}
    for hops in [None, 2, 3, 4]:
        sub = [q for q in qs if hops is None or q["hops"] == hops]
        if not sub:
            continue
        ev = [evidence(asyncio.run(bm.retrieve(q["question"], a.budget)).pids, q["gold_pids"]) for q in sub]
        out["all" if hops is None else f"{hops}hop"] = {"n": len(sub), "recall": round(mean(e[0] for e in ev), 3),
                                                      "all_gold": round(mean(e[1] for e in ev), 3)}
    return {"arm": "bm25", "budget_tokens": a.budget, "split": a.split, **out}


async def _eval(a) -> str:
    import hashlib

    from .gateway import Gateway, Ledger, make_provider
    from .harness import Results, run_eval
    from .ingest import load_jsonl
    from .report import build_report
    from .retrievers import Bm25, ClosedBook, Dense, Dense2Hop, Hybrid

    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    qs = [q for q in load_jsonl(a.data / "questions.jsonl") if q["split"] == a.split]
    corpus = load_jsonl(a.data / "corpus.jsonl")
    manifest = json.loads((a.data / "manifest.json").read_text(encoding="utf-8"))
    data_hash = hashlib.sha256(json.dumps(manifest["sha256"], sort_keys=True).encode()).hexdigest()
    names = a.arms.split(",")
    if {"dense", "hybrid"} & set(names) and not a.embedder:
        raise SystemExit("--embedder is required for dense/hybrid")
    gw = Gateway(cache_dir=a.cache, ledger=Ledger(a.results), run_id=a.run_id, mode=a.mode,
                 cap_usd=a.cap_usd, concurrency=a.concurrency)
    reader = make_provider(a.reader, prices)
    arms: dict = {"closed": ClosedBook(), "bm25": Bm25(corpus)}
    if a.embedder:
        emb = make_provider(a.embedder, prices)
        arms["dense"] = await Dense.build(corpus, gw, emb)
        arms["hybrid"] = Hybrid(arms["bm25"], arms["dense"])
        arms["dense-2hop"] = Dense2Hop(arms["dense"], gw, reader)
    graph_arms ={"graph", "graph+dense", "plain", "plain+dense"}
    dsge_names = {"dsge", "dsge-dict", "dsge-fact", "dsge-fact-hydra", "dsge-2hop", "dsge-route"} & set(names)
    store = None
    if dsge_names:
        from .dsge import DSGE, DictIndex, HydraIndex, evidence_rows

        if not a.embedder:
            raise SystemExit("dsge arms need --embedder")
        fz = json.loads(a.frozen.read_text(encoding="utf-8"))
        if a.split != "tune" and fz.get("selected_on") != "tune":
            raise SystemExit("frozen.json was not selected on the tune split")
        kw = dict(seeds=fz["seeds"], lam=fz["lam"], hub_cap=fz["hub_cap"])
        if "dsge-dict" in dsge_names:
            arms["dsge-dict"] = DSGE(arms["dense"], DictIndex(evidence_rows(a.snapshot)), name="dsge-dict", **kw)
        link = None
        if {"dsge-fact", "dsge-fact-hydra"} & dsge_names:  # question-to-graph link, setting frozen on w2 (bench/prereg-link.md)
            from .dsge import FactLink, link_items

            fl = json.loads(Path("bench/frozen-link.json").read_text(encoding="utf-8"))
            link = await FactLink.build(link_items(a.snapshot, fl["unit"]), gw, emb, fl["k"],
                                        cache=Path(f"results/link-{a.namespace}-{fl['unit']}.npz"))
        if {"dsge-2hop", "dsge-route"} & dsge_names:  # graph expansion on the follow-up query, variant frozen on w2 (bench/prereg-2hop.md)
            from .dsge import DSGE2Hop, DSGERoute

            v = json.loads(Path("bench/frozen-2hop.json").read_text(encoding="utf-8"))["variant"]
            plain = DSGE(arms["dense"], DictIndex(evidence_rows(a.snapshot)), **kw)
            arms["dsge-2hop"] = DSGE2Hop(arms["dense-2hop"], plain, v)
            arms["dsge-route"] = DSGERoute(plain, arms["dsge-2hop"])
        if "dsge-fact" in dsge_names:
            arms["dsge-fact"] = DSGE(arms["dense"], DictIndex(evidence_rows(a.snapshot)), name="dsge-fact", link=link, **kw)
        if {"dsge", "dsge-fact-hydra"} & dsge_names:
            if not a.hydra_uri:
                raise SystemExit("the HydraDB arms read HydraDB: pass --hydra-uri")
            from selfgraph import HydraDBStore, SelfGraph

            store = SelfGraph(store=HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"]), namespace=a.namespace)
            await store.__aenter__()
            if "dsge" in dsge_names:
                arms["dsge"] = DSGE(arms["dense"], HydraIndex(store.run_cypher, a.namespace), name="dsge", **kw)
            if "dsge-fact-hydra" in dsge_names:
                arms["dsge-fact-hydra"] = DSGE(arms["dense"], HydraIndex(store.run_cypher, a.namespace),
                                               name="dsge-fact-hydra", link=link, **kw)
    unknown = [n for n in names if n not in arms and n not in graph_arms]
    if unknown:
        raise SystemExit(f"unknown or unavailable arms: {unknown}")
    sg = None
    if graph_arms & set(names):
        if not a.embedder:
            raise SystemExit("graph and plain arms need --embedder (seeds and the dense fill)")
        from selfgraph import SelfGraph, SQLiteStore

        from .gateway import SelfGraphEmbedder
        from .graph_retriever import GraphRetriever, PlainStore

        by_pid = {c["pid"]: c for c in corpus}
        sg = SelfGraph(store=SQLiteStore(str(a.store)), embedder=SelfGraphEmbedder(gw, emb))
        await sg.__aenter__()
        await sg.retrieve("warm up entity embeddings", seeds="embeddings")  # lazy embeds are written once, before concurrency
        facts = await sg.export_facts()
        arms["graph"] = GraphRetriever(sg, by_pid, name="graph", r_max=a.r_max)
        arms["graph+dense"] = GraphRetriever(sg, by_pid, name="graph+dense", fill=arms["dense"].passages, r_max=a.r_max)
        arms["plain"] = PlainStore(facts, by_pid, name="plain", r_max=a.r_max)
        arms["plain+dense"] = PlainStore(facts, by_pid, name="plain+dense", fill=arms["dense"].passages, r_max=a.r_max)
        unknown = [n for n in names if n not in arms]
        if unknown:
            raise SystemExit(f"unknown or unavailable arms: {unknown}")
    results = Results(a.results)
    results.start_run(a.run_id, {"arms": names, "reader": a.reader, "embedder": a.embedder, "budget": a.budget,
                                 "split": a.split, "mode": a.mode, "seed": manifest["seed"]}, data_hash, None)
    try:
        st = await run_eval(qs, [arms[n] for n in names], gw, reader, results, run_id=a.run_id,
                            budget_tokens=a.budget, concurrency=a.concurrency)
    finally:
        if sg is not None:
            await sg.__aexit__(None, None, None)
        if store is not None:
            await store.__aexit__(None, None, None)
    ref = a.reference if a.reference in names else names[-1]
    md = build_report(results.db, a.run_id, names, {q["id"]: q["hops"] for q in qs}, ref)
    out = a.results.parent / f"report-{a.run_id}.md"
    out.write_text(md, encoding="utf-8")
    return f"{st}\nreport: {out}\n\n{md}"


async def _facts(a) -> str:
    from selfgraph import SelfGraph, SQLiteStore

    async with SelfGraph(store=SQLiteStore(str(a.store)), llm=None) as sg:
        facts = await sg.export_facts()
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(facts, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return f"{len(facts['entities'])} entities, {len(facts['relations'])} relations -> {a.out}"


async def _gate(a) -> str:
    """Retrieval-only comparison on the pids that were actually ingested, so every arm searches the same text."""
    from statistics import mean

    from selfgraph import SelfGraph, SQLiteStore

    from .gateway import Gateway, Ledger, SelfGraphEmbedder, make_provider
    from .graph_retriever import GraphRetriever, PlainStore
    from .ingest import IngestLog, load_jsonl, pids_for_split
    from .metrics import evidence
    from .retrievers import Bm25, Dense, Hybrid

    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    qs = sorted((q for q in load_jsonl(a.data / "questions.jsonl") if q["split"] == a.split), key=lambda q: q["id"])
    qs = qs[:a.first_questions]
    ok = IngestLog(a.ingest_log or a.store.with_suffix(".ingest.sqlite")).done()
    want = set(pids_for_split(qs, None))
    if want - ok:
        raise SystemExit(f"{len(want - ok)} candidate pids of these questions are not ingested; run ingest first")
    corpus = [c for c in load_jsonl(a.data / "corpus.jsonl") if c["pid"] in ok]
    by_pid = {c["pid"]: c for c in corpus}
    gw = Gateway(cache_dir=a.cache, ledger=Ledger(a.ledger), run_id=a.run_id, mode=a.mode)
    emb = make_provider(a.embedder, prices)
    bm, dn = Bm25(corpus), await Dense.build(corpus, gw, emb)
    arms = {"bm25": bm, "dense": dn, "hybrid": Hybrid(bm, dn)}
    if a.hydra_uri:
        from selfgraph import HydraDBStore

        store = HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"])
    else:
        store = SQLiteStore(str(a.store))
    async with SelfGraph(store=store, namespace=a.namespace, embedder=SelfGraphEmbedder(gw, emb)) as sg:
        facts = json.loads(a.facts.read_text(encoding="utf-8")) if a.facts else await sg.export_facts()
        kw = dict(seeds=a.seeds, strategy=a.strategy, depth=a.depth, r_max=a.r_max)
        if a.seeds == "seeder":  # our numpy seeder; SelfGraph's embedding tier does not fit in RAM at 35k entities
            from .graph_retriever import EntitySeeder

            kw["seeder"] = await EntitySeeder.build(facts["entities"], gw, emb, a.store.with_suffix(".entities.npz"))
        else:
            await sg.retrieve("warm up entity embeddings", seeds=a.seeds)
        arms["graph"] = GraphRetriever(sg, by_pid, name="graph", **kw)
        arms["graph+dense"] = GraphRetriever(sg, by_pid, name="graph+dense", fill=dn.passages, **kw)
        arms["plain"] = PlainStore(facts, by_pid, name="plain", r_max=a.r_max)
        arms["plain+dense"] = PlainStore(facts, by_pid, name="plain+dense", fill=dn.passages, r_max=a.r_max)
        rows = {}
        for name, arm in arms.items():
            ev = []
            for q in qs:
                ctx = await arm.retrieve(q["question"], a.budget)
                ev.append((q["hops"], *evidence(ctx.pids, q["gold_pids"]), ctx.trace.get("no_seeds", False), ctx.tokens))
            rows[name] = ev
    out = [f"questions={len(qs)} corpus={len(corpus)} budget={a.budget} seeds={a.seeds} strategy={a.strategy} depth={a.depth} r_max={a.r_max}",
           f"{'arm':<12} {'recall':>7} {'all-gold':>9} {'no-seeds':>9} {'tokens':>7}  by hop (all-gold)"]
    for name, ev in rows.items():
        hops = sorted({e[0] for e in ev})
        per = " ".join(f"{h}h={mean(e[2] for e in ev if e[0] == h):.2f}" for h in hops)
        out.append(f"{name:<12} {mean(e[1] for e in ev):>7.3f} {mean(e[2] for e in ev):>9.3f} "
                   f"{sum(e[3] for e in ev):>9} {mean(e[4] for e in ev):>7.0f}  {per}")
    return "\n".join(out)


async def _serve(a) -> None:
    import uvicorn
    from selfgraph import HydraDBStore, SelfGraph

    from .app import Service, create_app, pick_examples
    from .dsge import DSGE, HydraIndex
    from .gateway import Gateway, Ledger, make_provider
    from .ingest import IngestLog, load_jsonl
    from .retrievers import Dense

    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    missing = [s for s in (a.reader, a.embedder) if s not in prices]
    if a.cap_usd and missing:  # a spend cap cannot be enforced without prices: fail now, not on the first visitor's question
        raise SystemExit(f"serve has --cap-usd {a.cap_usd} but PROVEIT_PRICES lacks {missing}; set PROVEIT_PRICES='{{\"spec\": [usd_per_m_in, usd_per_m_out]}}'")
    ok = IngestLog(a.ingest_log).done()
    corpus = [c for c in load_jsonl(a.data / "corpus.jsonl") if c["pid"] in ok]
    qs = load_jsonl(a.data / "questions.jsonl")
    examples = pick_examples(qs, a.examples_split, 10)
    if a.outcomes_run:
        from .app import outcome_examples
        examples = outcome_examples(a.results_db, a.outcomes_run, qs) or examples
    fz = json.loads(a.frozen.read_text(encoding="utf-8"))
    gw = Gateway(cache_dir=a.cache, ledger=Ledger(a.ledger), run_id="demo", mode="live", cap_usd=a.cap_usd,
                 concurrency=4, max_retries=0, record_error_detail=False)
    dn = await Dense.build(corpus, gw, make_provider(a.embedder, prices, timeout=20))
    async def run(index, backend: str, chain=None, screener=None) -> None:
        graph = DSGE(dn, index, seeds=fz["seeds"], lam=fz["lam"], hub_cap=fz["hub_cap"])
        by_pid = {c["pid"]: c for c in corpus}
        svc = Service(dn, graph, gw, reader=make_provider(a.reader, prices, timeout=25), corpus=by_pid,
                      examples=examples, budget=fz["budget"], backend=backend, chain=chain, screener=screener,
                      screen_examples=[n for n in a.screen_example if screener and screener.find(n)])

        async def ready() -> bool:
            pids = list(by_pid)[:5]
            return bool(pids and any((await index.mentions(pids)).values()))

        app = create_app(svc, a.rate_per_min, tuple(a.cors_origin), ready=ready)
        await uvicorn.Server(uvicorn.Config(app, host=a.host, port=a.port, log_level="info",
                                            proxy_headers=a.behind_proxy, forwarded_allow_ips="127.0.0.1,::1")).serve()

    if a.snapshot:
        from .dsge import DictIndex, evidence_rows
        await run(DictIndex(evidence_rows(a.snapshot)), "dict")
        return
    if not a.hydra_uri:
        raise SystemExit("serve needs --hydra-uri or --snapshot")
    async with SelfGraph(store=HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"]), namespace=a.namespace) as sg:
        from .chain import ChainExplainer

        index = HydraIndex(sg.run_cypher, a.namespace)
        from .screen import Screener

        screener = await Screener.build(sg.run_cypher, a.namespace, {c["pid"]: c for c in corpus})
        await run(index, "hydradb", ChainExplainer(sg.run_cypher, index, a.namespace), screener)


async def _tune(a) -> str:
    """Declared grid on the TUNE split only, graph read from HydraDB. Writes bench/tune-grid.md and bench/frozen.json.
    The eval split is never read here."""
    from statistics import mean, median

    from selfgraph import HydraDBStore, SelfGraph

    from .dsge import DSGE, GRID, HydraIndex, select
    from .gateway import Gateway, Ledger, make_provider
    from .ingest import IngestLog, load_jsonl
    from .metrics import evidence
    from .retrievers import Dense

    prices = json.loads(os.environ.get("PROVEIT_PRICES", "{}"))
    qs = sorted((q for q in load_jsonl(a.data / "questions.jsonl") if q["split"] == "tune"), key=lambda q: q["id"])
    ok = IngestLog(a.ingest_log).done()
    corpus = [c for c in load_jsonl(a.data / "corpus.jsonl") if c["pid"] in ok]
    gw = Gateway(cache_dir=a.cache, ledger=Ledger(a.ledger), run_id=a.run_id, mode="replay")
    dn = await Dense.build(corpus, gw, make_provider(a.embedder, prices))
    store = HydraDBStore(a.hydra_uri, auth=os.environ["PROVEIT_HYDRA_TOKEN"])
    results, rows = {}, []
    async with SelfGraph(store=store, namespace=a.namespace) as sg:
        index = HydraIndex(sg.run_cypher, a.namespace)
        for name, arm in [("dense", DSGE(dn, index, seeds=5, lam=0.0))] + [
                (f"S={s} lam={lam} hub={h}", DSGE(dn, index, seeds=s, lam=lam, hub_cap=h)) for s, lam, h in GRID]:
            ev, lat = [], []
            for q in qs:
                ctx = await arm.retrieve(q["question"], a.budget)
                ev.append(evidence(ctx.pids, q["gold_pids"]))
                lat.append(ctx.latency_ms)
            row = (name, mean(e[0] for e in ev), mean(e[1] for e in ev), median(lat))
            rows.append(row)
            if name != "dense":
                results[GRID[len(results)]] = row[2]
    chosen = select(results)
    a.out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((a.data / "manifest.json").read_text(encoding="utf-8"))
    (a.out / "frozen.json").write_text(json.dumps({
        "seeds": chosen[0], "lam": chosen[1], "hub_cap": chosen[2], "budget": a.budget, "selected_on": "tune",
        "tune_all_gold": results[chosen], "n_tune": len(qs), "data_manifest": manifest,
        "rule": "max tune all-gold; ties: fewer seeds, smaller lambda, smaller hub cap"}, indent=2), encoding="utf-8")
    md = [f"# Tune grid (split=tune, n={len(qs)}, budget={a.budget} tokens, graph read from HydraDB `{a.namespace}`)", "",
          "| setting | evidence recall | all-gold | retrieval p50 ms |", "|---|---|---|---|"]
    md += [f"| {n} | {r:.3f} | {g:.3f} | {m:.0f} |" for n, r, g, m in rows]
    md += ["", f"Chosen (frozen in `frozen.json`): seeds={chosen[0]}, lambda={chosen[1]}, hub cap={chosen[2]}."]
    (a.out / "tune-grid.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return "\n".join(md)


if __name__ == "__main__":
    sys.exit(main())
