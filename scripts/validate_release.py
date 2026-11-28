#!/usr/bin/env python3
"""Validate the canonical version, the Helm chart's versions and, when supplied, the release tag.

Runs before dependencies are installed, so it reads Chart.yaml without PyYAML.
"""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "agent_server"))
from version import VERSION


def chart_field(text: str, key: str) -> str | None:
    match = re.search(rf"^{key}:[ \t]*([\"']?)([^\"'\s#]+)\1[ \t]*(?:#.*)?$", text, re.MULTILINE)
    return match.group(2) if match else None


parser = argparse.ArgumentParser()
parser.add_argument("--tag")
parser.add_argument("--chart", type=Path, default=ROOT / "deploy" / "helm" / "hermes-agent" / "Chart.yaml")
args = parser.parse_args()
if args.tag is not None and args.tag != f"v{VERSION}":
    parser.error(f"release tag must be v{VERSION}; got {args.tag!r}")
# The chart's default image tag is its appVersion, and the Release workflow publishes
# the image as VERSION and the chart as its version, so all three must agree.
chart = args.chart.read_text()
for key in ("version", "appVersion"):
    value = chart_field(chart, key)
    if value != VERSION:
        parser.error(f"{args.chart.name} {key} must be {VERSION} (VERSION); got {value!r}")
print(VERSION)
