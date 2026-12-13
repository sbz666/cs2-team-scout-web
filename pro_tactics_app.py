"""Streamlit entry point for local or hosted private PRO TACTICS research."""
from hashlib import sha256
import logging
from os import environ
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Lock

import streamlit as st

HERE = Path(__file__).resolve().parent
# The isolated local extension uses the existing Scout workspace. During a
# server deployment these four files can sit beside deep.py instead.
LOCAL_SCOUT = HERE.parent.parent / "cs2_web_scout"
if (LOCAL_SCOUT / "upload_utils.py").is_file():
    sys.path.append(str(LOCAL_SCOUT))

from pro_tactics import build_research, canonical_team, make_html, parse_demo, prepare_match

MIB = 1024 * 1024
LOGGER = logging.getLogger(__name__)
PARSER_SLOT = Lock()
STAGES = {
    "copy": ("保存并核对录像", "Saving and checking the demo", 0, 15),
    "header": ("读取地图和录像信息", "Reading map and demo metadata", 15, 15),
    "events": ("提取比赛事件", "Extracting match events", 20, 48),
    "rounds": ("识别有效回合", "Identifying valid rounds", 48, 48),
    "positions": ("提取真实站位与装备", "Sampling positions and equipment", 55, 55),
    "duels": ("核对击杀位置", "Finding duel positions", 78, 78),
    "summary": ("整理回合和阵容", "Organizing rounds and lineups", 90, 90),
}


def save_upload(upload, path, progress):
    digest = sha256()
    written = 0
    upload.seek(0)
    with path.open("wb") as output:
        while chunk := upload.read(4 * MIB):
            digest.update(chunk)
            output.write(chunk)
            written += len(chunk)
            if written // (32 * MIB) != (written - len(chunk)) // (32 * MIB):
                progress("copy", written, upload.size)
    if written != upload.size:
        raise OSError("Incomplete upload")
    return digest.hexdigest()


def parse_uploads(files, update):
    matches, failures, seen, duplicates = [], [], set(), 0
    with TemporaryDirectory(prefix="cs2bz-tactics-") as directory:
        path = Path(directory) / "tactics-input.dem"
        for index, file in enumerate(files, 1):
            current = "copy"

            def step(stage, part, count):
                nonlocal current
                current = stage
                update(index, len(files), stage, part, count)

            try:
                step("copy", 0, file.size)
                digest = save_upload(file, path, step)
                if digest in seen:
                    duplicates += 1
                    continue
                seen.add(digest)
                parsed = parse_demo(path, stage=step)
                if not parsed["rounds"]:
                    raise ValueError("No eligible rounds")
                matches.append((parsed, prepare_match(parsed, digest[:16])))
            except Exception as error:
                failures.append((index, current, type(error).__name__))
                LOGGER.warning("PRO TACTICS demo %d failed (%s)", index, type(error).__name__)
            finally:
                path.unlink(missing_ok=True)
    return matches, failures, duplicates


def main():
    st.set_page_config(page_title="CS2BZ PRO TACTICS", layout="wide")
    local = (HERE / "development.flag").is_file()
    transport_limit = int(st.get_option("server.maxUploadSize"))
    try:
        cloud_limit = max(1, min(512, int(environ.get("CS2BZ_TACTICS_MAX_MIB", "150"))))
    except ValueError:
        cloud_limit = 150
    max_count = 3 if local else 1
    max_file = min(700 if local else cloud_limit, transport_limit)
    max_total = min(3 * max_file, 1250) if local else max_file
    with st.sidebar:
        language = st.radio("语言 / Language", ("中文", "English"), horizontal=True)
    zh = language == "中文"

    def text(cn, en):
        return cn if zh else en

    st.title("PRO TACTICS")
    st.write(text("职业战队战术研究中心", "Professional team tactical research"))
    st.caption(text(f"私有研究 · 最多 {max_count} 份 Demo · 单份 ≤ {max_file} MiB · 总计 ≤ {max_total} MiB",
                    f"Private research · up to {max_count} demos · {max_file} MiB each · {max_total} MiB total"))
    if not local:
        st.caption(text("超过上限的录像可在本地分析，再导入研究 JSON 合并。",
                        "For larger demos, analyze locally and merge the exported research JSON."))
    uploader_key = f'tactics_uploads_{st.session_state.get("tactics_upload_generation", 0)}'
    chosen_uploads = st.file_uploader(text("上传已解压的比赛 Demo", "Upload extracted match demos"),
                                      type=["dem"], accept_multiple_files=max_count > 1,
                                      key=uploader_key, max_upload_size=max_file)
    uploads = (chosen_uploads or []) if max_count > 1 else ([chosen_uploads] if chosen_uploads else [])
    if uploads and st.button(text("解析比赛", "Parse matches"), type="primary"):
        sizes = [file.size for file in uploads]
        if (len(sizes) > max_count or not all(0 < size <= max_file * MIB for size in sizes)
                or sum(sizes) > max_total * MIB):
            st.error(text("上传数量、文件大小或总大小超限。", "The upload count, file size or total is above the limit."))
        elif not PARSER_SLOT.acquire(blocking=False):
            st.warning(text("服务正在处理另一份录像，请稍后重试。", "Another demo is processing. Try again shortly."))
        else:
            st.session_state.pop("tactics_matches", None)
            st.session_state.pop("tactics_report", None)
            progress = st.progress(0.0)

            def update(index, total, stage, part, count):
                cn, en, low, high = STAGES[stage]
                ratio = part / max(1, count)
                percent = (index - 1 + (low + (high - low) * ratio) / 100) / total
                progress.progress(min(1., percent), text=f"{index}/{total} · {text(cn, en)}")

            try:
                matches, failures, duplicates = parse_uploads(uploads, update)
            finally:
                PARSER_SLOT.release()
            if matches:
                st.session_state["tactics_matches"] = matches
            st.session_state["tactics_result"] = (len(matches), failures, duplicates)
            st.session_state["tactics_upload_generation"] = st.session_state.get("tactics_upload_generation", 0) + 1
            st.rerun()

    if result := st.session_state.get("tactics_result"):
        count, failures, duplicates = result
        if count:
            st.success(text(f"已解析 {count} 份录像。", f"Parsed {count} demos."))
        for index, stage, kind in failures:
            cn, en, _, _ = STAGES[stage]
            if kind == "MemoryError":
                hint = text("可用内存不足，请改用本地分析。", "Memory was exhausted. Use local analysis.")
            elif stage == "copy":
                hint = text("请重新上传并确认文件已解压。", "Re-upload the extracted file.")
            else:
                hint = text("请核对录像完整性及版本。", "Check that the demo is complete and compatible.")
            st.error(f"Demo {index} · {text(cn, en)} · {hint}")
        if duplicates:
            st.info(text(f"已跳过 {duplicates} 份重复文件。", f"Skipped {duplicates} duplicate files."))

    matches = st.session_state.get("tactics_matches", [])
    if st.button(text("清除当前分析数据", "Clear current research"), disabled=not (matches or uploads or result), key="tactics_clear"):
        st.session_state.pop("tactics_matches", None)
        st.session_state.pop("tactics_report", None)
        st.session_state.pop("tactics_result", None)
        st.session_state["tactics_upload_generation"] = st.session_state.get("tactics_upload_generation", 0) + 1
        st.rerun()
    if not matches:
        st.markdown(text(
            "从站点的战队研究页面前往 HLTV，在具体比赛页查找 Demo。解压后上传你有权使用的录像。",
            "Use the team directory to open an HLTV profile and find a demo on its match page. Extract and upload footage you are permitted to use.",
        ))
        return

    requested = st.query_params.get("team", "")
    target_label = st.text_input(text("研究名称", "Research name"), value=requested, key="tactics_label")
    selected = []
    exclusions = [None]
    st.subheader(text("确认每场比赛的目标阵容", "Confirm the target lineup for each match"))
    for index, (parsed, meta) in enumerate(matches, 1):
        teams = meta["teams"]
        options = exclusions + list(teams)
        requested_team = canonical_team(target_label)
        default = next((key for key, info in teams.items() if requested_team and canonical_team(info["name"]) == requested_team), None)
        map_name = meta["map"].removeprefix("de_").title()
        with st.expander(f"{index} · {map_name} · " + " : ".join(str(meta["score"].get(t, 0)) for t in teams), expanded=True):
            def team_name(key):
                if key is None:
                    return text("不计入 / 待确认", "Exclude / unconfirmed")
                team = teams[key]
                return f'{team["name"]} · ' + " / ".join(team["players"].values())

            chosen = st.selectbox(text("研究战队", "Target team"), options, index=options.index(default),
                                  format_func=team_name, key=f"tactics_target_{meta['id']}")
            played = st.date_input(text("比赛日期（可留空）", "Match date (optional)"), value=None,
                                  key=f"tactics_date_{meta['id']}")
            if chosen:
                selected.append((parsed, {**meta, "date": played.isoformat() if played else meta["date"]}, chosen))

    if st.button(text("生成战术报告", "Build tactical report"), type="primary", disabled=not selected):
        label = target_label.strip()[:100] or selected[0][1]["teams"][selected[0][2]]["name"]
        research = build_research(selected, label)
        research["language"] = "zh" if zh else "en"
        research["view"] = st.query_params.get("view", "ranking")
        st.session_state["tactics_report"] = make_html(research)
    report = st.session_state.get("tactics_report")
    if report:
        st.download_button(text("下载离线战术报告", "Download offline tactical report"), report,
                           "cs2bz-pro-tactics.html", "text/html", key="tactics_offline")
        st.iframe(report, height=1450)


if __name__ == "__main__":
    main()
