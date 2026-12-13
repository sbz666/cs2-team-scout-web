"""Streamlit entry point for local or hosted private PRO TACTICS research."""
import gc
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import streamlit as st
import streamlit.components.v1 as components

HERE = Path(__file__).resolve().parent
# The isolated local extension uses the existing Scout workspace. During a
# server deployment these four files can sit beside deep.py instead.
if not (HERE / "deep.py").is_file():
    sys.path.insert(0, str(HERE.parent.parent / "cs2_web_scout"))

from pro_tactics import build_research, canonical_team, make_html, parse_demo, prepare_match
from upload_utils import unique_uploads

MIB = 1024 * 1024
LOGGER = logging.getLogger(__name__)


def parse_uploads(files, progress, status):
    matches, failed = [], []
    unique = unique_uploads(files)
    with TemporaryDirectory(prefix="cs2bz-tactics-") as directory:
        path = Path(directory) / "tactics-input.dem"
        for index, (file, digest) in enumerate(unique, 1):
            try:
                status.info(f"Demo {index} / {len(unique)}")
                path.write_bytes(file.getbuffer())
                parsed = parse_demo(path)
                matches.append((parsed, prepare_match(parsed, digest[:16])))
            except Exception as error:
                failed.append(index)
                LOGGER.warning("PRO TACTICS demo %d failed (%s)", index, type(error).__name__)
            finally:
                path.unlink(missing_ok=True)
                gc.collect()
                progress.progress(index / len(unique))
    return matches, failed, len(files) - len(unique)


def main():
    st.set_page_config(page_title="CS2BZ PRO TACTICS", layout="wide")
    local = (HERE / "development.flag").is_file()
    max_count, max_file, max_total = (3, 700, 1250) if local else (1, 150, 150)
    with st.sidebar:
        language = st.radio("语言 / Language", ("中文", "English"), horizontal=True)
    zh = language == "中文"

    def text(cn, en):
        return cn if zh else en

    st.title("PRO TACTICS")
    st.write(text("职业战队战术研究中心", "Professional team tactical research"))
    st.caption(text(f"私有研究 · 最多 {max_count} 份 Demo · 单份 ≤ {max_file} MiB · 总计 ≤ {max_total} MiB",
                    f"Private research · up to {max_count} demos · {max_file} MiB each · {max_total} MiB total"))
    uploader_key = f'tactics_uploads_{st.session_state.get("tactics_upload_generation", 0)}'
    uploads = st.file_uploader(text("上传已解压的比赛 Demo", "Upload extracted match demos"),
                               type=["dem"], accept_multiple_files=True, key=uploader_key)
    if uploads and st.button(text("解析比赛", "Parse matches"), type="primary"):
        st.session_state.pop("tactics_matches", None)
        st.session_state.pop("tactics_report", None)
        sizes = [file.size for file in uploads]
        if (len(sizes) > max_count or not all(0 < size <= max_file * MIB for size in sizes)
                or sum(sizes) > max_total * MIB):
            st.error(text("上传数量、文件大小或总大小超限。", "The upload count, file size or total is above the limit."))
        else:
            progress = st.progress(0.0)
            status = st.empty()
            matches, failures, duplicates = parse_uploads(uploads, progress, status)
            status.empty()
            if matches:
                st.session_state["tactics_matches"] = matches
            if failures:
                indices = ", ".join(str(i) for i in failures)
                st.warning(text(f"解析失败的唯一文件编号：{indices}。其余文件可继续使用。",
                                f"Unique file indices that failed: {indices}. Other demos are available."))
            if duplicates:
                st.info(text(f"已跳过 {duplicates} 份重复文件。", f"Skipped {duplicates} duplicate files."))

    matches = st.session_state.get("tactics_matches", [])
    if st.button(text("清除当前分析数据", "Clear current research"), disabled=not (matches or uploads), key="tactics_clear"):
        st.session_state.pop("tactics_matches", None)
        st.session_state.pop("tactics_report", None)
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
        components.html(report, height=1450, scrolling=True)


if __name__ == "__main__":
    main()
