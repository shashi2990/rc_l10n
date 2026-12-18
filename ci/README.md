# CI results

Open the repository's **Actions** tab, select a workflow run, then open **Summary**. The CI job summary shows check outcomes and test case counts (when available). Scroll to **Artifacts**, download the CI results ZIP, extract it, and open `report.html` in your browser. The ZIP also contains `summary.md` and raw JUnit XML or TRX files produced by the test runner. Artifacts are retained for 14 days.

A report is attempted even when a test step fails. Test failures still fail the CI job. Missing test files are marked unavailable; they are not counted as passed.

Reports describe the actual execution scope: offline unit or mocked tests do not establish live browser, device, load or production API coverage. See individual workflow steps for detailed failure logs.
