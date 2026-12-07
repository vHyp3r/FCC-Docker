#!/usr/bin/env python3
"""Render a Trivy JSON report as Markdown for the GitHub job summary.

Called by .github/workflows/docker.yml. This is reporting only, so it never
raises: a missing or unreadable report is described in the output and the
process still exits 0.

``--previous <report>`` adds the change against the baseline run, so a weekly
rebuild shows whether the numbers actually moved.
"""

import collections
import json
import re
import sys

SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
DETAIL_LIMIT = 40
LIST_LIMIT = 10


def version_key(version):
    """Sortable key for version strings such as 2.9.2 or 3.5.10-1~deb13u1."""
    return [
        (1, int(chunk), "") if chunk.isdigit() else (0, 0, chunk)
        for chunk in re.findall(r"\d+|\D+", version or "")
    ]


def load_report(path):
    # Split deliberately: ruff 0.17.5's formatter turns ``except (A, B):`` into
    # the invalid ``except A, B:``, so a single-type clause per handler is used.
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError:
        return None
    except ValueError:
        return None


def source_of(target):
    """Group Trivy's report targets into the place the package comes from."""
    target = target or "unknown"
    if "(debian" in target or "(ubuntu" in target or "(alpine" in target:
        return "Base image and apt packages"
    if "node_modules" in target or target == "Node.js":
        return "Node packages"
    if target == "Python":
        return "Python packages"
    return target


def collect(report):
    """Unique findings keyed by CVE/package/version.

    Two interpreters ship in the image, so the same CVE is often reported
    against several package paths; the key collapses those into one finding.
    """
    findings = {}
    for result in report.get("Results") or []:
        source = source_of(result.get("Target"))
        for vuln in result.get("Vulnerabilities") or []:
            key = (
                vuln.get("VulnerabilityID"),
                vuln.get("PkgName"),
                vuln.get("InstalledVersion"),
            )
            # Trivy can emit a null or unexpected Severity; both the summary
            # line and SEVERITY_ORDER.index() assume one of the five names.
            severity = vuln.get("Severity")
            severity = severity.upper() if isinstance(severity, str) else "UNKNOWN"
            findings[key] = {
                "severity": severity if severity in SEVERITY_ORDER else "UNKNOWN",
                "cve": vuln.get("VulnerabilityID", "?"),
                "package": vuln.get("PkgName", "?"),
                "installed": vuln.get("InstalledVersion", "?"),
                "fixed": vuln.get("FixedVersion") or "",
                "source": source,
            }
    return findings


def parse_args(argv):
    args = list(argv)
    previous = None
    if "--previous" in args:
        index = args.index("--previous")
        if index + 1 < len(args):
            previous = args[index + 1]
        del args[index : index + 2]
    return (args[0] if args else "trivy.json"), previous


def delta(count):
    return f"+{count}" if count > 0 else str(count)


def print_change_list(title, findings, empty_note):
    print(f"<details><summary>{title} ({len(findings)})</summary>\n")
    if not findings:
        print(empty_note)
    else:
        print("| Severity | CVE | Package | Installed | Source |")
        print("| --- | --- | --- | --- | --- |")
        ordered = sorted(
            findings,
            key=lambda f: (SEVERITY_ORDER.index(f["severity"]), f["package"], f["cve"]),
        )
        for finding in ordered[:LIST_LIMIT]:
            print(
                f"| {finding['severity']} | {finding['cve']} | `{finding['package']}` "
                f"| {finding['installed']} | {finding['source']} |"
            )
        if len(ordered) > LIST_LIMIT:
            print(f"\n_{len(ordered) - LIST_LIMIT} more not shown._")
    print("\n</details>\n")


def main(argv):
    path, previous_path = parse_args(argv)
    report = load_report(path)
    if report is None:
        print("## Image vulnerabilities\n")
        print("Trivy did not produce a report for this run; see the scan step's log.\n")
        return

    findings = collect(report)
    previous = None
    if previous_path:
        previous_report = load_report(previous_path)
        if previous_report is not None:
            previous = collect(previous_report)

    by_severity = collections.Counter(f["severity"] for f in findings.values())
    fixed_by_severity = collections.Counter(
        f["severity"] for f in findings.values() if f["fixed"]
    )
    by_source = collections.Counter(f["source"] for f in findings.values())
    fixed_by_source = collections.Counter(
        f["source"] for f in findings.values() if f["fixed"]
    )

    total = len(findings)
    counts = ", ".join(
        f"{by_severity[s]} {s.lower()}" for s in SEVERITY_ORDER if by_severity.get(s)
    )
    print("## Image vulnerabilities\n")
    print(
        f"**{total}** unique findings in `{report.get('ArtifactName', 'the image')}`"
        f": {counts or 'none'}. Report only — this never blocks the build.\n"
    )

    if previous is None:
        if previous_path:
            print(
                "_No report from the earlier run was available, so this run has "
                "no baseline to compare against._\n"
            )
    else:
        previous_by_severity = collections.Counter(
            f["severity"] for f in previous.values()
        )
        print(
            f"Since the previous run on the default branch: **{delta(total - len(previous))}** "
            f"findings ({total} now, {len(previous)} then).\n"
        )

    if previous is None:
        print("| Severity | Unique | With a published fix |")
        print("| --- | ---: | ---: |")
    else:
        print("| Severity | Unique | Change | With a published fix |")
        print("| --- | ---: | ---: | ---: |")
    for severity in SEVERITY_ORDER:
        now = by_severity.get(severity, 0)
        before = previous_by_severity.get(severity, 0) if previous is not None else 0
        if not now and not before:
            continue
        fixed = fixed_by_severity.get(severity, 0)
        if previous is None:
            print(f"| {severity} | {now} | {fixed} |")
        else:
            print(f"| {severity} | {now} | {delta(now - before)} | {fixed} |")
    print()

    print("| Source | Findings | With a published fix |")
    print("| --- | ---: | ---: |")
    for source, count in by_source.most_common():
        print(f"| {source} | {count} | {fixed_by_source.get(source, 0)} |")
    print()

    if previous is not None:
        new = [f for k, f in findings.items() if k not in previous]
        cleared = [f for k, f in previous.items() if k not in findings]
        if new or cleared:
            print_change_list(
                "New since the previous run",
                new,
                "No finding is new in this run.",
            )
            print_change_list(
                "Gone since the previous run",
                cleared,
                "No finding disappeared in this run.",
            )

    actionable = [
        f
        for f in findings.values()
        if f["severity"] in ("CRITICAL", "HIGH") and f["fixed"]
    ]
    packages = collections.defaultdict(
        lambda: {"cves": 0, "severity": "UNKNOWN", "fixed": "", "source": ""}
    )
    for finding in actionable:
        key = (finding["package"], finding["installed"])
        group = packages[key]
        group["cves"] += 1
        group["source"] = finding["source"]
        group["fixed"] = max(group["fixed"], finding["fixed"], key=version_key)
        if SEVERITY_ORDER.index(finding["severity"]) < SEVERITY_ORDER.index(
            group["severity"]
        ):
            group["severity"] = finding["severity"]

    if packages:
        print(
            f"<details><summary>Critical and high CVEs with a fix: "
            f"{len(actionable)} across {len(packages)} packages</summary>\n"
        )
        print("| Severity | Package | Installed | Fixed in | CVEs | Source |")
        print("| --- | --- | --- | --- | ---: | --- |")
        ordered = sorted(
            packages.items(),
            key=lambda kv: (SEVERITY_ORDER.index(kv[1]["severity"]), kv[0][0]),
        )
        for (package, installed), group in ordered[:DETAIL_LIMIT]:
            print(
                f"| {group['severity']} | `{package}` | {installed} | {group['fixed']} "
                f"| {group['cves']} | {group['source']} |"
            )
        if len(ordered) > DETAIL_LIMIT:
            print(f"\n_{len(ordered) - DETAIL_LIMIT} more packages not shown._")
        print("\n</details>\n")

    unfixed = sum(1 for f in findings.values() if not f["fixed"])
    if unfixed:
        print(
            f"{unfixed} finding(s) have no patched version published yet, "
            "which is why the base-distro count stays high between releases."
        )


if __name__ == "__main__":
    main(sys.argv[1:])
