"""Render CI results from real JUnit/TRX records and workflow step outcomes.

No browser, network, credentials or raw failure messages are needed to render the report.
"""
import argparse
from collections import Counter
from html import escape
import os
from pathlib import Path
import glob
import xml.etree.ElementTree as ET

def local_name(element):
    return element.tag.rsplit("}", 1)[-1]

def read_results(path, kind):
    root = ET.parse(path).getroot()
    rows = []
    for case in root.iter():
        tag = local_name(case)
        if kind == "junit" and tag == "testcase":
            children = {local_name(child) for child in case}
            status = ("ERROR" if "error" in children else "FAILED" if "failure" in children
                      else "SKIPPED" if "skipped" in children else "PASSED")
            name = ".".join(filter(None, (case.get("classname"), case.get("name", "(unnamed)"))))
            rows.append((name, status))
        elif kind == "trx" and tag == "UnitTestResult":
            outcome = case.get("outcome", "").lower()
            status = {"passed": "PASSED", "failed": "FAILED", "error": "ERROR",
                      "timeout": "ERROR", "aborted": "ERROR", "notexecuted": "SKIPPED",
                      "inconclusive": "SKIPPED", "notrunnable": "ERROR"}.get(outcome, "UNKNOWN")
            rows.append((case.get("testName", "(unnamed)"), status))
    return rows

def md(value):
    return escape(str(value), quote=False).replace("|", "&#124;").replace("\r", " ").replace("\n", " ").replace("\x00", "")

def table(headers, rows):
    return ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |",
            *["| " + " | ".join(md(v) for v in row) + " |" for row in rows]]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--check", action="append", default=[], metavar="LABEL=OUTCOME")
    parser.add_argument("--junit", action="append", default=[])
    parser.add_argument("--trx", action="append", default=[])
    parser.add_argument("--output", default="ci-results")
    args = parser.parse_args()
    checks = []
    for item in args.check:
        label, outcome = item.rsplit("=", 1)
        checks.append((label, {"success":"PASSED", "failure":"FAILED", "skipped":"NOT RUN",
                              "cancelled":"CANCELLED"}.get(outcome, "UNAVAILABLE")))
    rows, notes = [], []
    for kind, patterns in (("junit", args.junit), ("trx", args.trx)):
        paths = set()
        for pattern in patterns:
            matches = glob.glob(pattern, recursive=True)
            if not matches:
                notes.append(f"No {kind.upper()} result file: {pattern}")
            paths.update(matches)
        for path in sorted(paths):
            try:
                parsed = read_results(path, kind)
                if not parsed:
                    notes.append(f"No test cases in {Path(path).name}")
                rows.extend(parsed)
            except (OSError, ET.ParseError):
                notes.append(f"Could not read {Path(path).name}")
    counts = Counter(status for _, status in rows)
    metrics = [(status, counts[status]) for status in ("PASSED", "FAILED", "ERROR", "SKIPPED", "UNKNOWN")]
    lines = ["# CI execution report", "", f"**Scope:** {md(args.scope)}", "",
             "## Workflow checks", "", *table(["Check","Outcome"], checks), "",
             "## Test execution", ""]
    if rows:
        lines += [f"**Total test cases: {len(rows)}**", "", *table(["Outcome","Count"], metrics), "",
                  *table(["Test case","Outcome"], rows[:60])]
        if len(rows) > 60:
            lines += ["", "Only the first 60 cases are shown; download the HTML report for all cases."]
    else:
        lines += ["No test case results were produced. This is not a passing functional test run."]
    lines += ["", *["- " + md(note) for note in notes], "", "Download the CI results artifact for the full HTML report and raw test XML when available.", ""]
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    summary = "\n".join(lines)
    (output / "summary.md").write_text(summary, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(summary + "\n")
    def html_table(headers, values):
        return ("<table><thead><tr>" + "".join(f"<th>{escape(str(h))}</th>" for h in headers)
                + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{escape(str(v))}</td>" for v in row)
                + "</tr>" for row in values) + "</tbody></table>")
    body = ("<h1>CI execution report</h1><p><b>Scope:</b> " + escape(args.scope) + "</p><h2>Workflow checks</h2>"
            + html_table(["Check", "Outcome"], checks) + "<h2>Test execution</h2>")
    if rows:
        body += f"<p>Total test cases: {len(rows)}</p>" + html_table(["Outcome", "Count"], metrics)
        body += html_table(["Test case", "Outcome"], rows)
    else:
        body += "<p>No test case results were produced. This is not a passing functional test run.</p>"
    body += "".join(f"<p>{escape(note)}</p>" for note in notes)
    html = ('<!doctype html><html lang="en"><meta charset="utf-8"><title>CI execution report</title>'
            '<style>body{font:16px system-ui;max-width:1100px;margin:40px auto;padding:0 20px;color:#172232}'
            'table{border-collapse:collapse;width:100%;margin:16px 0}th,td{border:1px solid #cbd5e1;padding:9px;text-align:left}'
            'th{background:#edf2f7}td{overflow-wrap:anywhere}h2{margin-top:32px}</style><body>' + body + '</body></html>')
    (output / "report.html").write_text(html, encoding="utf-8")

if __name__ == "__main__":
    main()
