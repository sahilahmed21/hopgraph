"""Upgrade-impact: join a repo's facts with a release's facts to say what a dependency bump will break.

snapshot (fetch) -> facts (pure extractors) -> graph (SelfGraph, HydraDB or dict) -> rules (typed joins) -> report.
The outcome-scored evaluation lives in bench/upgrade and never imports a CI result into this package."""
