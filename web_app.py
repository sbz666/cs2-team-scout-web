from __future__ import annotations

import json
import tempfile
from pathlib import Path

import streamlit as st

from deep import read_deep, summaries
from team_report import (
    auto_group_team_across_matches,
    build_match_report,
    render_team_markdown,
)
from upload_utils import unique_uploads
from visual_report import generate_html_report
from match_desk import render_match
from report_evidence import local_radar
from cohort_heat import render_cohort

if st.query_params.get("mode") == "pro-tactics":
    from pro_tactics_app import main as run_pro_tactics

    run_pro_tactics()
    st.stop()

st.set_page_config(
    page_title="CS2BZ AI Scout V3.1",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _safe_filename(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in name)
    return cleaned[:60] or "scout_output"


def _txt(lang: str, zh: str, en: str) -> str:
    return zh if lang == 'zh' else en


def run_pipeline(uploaded_files: list, progress_bar, status_text):
    parsed_demos = []
    match_reports = []
    match_desks = {}
    html_reports: dict[str, tuple[str, str]] = {}

    unique = unique_uploads(uploaded_files)
    if not unique:
        raise ValueError("没有可解析的非重复 Demo 文件。")
    total = len(unique)
    with tempfile.TemporaryDirectory(prefix="cs2_scout_") as tmp_str:
        tmp_dir = Path(tmp_str)
        out_dir = tmp_dir / "reports"
        out_dir.mkdir(parents=True, exist_ok=True)

        for idx, (up_file, digest) in enumerate(unique, start=1):
            safe_name = _safe_filename(Path(up_file.name).name)
            if not safe_name.lower().endswith(".dem"):
                safe_name = f"{safe_name}.dem"
            dem_path = tmp_dir / f"{idx:02d}_{digest[:12]}_{safe_name}"
            with dem_path.open('wb') as output_file:
                output_file.write(up_file.getbuffer())

            base_pct = (idx - 1) / max(total, 1)
            status_text.info(f"[{idx}/{total}] 正在深度解析 Match {idx} ...")
            progress_bar.progress(min(base_pct + 0.15 / max(total, 1), 0.99))

            raw = read_deep(dem_path, progress=lambda message: status_text.info(
                f"[{idx}/{total}] Match {idx} · {message.replace(dem_path.name, str(idx))}"
            ))
            parsed = summaries(raw)
            del raw
            display_name = f"Match {idx}"
            parsed["source_file"] = up_file.name
            parsed["demo_file"] = display_name
            parsed_demos.append(parsed)

            mr = build_match_report(parsed)
            mr["demo_file"] = display_name
            match_reports.append(mr)

            status_text.info(f"[{idx}/{total}] 正在生成 Match {idx} 可交互 3D 站位图...")
            html_path = out_dir / f"{idx:02d}_{digest[:12]}_3d.html"

            generate_html_report(
                parsed,
                html_path,
                progress=lambda message: status_text.info(
                    f"[{idx}/{total}] Match {idx} · {message.replace(dem_path.name, str(idx))}"
                ),
                radar_path=local_radar(parsed["map_name"]),
            )

            if html_path.exists():
                html_str = html_path.read_text(encoding="utf-8", errors="ignore")
                html_reports[display_name] = (html_path.name, html_str)

            match_desks[display_name] = render_match(parsed, html_reports.get(display_name, ("", ""))[1])
            progress_bar.progress(min(idx / max(total, 1), 0.99))

        status_text.info("正在汇总多场录像战队侦察画像...")
        team_profiles = auto_group_team_across_matches(match_reports)
        del match_reports
        progress_bar.progress(1.0)
        status_text.success(f"解析完成！共处理 {len(parsed_demos)} 份录像。")

    duplicate_count = len(uploaded_files) - len(unique)
    return {
        "parsed_demos": parsed_demos,
        "team_profiles": team_profiles,
        "html_reports": html_reports,
        "match_desks": match_desks,
        "duplicate_count": duplicate_count,
    }


st.markdown(
    """
    <style>
    .block-container {padding-top: 1.8rem; padding-bottom: 2rem;}
    [data-testid="stMetric"] {background: #15191f; border: 1px solid #2a3038; padding: 1rem; border-radius: .65rem;}
    [data-testid="stMetricValue"] {color: #f0a33a;}
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    local_mode = st.query_params.get("local") == "1"
    home_url = "http://127.0.0.1:8500/" if local_mode else "https://cs2bz.com/"
    lang = st.selectbox(
        "语言 / Language",
        options=["zh", "en"],
        format_func=lambda value: "简体中文" if value == "zh" else "English",
    )
    home_label = "← 返回 CS2BZ 首页" if lang == "zh" else "← Back to CS2BZ home"
    st.markdown(f"[{home_label}]({home_url})")
    st.header("上传比赛 Demo" if lang == "zh" else "Upload match demos")
    with st.expander("选择录像" if lang=="zh" else "Choose recordings", expanded=not st.session_state.get("scout_result")):
        uploaded_files = st.file_uploader(
        "支持多场上传；相同内容自动去重" if lang == "zh" else "Multi-match upload; duplicate content is skipped",
        type=["dem"],
        accept_multiple_files=True,
    )

    run_clicked = st.button(
        "开始分析" if lang == "zh" else "Analyze demos",
        type="primary",
        use_container_width=True,
        disabled=not uploaded_files,
    )

    st.divider()
    st.markdown(
        "**说明**\n"
        "- 解析失败时不会保留旧报告。\n"
        "- 地图缺少校准底图时不强行套用坐标。\n"
        "- 3D 网格为战术示意模型，不是游戏原始地图。"
        if lang == "zh" else
        "**Notes**\n"
        "- Failed analysis clears the previous report.\n"
        "- Missing map calibration is not guessed.\n"
        "- 3D geometry is illustrative, not the original game map."
    )

if "scout_result" not in st.session_state:
    st.session_state["scout_result"] = None

if run_clicked and uploaded_files:
    st.session_state["scout_result"] = None
    prog = st.progress(0.0)
    stat = st.empty()
    try:
        st.session_state["scout_result"] = run_pipeline(uploaded_files, prog, stat)
        st.rerun()
    except Exception as error:
        stat.error(f"分析失败：{error}")
        with st.expander("技术详情" if lang=="zh" else "Technical details"):
            st.text(str(error))

result = st.session_state.get("scout_result")

if not result:
    st.title("CS2BZ AI Scout V3.1")
    st.caption(
    "上传一场 CS2 录像，查看双方的战术报告、选手站位与逐回合地图复盘。"
    if lang == "zh" else
    "Upload a CS2 recording to explore both teams, player positioning and round-by-round map reviews."
)

if not result:
    st.info(
        "上传一场或多场 `.dem`，开始生成基于真实解析事件的报告。"
        if lang == "zh" else
        "Upload one or more `.dem` files to generate a report from parsed match events."
    )
    st.stop()

team_profiles = result["team_profiles"]
html_reports = result["html_reports"]
parsed_demos = result["parsed_demos"]
if result.get('duplicate_count'):
    st.info(f"已跳过 {result['duplicate_count']} 个内容重复的 Demo。")


matches=list(result["match_desks"])
match_name=st.selectbox(_txt(lang,"比赛","Match"),matches) if len(matches)>1 else matches[0]
report=result["match_desks"][match_name].replace('<html lang="zh">',f'<html lang="{lang}">',1)
st.components.v1.html(report,height=1180,scrolling=True)
st.download_button(_txt(lang,"下载离线战术报告","Download offline report"),report.encode("utf8"),
                   file_name=match_name.replace(" ","_")+"_Scout.html",mime="text/html")
if len(matches)>1 and team_profiles:
    with st.expander(_txt(lang,"多场比赛综合侦察","Multi-match scouting")):
        idx=st.selectbox(_txt(lang,"战队与地图","Team and map"),range(len(team_profiles)),
                         format_func=lambda i:team_profiles[i]["team_name"]+" · "+team_profiles[i]["map_name"])
        profile=team_profiles[idx]
        render_cohort(st,parsed_demos,profile,lang)
        st.download_button(_txt(lang,"下载多场战队简报","Download cohort briefing"),render_team_markdown(profile,lang=lang),file_name="Scouting.md")
with st.expander(_txt(lang,"导出比赛证据与原版地图","Export match evidence and original map")):
    if match_name in html_reports:
        st.download_button(_txt(lang,"下载原版战术地图与 3D 沙盘","Download original tactical map and 3D sandbox"),html_reports[match_name][1],file_name=match_name.replace(" ","_")+"_3D.html",mime="text/html")
    if st.checkbox(_txt(lang,"准备完整数据下载","Prepare full data download")):
        st.download_button(_txt(lang,"下载结构化统计","Download structured statistics"),json.dumps({"demos":parsed_demos,"team_profiles":team_profiles},ensure_ascii=False),file_name="scout.json")
