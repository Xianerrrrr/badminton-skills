"""Locate the doubles replay project and reuse its ingestion code."""
from pathlib import Path
import json
import subprocess
import sys

import os, shutil, tempfile
SKILL = Path(__file__).resolve().parents[1]
PROJECT = Path(os.environ.get("BADMINTON_REPLAY_PROJECT") or Path.home()/"Documents/Codex/BadmintonReplay").expanduser()
if not PROJECT.is_absolute():
    sys.exit("BADMINTON_REPLAY_PROJECT 需要绝对路径")
PROJECT = PROJECT.resolve()
LIBRARY = PROJECT / "work/library"

def status():
    sys.path.insert(0, str(LIBRARY))
    from catalog import ARCHIVE, JOBS, Library
    library = Library()
    sessions, drafts, problems = [], [], []
    for path in sorted(ARCHIVE.glob("*/session.json"), reverse=True):
        sid = path.parent.name
        try:
            meta, _, _ = library.get(sid)
            sessions.append({k: v for k, v in meta.items() if k != "revision"})
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            problems.append({"id": sid, "error": str(exc)})
    if JOBS.exists():
        for folder in sorted(JOBS.iterdir()):
            if folder.is_symlink() or not folder.is_dir() or (ARCHIVE / folder.name / "session.json").is_file():
                continue
            if not (folder / "sources.json").exists():
                continue
            phase = "已登记原片，检查名单文件"
            if (folder / "lineup.json").is_file():
                phase = "核对本批名单及用户确认记录"
            if (folder / "confirmed.json").is_file():
                phase = "继续准备录像"
            if (folder / "queue.json").is_file():
                phase = "按队列核对各场初审和复核进度"
            drafts.append({"id": folder.name, "phase": phase, "path": str(folder)})
    print(json.dumps(dict(project=str(PROJECT), guide=str(LIBRARY / "README.md"),
                          archive=str(ARCHIVE), sessions=sessions, drafts=drafts,
                          invalid=problems), ensure_ascii=False, indent=2))
    return int(bool(problems))

def coaching_issues(doc, teams):
    """Check one visible, event-linked coaching note per player. Judgment stays with the reviewer."""
    fields = {"eventIndex", "mode", "point", "why", "play", "action"}
    blanks = {"", "-", "？", "?", "无", "同上", "待核", "未检查", "待填", "待填写", "未出现", "不适用", "看不清"}
    for i, row in enumerate(doc["rallies"], 1):
        for pid in sum(teams, []):
            loc = f'第{doc["game"]}场 第{row.get("no",i)}球 {pid}'
            c = row.get("people", {}).get(pid, {}).get("coach")
            if not isinstance(c, dict):
                yield loc + " 缺个人改进意见 coach"
                continue
            if doc.get("reviewFormat") == "key-v1":
                if str(LIBRARY) not in sys.path:
                    sys.path.insert(0, str(LIBRARY))
                from key_review import coach_ok
                if not coach_ok(c,len(row["events"])):
                    yield loc + " 关键拍或短评无效"
                continue
            event = c.get("eventIndex")
            if type(event) is not int or not 1 <= event <= len(row["events"]):
                yield loc + " 关键拍 eventIndex 无效"
            mode = c.get("mode")
            if mode not in ("改进", "保持", "受限"):
                yield loc + " mode 应为改进、保持或受限"
            if set(c) - fields:
                yield loc + " coach 含非展示字段，请将私有依据移出"
            values = []
            for key in ("point", "why", "play", "action"):
                if mode in ("保持", "受限") and key in ("play", "action") and key not in c:
                    continue
                val = c.get(key)
                if not isinstance(val, str) or val.strip() in blanks:
                    yield loc + " 缺 " + key
                else:
                    values.append(val.strip())
            if len(values) != len(set(values)):
                yield loc + " 问题、原因、处理和动作不能复制同一句话"


def coaching_preflight(folder, game=None):
    session = json.loads((folder / "confirmed.json").read_text(encoding="utf-8"))
    issues = []
    for n, match in enumerate(session["games"], 1):
        if game is not None and n != game:
            continue
        doc = json.loads((folder / f"g{n}.json").read_text(encoding="utf-8"))
        issues.extend(coaching_issues(dict(doc,reviewFormat=match.get("reviewFormat")), match["teams"]))
    if issues:
        raise ValueError(f"逐球改进意见有 {len(issues)} 项需补查，参见 references/replay-library.md\n" +
                         "\n".join(issues[:20]))


def report(sid):
    """Read only. Compare persisted advice and elapsed time, never infer coaching quality."""
    from collections import Counter, defaultdict
    sys.path.insert(0, str(LIBRARY))
    from catalog import read, cleanid, JOBS, ARCHIVE
    folder = JOBS / cleanid(sid)
    session = ARCHIVE / sid / "session.json"
    preview = sid.endswith("-preview")
    published = session.is_file() and not preview
    source = read(session if session.is_file() else folder / "confirmed.json")
    games = source["games"]
    count, modes = Counter(), Counter()
    groups = {key: defaultdict(list) for key in ("改进首选", "改进动作", "逐拍选择", "关键机会短评")}
    uncertain = []
    def repeated(key, value, where, event):
        if isinstance(value, str) and value.strip():
            groups[key][value.strip()].append((where, event))
    for n, game in enumerate(games, 1):
        rows = game.get("rallies", [])
        primary = folder / f"g{n}.json"
        if not session.is_file() and primary.exists():
            rows = read(primary)["rallies"]
        count["有回合记录的场次"] += bool(rows)
        count["回合"] += len(rows)
        qa, check = (folder / f"g{n}.{k}.json" for k in ("qa", "check"))
        if rows and all(row.get("events") for row in rows) and qa.is_file() and check.is_file():
            q, c = read(qa), read(check)
            verified = q.get("checked", {})
            ids = {str(r.get("no", i)).zfill(2) for i, r in enumerate(rows, 1)}
            if (q.get("mode") == c.get("blind") == "独立" and q.get("summary")
                    and q.get("fingerprint") and q["fingerprint"] == c.get("fingerprint")
                    and c.get("counts", {}).get("rallies") == len(rows)
                    and set(verified) == ids and all(verified.values())):
                count["有独立复核签收记录的场次"] += 1
        for i, row in enumerate(rows, 1):
            # A verified boundary can be present while both reviewers are still working.
            if not session.is_file() and not row.get("events"):
                count["已清点待逐拍分析的回合"] += 1
                count["应有个人记录"] += len(sum(game["teams"], []))
                continue
            events = row["events"]
            for pid in sum(game["teams"], []):
                count["应有个人记录"] += 1
                who = source["players"][pid]
                loc = f'{n}·{row.get("no", i)} {who}'
                person = row.get("people", {}).get(pid, {})
                if person:
                    count["已有个人记录"] += 1
                has_note = False
                for note in person.get("byShot", []):
                    fields = note.get("fields", {})
                    if fields.get("choice") or fields.get("target"):
                        has_note = True
                    k = note.get("eventIndex") or note.get("order")
                    reply = ""
                    if type(k) is int and 1 <= k < len(events) and not events[k].get("q"):
                        reply = events[k].get("tech") or ""
                    repeated("逐拍选择", fields.get("choice"), loc, reply)
                count["含逐拍打法或落点的个人记录"] += has_note
                coach = person.get("coach")
                if coach is None:
                    count["无新版重点点评"] += 1
                    continue
                if any(coaching_issues({"game": n, "rallies": [row], "reviewFormat": game.get("reviewFormat")}, [[pid]])):
                    count["重点点评结构需补查"] += 1
                    if len(uncertain) < 5:
                        uncertain.append(loc)
                    continue
                modes[coach["mode"]] += 1
                if game.get("reviewFormat") == "key-v1":
                    count["只写关键机会的个人记录"] += 1
                    repeated("关键机会短评", coach["point"], loc, "")
                elif coach["mode"] == "改进":
                    repeated("改进首选", coach["play"], loc, "")
                    repeated("改进动作", coach["action"], loc, "")
    def examples(texts):
        # Show different follow-up shots first. Repetition is a review cue, not a failure.
        top = sorted(((s, items) for s, items in texts.items() if len(items)>1),
                     key=lambda item: -len(item[1]))[:3]
        out = []
        for s, items in top:
            replies = Counter(reply for _, reply in items if reply)
            sample = {}
            for loc, reply in items:
                sample.setdefault(reply, loc)
            out.append({"原文": s, "次数": len(items), "球员数": len({loc.split(' ',1)[1] for loc,_ in items}),
                        "下一拍记录": dict(replies), "回合示例": list(dict.fromkeys([*sample.values(),*(loc for loc,_ in items)]))[:4]})
        return out
    source_file = folder / "sources.json"
    marker = folder / "coaching-v1.required"
    times = {"视频数": len(read(source_file)) if source_file.is_file() else None, "场次": len(games),
             "录像秒数": round(sum(g["duration"] for g in games), 2)}
    start = None
    if marker.is_file() and marker.stat().st_size:
        start = read(marker).get("started")
    if published and (folder / "published.json").is_file():
        end = (folder / "published.json").stat().st_mtime
        if start and start <= end:
            seconds = end - start
            times.update({"首次确认至发布秒数":round(seconds,2), "用时不超过一小时":seconds <= 3600})
        elif (folder / "confirmed.json").is_file():
            estimate = end - (folder / "confirmed.json").stat().st_mtime
            if estimate >= 0:
                times["旧批次名单文件至发布文件时间差秒数（含中断，仅参考）"] = round(estimate,2)
    return {"批次": sid, "状态": "正式发布" if published else ("预览" if preview else "草稿"),
            "规模及用时": times, "覆盖": dict(count), "重点点评结构通过": sum(modes.values()),
            "点评类型": dict(modes), "结构需补查示例": uncertain,
            "重复表达供复看": {k: examples(v) for k,v in groups.items()},
            "口径": "只统计已有记录。旧版无新版重点点评不等于没有建议。重复不等于无效，换词也不等于有效。需结合画面逐人验收内容。"}


def initialize():
    if PROJECT.exists():
        if not (PROJECT/".badminton-portable-v1").is_file():
            sys.exit("项目目录已存在，未覆盖。请先核实原库，或指定新的 BADMINTON_REPLAY_PROJECT。")
        return
    PROJECT.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PROJECT.parent) as temp:
        stage = Path(temp)/"project"
        shutil.copytree(SKILL/"assets/project",stage)
        rules=stage/"outputs/双打逐回合评审"
        shutil.copytree(SKILL/"references",rules/"references")
        for name in ("rally_rules.py","rally_review.py","rally_queue.py"):
            (rules/"scripts").mkdir(exist_ok=True)
            shutil.copyfile(SKILL/"scripts"/name,rules/"scripts"/name)
        (stage/"outputs/球局库").mkdir()
        (stage/"work/library/drafts").mkdir()
        (stage/".badminton-portable-v1").write_text("1")
        if PROJECT.exists():sys.exit("项目已存在，未覆盖")
        stage.rename(PROJECT)

def main(args):
    if args == ["init"]:
        initialize()
        args = ["status"]
    if not PROJECT.exists():
        sys.exit("尚未初始化。请运行 python3 -B scripts/replay_library.py init")
    missing = [str(LIBRARY / f) for f in ("README.md", "catalog.py", "intake.py", "web/dictionary.json")
               if not (LIBRARY / f).is_file()]
    if missing:
        sys.exit("复盘项目路径需要核实，请先定位原项目，避免创建第二个球局库。缺少 " + "、".join(missing))
    if args in ([], ["status"]):
        return status()
    if args[0] == "plan":
        sys.path.insert(0, str(LIBRARY))
        from replay_dispatch import main as plan_main
        return plan_main(args[1:], coaching_issues)
    if args[0] == "report":
        if len(args)!=2:
            print("report 批次  只读查看四人点评覆盖、重复表达、独立复核记录及用时")
            return 0 if args[1:] in (["-h"], ["--help"]) else 2
        try:
            print(json.dumps(report(args[1]),ensure_ascii=False,indent=2))
        except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as exc:
            print("无法汇总复盘目标", exc, file=sys.stderr)
            return 1
        return 0
    if args in (["-h"], ["--help"]):
        print("plan 批次 --slots 名额  只读生成分场派工、档位和独立上下文参数", flush=True)
        print("report 批次  只读查看四人点评覆盖、重复表达、独立复核记录及用时", flush=True)
        print("status  查看项目、已发布记录和未完成批次（默认，只读）", flush=True)
    # Bind the new check at first confirmation. Leave older jobs and their review signatures intact.
    run = [sys.executable, "-B", str(LIBRARY / "intake.py"), *args]
    if len(args) < 2 or args[0] not in ("confirm", "review", "publish") or any(
            x in ("-h", "--help") for x in args):
        return subprocess.call(run)
    sys.path.insert(0, str(LIBRARY))
    from catalog import cleanid, JOBS
    try:
        folder = JOBS / cleanid(args[1])
        required = folder / "coaching-v1.required"
        if args[0] == "confirm" and not (folder / "confirmed.json").exists():
            # The importer writes confirmed.json before long-running media work.
            # Bind the requirement first so a resumed import cannot skip it.
            if folder.is_dir() and not required.exists():
                import time
                with required.open("x", encoding="utf-8") as record:
                    json.dump({"started": time.time(), "reviewFormat": "key-v1"}, record)
            return subprocess.call(run)
        if args[0] in ("review", "publish") and required.is_file():
            coaching_preflight(folder, int(args[2]) if args[0] == "review" else None)
    except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError) as exc:
        print("无法核对逐球点评", exc, file=sys.stderr)
        return 1
    return subprocess.call(run)

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.exit(main(sys.argv[1:]))
