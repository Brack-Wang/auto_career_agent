#!/usr/bin/env python3
"""Merge reviewed evidence, preserve canonical jobs, and build a local review page.

This is a renderer of human/agent-reviewed classifications, not a keyword detector.
Run after updating both explicit review files below. Never changes job choices.
"""
import collections
import hashlib
import html
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "auto_apply"))
from apply_core.inventory import (resolve_sensitivity_statuses, sensitivity_reviews,
                                  export_review_overrides, partition_sensitivity_reviews)

POOLS = {
    "confirmed_jobs.json": "原主清单",
    "open_not_eligible.json": "原条件不符清单",
    "pending_season.json": "原档期待确认清单",
}
REVIEWS = ["sensitivity_reviews/government.json",
           "sensitivity_reviews/export.json"]
OVERRIDES = "sensitivity_overrides.json"
LABELS = {"blocked_military_government": "军方 / 政府 · 不投",
          "hold_export_review": "出口审查 · 暂缓",
          "hold_sensitive_review": "敏感关联 · 待审"}
FIT = {"high": "高匹配", "medium": "中匹配", "low": "低匹配"}
RESEARCH = {"research": "研究岗", "applied_research": "应用研究",
            "research_engineering": "研究工程", "engineering": "工程岗"}


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def text(value):
    if isinstance(value, list):
        return "；".join(text(v) for v in value)
    return str(value or "")


def esc(value):
    return html.escape(text(value), quote=True)


def anchor(url, label):
    parts = urlsplit(url or "")
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ValueError("Invalid evidence/job link: " + repr(url))
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(label)} ↗</a>'


def merge():
    canonical = {}
    for name in POOLS:
        for job in read(name):
            if job["id"] in canonical:
                raise ValueError("Duplicate canonical ID " + job["id"])
            canonical[job["id"]] = (name, job)
    groups = collections.defaultdict(list)
    audits = []
    for name in REVIEWS:
        review = read(name)
        audits.append({"file": name, "reviewed_at": review.get("reviewed_at"),
                       "sha256": hashlib.sha256((ROOT / name).read_bytes()).hexdigest(),
                       "coverage": review.get("coverage", {})})
        seen = set()
        for record in review["records"]:
            job_id = record["job_id"]
            if job_id in seen or job_id not in canonical:
                raise ValueError("Unknown/duplicate reviewed ID " + job_id)
            seen.add(job_id)
            source, job = canonical[job_id]
            recorded_source = record["source_list"]
            if not recorded_source.endswith(".json"):
                recorded_source += ".json"
            if recorded_source != source or record["url"] != job["url"]:
                raise ValueError("Review does not match canonical source/link " + job_id)
            if not record.get("reason_zh") or not record.get("evidence"):
                raise ValueError("Missing semantic reason/evidence " + job_id)
            for evidence in record["evidence"]:
                anchor(evidence["url"], "source")
                if not evidence.get("quote"):
                    raise ValueError("Missing evidence excerpt " + job_id)
            groups[job_id].append(record)
    merged = []
    for job_id, records in groups.items():
        source, job = canonical[job_id]
        status = resolve_sensitivity_statuses([r["sensitivity_status"] for r in records])
        evidence, seen = [], set()
        for record in records:
            for item in record["evidence"]:
                key = (item.get("url"), item.get("quote"), item.get("path"))
                if key not in seen:
                    evidence.append(item)
                    seen.add(key)
        merged.append({
            "job_id": job_id, "company": job["company"], "title": job["title"],
            "url": job["url"], "source_list": source,
            "sensitivity_status": status,
            "review_statuses": sorted({r["sensitivity_status"] for r in records}),
            "categories": sorted({c for r in records for c in r["categories"]}),
            "reason_zh": "\n".join(dict.fromkeys(r["reason_zh"] for r in records)),
            "evidence": evidence,
            "previous_job_checked_at": job.get("checked_at"),
            "job_opening_reverified_in_this_review": False,
            "fit": job.get("fit"), "research_type": job.get("research_type"),
            "location": job.get("location"), "req_id": job.get("req_id"),
            "season_evidence": job.get("season_evidence"),
            "match_reason": job.get("match_reason"),
            "eligibility_caveats": job.get("exclusion_reason") or job.get("gaps"),
            "local_html": job.get("local_html"),
            "classification_sources": [name for name in REVIEWS
                if any(r["job_id"] == job_id for r in read(name)["records"])],
        })
    merged.sort(key=lambda r: (list(POOLS).index(r["source_list"]),
                              list(LABELS).index(r["sensitivity_status"]),
                              r["company"].casefold(), r["title"]))
    override_document = read(OVERRIDES)
    overrides = export_review_overrides(override_document)
    active, approved = partition_sensitivity_reviews({"schema_version": 1, "records": merged}, overrides)
    all_classified_count = len(merged)
    merged = list(active.values())
    approved = list(approved.values())
    result = {
        "schema_version": 1, "updated_at": datetime.now(timezone.utc).isoformat(),
        "rule_source": "receiving_user_configured_scope",
        "policy": {"military_government": "do_not_apply",
                   "export_control": "hold_for_configured_review",
                   "uncertain_sensitive_relation": "hold_for_review",
                   "board_keep_releases_hold": False,
                   "explicit_export_only_overrides": OVERRIDES,
                   "export_exception_does_not_waive_government_or_other_eligibility": True,
                   "recheck_live_job_and_application_before_upload_or_fill": True},
        "scope_note": "Classification uses supplied reviewed records. Current opening and candidate eligibility require a separate live check.",
        "source_counts": {name: len(read(name)) for name in POOLS},
        "counts": {"total": len(merged),
                   "by_status": dict(collections.Counter(r["sensitivity_status"] for r in merged)),
                   "by_source": dict(collections.Counter(r["source_list"] for r in merged))},
        "classified_count_before_user_overrides": all_classified_count,
        "approved_export_counts": {"total": len(approved),
                   "by_company": dict(collections.Counter(r["company"] for r in approved)),
                   "by_source": dict(collections.Counter(r["source_list"] for r in approved))},
        "export_override_source": {"file": OVERRIDES,
                   "sha256": hashlib.sha256((ROOT / OVERRIDES).read_bytes()).hexdigest(),
                   "source_ids": sorted({r["source_id"] for r in overrides.values()})},
        "reviews": audits, "records": merged, "approved_export_reviews": approved,
    }
    sensitivity_reviews(result)
    return result


def row(record):
    r = record
    evidence = []
    for item in r["evidence"]:
        evidence.append('<li><blockquote>' + esc(item["quote"]) + '</blockquote>' +
                        anchor(item["url"], "查看原始来源") + '</li>')
    context = ('<p><b>研究匹配：</b>' + esc(r.get("match_reason")) + '</p>'
               '<p><b>原档期依据：</b>' + esc(r.get("season_evidence")) + '</p>'
               '<p><b>其他条件：</b>' + esc(r.get("eligibility_caveats")) + '</p>')
    search = " ".join(text(r.get(k)) for k in ("company", "title", "reason_zh", "location", "req_id"))
    return (f'<tr data-source="{esc(r["source_list"])}" data-status="{esc(r["sensitivity_status"])}" '
            f'data-search="{esc(search.lower())}" id="{esc(r["job_id"])}">'
            f'<td><strong>{esc(r["company"])}</strong><p>{anchor(r["url"], r["title"])}</p>'
            f'<small>{esc(r["req_id"] or r["job_id"])}</small><p class="location">{esc(r["location"])}</p></td>'
            f'<td><span class="badge {esc(r["sensitivity_status"])}">{esc(LABELS[r["sensitivity_status"]])}</span>'
            f'<p>{esc(FIT.get(r["fit"], "待判断"))} · {esc(RESEARCH.get(r["research_type"], "待判断"))}</p>'
            f'<small>{esc(POOLS[r["source_list"]])}</small></td>'
            f'<td class="reason"><p>{esc(r["reason_zh"])}</p>'
            f'<details><summary>原文证据与岗位背景</summary><ul class="evidence">{"".join(evidence)}</ul>{context}'
            f'<small>岗位开放状态原核查：{esc(r["previous_job_checked_at"])}</small></details></td></tr>')


def render(data):
    counts = data["counts"]
    main = counts["by_source"].get("confirmed_jobs.json", 0)
    cards = ''.join(f'<div><strong>{counts["by_status"].get(status, 0)}</strong><span>{esc(label)}</span></div>'
                    for status, label in LABELS.items())
    rows = ''.join(row(record) for record in data["records"])
    approved = data.get("approved_export_reviews", [])
    approved_links = ''.join('<li>' + esc(record['company']) + ' · ' + anchor(record['url'], record['title']) +
                            ' <small>(' + esc(POOLS[record['source_list']]) + ')</small></li>' for record in approved)
    return f'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>敏感岗位 · Local review</title><link rel="stylesheet" href="sensitive.css"><script defer src="sensitive.js"></script></head>
<body><header><a href="../applied_list/tracker.html">← 返回普通岗位清单</a><span>LOCAL ROLE REVIEW</span></header>
<main><p class="eyebrow">独立保存 · 暂不进入投递流程</p><h1>敏感岗位，单独审阅。</h1>
<p class="intro">根据接收方配置和明确审查记录展示岗位分类。每条结论保留来源，使用前核对当前岗位要求。</p>
<section class="stats" aria-label="全库敏感分类统计">{cards}</section>
<p class="summary">共 {counts['total']} 个敏感条目：原主清单 {main} 个，其他清单 {counts['total']-main} 个。原始岗位与勾选记录保留；勾选「保留」不会解除暂停。</p>
<details><summary>已按用户明确决定解除出口暂缓：{len(approved)} 项</summary>
<p>只展示接收方明确记录的例外范围。其他资格与限制继续按该岗位核对。原审查证据保存在结构化清单的 approved_export_reviews。</p><ul>{approved_links}</ul></details>
<section class="toolbar" aria-label="筛选敏感岗位">
<label>搜索<input id="search" type="search" placeholder="公司、岗位、原因…"></label>
<label>来源范围<select id="source"><option value="confirmed_jobs.json" selected>原主清单 · {main} 项</option><option value="all">全部来源 · {counts['total']} 项</option><option value="open_not_eligible.json">原条件不符清单</option><option value="pending_season.json">原档期待确认清单</option></select></label>
<label>敏感类型<select id="category"><option value="all">全部类型</option>{''.join(f'<option value="{status}">{esc(label)}</option>' for status,label in LABELS.items())}</select></label>
</section><p id="result-count" role="status">共 {counts['total']} 项（加载后默认显示原主清单）</p>
<div class="table-wrap"><table><thead><tr><th scope="col">公司 / 岗位链接</th><th scope="col">分类与匹配</th><th scope="col">暂缓或排除原因</th></tr></thead><tbody>{rows}</tbody></table></div>
<p id="empty" hidden>此筛选下没有敏感岗位。</p>
<footer><p>分类更新：{esc(data['updated_at'][:10])}。基于现有岗位资料、可用的官网存档及定向官网核查；本次未重新验证所有岗位仍开放。其他清单的条目仍保留原有档期或资格问题。</p>
<p>未标记不等于已确认无敏感因素；填写或上传前仍须核查最新岗位、雇主与申请表。退伍军人平等就业条款不单独作为敏感依据。</p>
<p><a href="sensitive_jobs.json">查看结构化清单与证据路径</a></p></footer></main></body></html>'''


def main():
    global ROOT
    import argparse
    import shutil
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from career_agent.workspace import default_workspace, init
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, default=default_workspace())
    args = parser.parse_args()
    ROOT = init(args.workspace) / "job_list"
    for name in ("sensitive.css", "sensitive.js"):
        shutil.copy2(Path(__file__).resolve().parent / name, ROOT / name)
    result = merge()
    (ROOT / "sensitive_jobs.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "sensitive_jobs.html").write_text(render(result), encoding="utf-8")
    print(json.dumps(result["counts"], ensure_ascii=False))


if __name__ == "__main__":
    main()
